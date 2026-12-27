"""Collect per-test coverage with coverage.py and per-test outcomes from pytest."""

from __future__ import annotations

import contextlib
import dis
import fnmatch
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import CodeType
from typing import Any, Callable, Optional

#: Context used while re-running failures for flakiness checks; never attributed.
RERUN_CONTEXT = "pytest-suspect:rerun"

#: Directory names that never hold project source.
EXCLUDED_DIR_NAMES = frozenset(
    {
        "tests",
        "test",
        "testing",
        ".venv",
        "venv",
        ".env",
        "env",
        ".tox",
        ".nox",
        "site-packages",
        "dist-packages",
        "build",
        "dist",
        "node_modules",
        ".git",
        "__pycache__",
        ".eggs",
        ".mypy_cache",
        ".pytest_cache",
        ".pytest-suspect",
    }
)


_PHASE_SUFFIXES = ("|setup", "|run", "|teardown")


def test_id(context: str) -> Optional[str]:
    """Test node id from a coverage context, or None for non-test contexts.

    Accepts plain node ids (ours) and pytest-cov's ``--cov-context=test`` names
    (``<nodeid>|setup``, ``|run``, ``|teardown``).
    """
    if not context or context == RERUN_CONTEXT:
        return None
    for suffix in _PHASE_SUFFIXES:
        if context.endswith(suffix):
            return context[: -len(suffix)]
    return context


def normalize_path(path: str) -> str:
    """Canonical absolute path used as a dictionary key.

    ``realpath`` resolves symlinks (e.g. /var -> /private/var on macOS) and, on
    Windows, returns the on-disk casing, so paths stay readable in reports.
    """
    return os.path.realpath(path)


def detect_sources(rootdir: Path, explicit: Sequence[str] = ()) -> list[Path]:
    """Directories to measure: explicit ones, else ``src/`` if present, else the rootdir."""
    if explicit:
        return [(rootdir / p).resolve() for p in explicit]
    src = rootdir / "src"
    if src.is_dir():
        return [src.resolve()]
    return [rootdir.resolve()]


def is_test_file(path: str) -> bool:
    name = os.path.basename(path)
    return (
        name == "conftest.py"
        or (name.startswith("test_") and name.endswith(".py"))
        or (name.endswith("_test.py"))
    )


def relative_posix(path: str, rootdir: str) -> str:
    """``path`` relative to ``rootdir`` with forward slashes, or unchanged if outside it."""
    try:
        relative = os.path.relpath(path, rootdir)
    except ValueError:  # different drive on Windows
        return path.replace(os.sep, "/")
    if relative.startswith(".."):
        return path.replace(os.sep, "/")
    return relative.replace(os.sep, "/")


class FileFilter:
    """Decides which measured files count as project source."""

    def __init__(self, rootdir: str, roots: Sequence[str], exclude: Sequence[str] = ()) -> None:
        self.rootdir = os.path.realpath(rootdir)
        self.roots = [os.path.realpath(r) for r in roots]
        self.exclude = list(exclude)

    def __call__(self, path: str) -> bool:
        if not path.endswith(".py") or is_test_file(path):
            return False
        real = os.path.realpath(path)
        for root in self.roots:
            relative = relative_posix(real, root)
            if relative != real.replace(os.sep, "/"):
                if any(part in EXCLUDED_DIR_NAMES for part in relative.split("/")[:-1]):
                    return False
                break
        else:
            return False
        rel_to_root = relative_posix(real, self.rootdir)
        return not any(fnmatch.fnmatch(rel_to_root, pattern) for pattern in self.exclude)


@dataclass
class RawCoverage:
    """Per-test line coverage: ``hits[file][line]`` is the set of test ids that ran it.

    ``statements[file]`` holds all executable lines, used to count lines no
    test executed.
    """

    hits: dict[str, dict[int, set[str]]] = field(default_factory=dict)
    statements: dict[str, set[int]] = field(default_factory=dict)

    def merge(self, other: RawCoverage) -> None:
        for file, lines in other.hits.items():
            target = self.hits.setdefault(file, {})
            for line, tests in lines.items():
                target.setdefault(line, set()).update(tests)
        for file, statements in other.statements.items():
            self.statements.setdefault(file, set()).update(statements)

    def uncovered_count(self) -> int:
        """Executable lines in measured files that no test executed."""
        total = 0
        for file, statements in self.statements.items():
            total += len(statements - self.hits.get(file, {}).keys())
        return total

    def to_wire(self, path_mapper: Any = None) -> dict[str, Any]:
        """Compact JSON-safe representation (also used to ship data from xdist workers)."""
        mapper = path_mapper or (lambda p: p)
        contexts: dict[str, int] = {}
        hits: dict[str, list[list[Any]]] = {}
        for file, lines in self.hits.items():
            rows = []
            for line in sorted(lines):
                ids = [contexts.setdefault(t, len(contexts)) for t in sorted(lines[line])]
                rows.append([line, ids])
            hits[mapper(file)] = rows
        return {
            "contexts": list(contexts),
            "hits": hits,
            "statements": {mapper(f): sorted(s) for f, s in self.statements.items()},
        }

    @classmethod
    def from_wire(cls, data: Mapping[str, Any], path_mapper: Any = None) -> RawCoverage:
        mapper = path_mapper or (lambda p: p)
        contexts: list[str] = list(data.get("contexts", []))
        raw = cls()
        for file, rows in data.get("hits", {}).items():
            raw.hits[mapper(file)] = {int(line): {contexts[i] for i in ids} for line, ids in rows}
        for file, lines in data.get("statements", {}).items():
            raw.statements[mapper(file)] = {int(x) for x in lines}
        return raw


def executable_lines(path: str) -> set[int]:
    """Line numbers that carry bytecode in ``path`` (empty if it cannot be compiled).

    Much cheaper than a full coverage.py analysis and good enough to count
    lines that no test executed.
    """
    try:
        with open(path, "rb") as handle:
            code = compile(handle.read(), path, "exec", dont_inherit=True)
    except (OSError, SyntaxError, ValueError):
        return set()
    lines: set[int] = set()
    stack: list[CodeType] = [code]
    while stack:
        current = stack.pop()
        lines.update(line for _, line in dis.findlinestarts(current) if line)
        stack.extend(c for c in current.co_consts if isinstance(c, CodeType))
    return lines


def export_data(data: Any, file_filter: FileFilter, base_dir: str) -> RawCoverage:
    """Convert coverage.py ``CoverageData`` with per-test contexts into :class:`RawCoverage`."""
    raw = RawCoverage()
    for measured in data.measured_files():
        path = measured if os.path.isabs(measured) else os.path.join(base_dir, measured)
        if not file_filter(path):
            continue
        key = normalize_path(path)
        lines: dict[int, set[str]] = {}
        outside_tests: set[int] = set()  # e.g. def/import lines run at import time
        for line, contexts in (data.contexts_by_lineno(measured) or {}).items():
            tests = {t for t in map(test_id, contexts) if t}
            if tests:
                lines[line] = tests
            else:
                outside_tests.add(line)
        if lines:
            raw.hits.setdefault(key, {}).update(lines)
        statements = executable_lines(path) or set(lines)
        # Only lines nothing executed count as "never run".
        raw.statements.setdefault(key, set()).update(statements - outside_tests)
    return raw


class SharedCollector:
    """Tags tests on a coverage measurement someone else runs (pytest-cov, coverage run).

    Coverage numbers are unaffected: dynamic contexts only add the test id to
    the recorded data, the same thing ``pytest --cov-context=test`` does.
    """

    def __init__(self, source: Callable[[], Any]) -> None:
        self._source = source
        self.running = True

    def switch(self, context: str) -> None:
        import coverage

        current = coverage.Coverage.current()
        if current is not None:
            current.switch_context(context)

    def stop(self) -> None:
        self.running = False

    def data(self) -> Any:
        """The (combined) ``CoverageData``, or None if the owner produced none."""
        return self._source()


class CoverageCollector:
    """Runs coverage.py and tags every executed line with the current test id."""

    def __init__(self, sources: Sequence[Path], file_filter: FileFilter) -> None:
        import coverage

        self.sources = list(sources)
        self.file_filter = file_filter
        omit: list[str] = []
        for source in self.sources:
            for name in EXCLUDED_DIR_NAMES:
                omit.append(os.path.join(str(source), name, "*"))
        self._cov = coverage.Coverage(
            data_file=None,
            source=[str(s) for s in self.sources],
            omit=omit,
            branch=False,
            config_file=False,
        )
        self._cov.set_option(
            "run:disable_warnings",
            [
                "no-data-collected",
                "module-not-measured",
                "module-not-imported",
                "couldnt-parse",
                "already-imported",
                "include-ignored",
                "no-ctracer",
                "no-sysmon",
            ],
        )
        # sys.monitoring ("sysmon", the default on Python 3.14+) drops dynamic
        # contexts, which would lose the per-test tags. Ask for the C tracer;
        # coverage falls back to the Python tracer if the C one is missing.
        # Versions without a "core" option already default to the C tracer.
        with contextlib.suppress(Exception):
            self._cov.set_option("run:core", "ctrace")
        self._running = False

    def start(self) -> None:
        self._cov.start()
        self._running = True

    def switch(self, context: str) -> None:
        if self._running:
            self._cov.switch_context(context)

    def stop(self) -> None:
        if self._running:
            self._running = False
            self._cov.stop()

    @property
    def running(self) -> bool:
        return self._running

    def export(self) -> RawCoverage:
        """Coverage of project files, keyed by normalized path."""
        return export_data(self._cov.get_data(), self.file_filter, os.getcwd())


class OutcomeTracker:
    """Turns pytest phase reports into one passed/failed verdict per test.

    * failed if any phase (setup, call, teardown) failed or errored
    * skipped tests are ignored
    * an xfail that fails counts as passed, a non-strict xpass as passed,
      a strict xpass as failed (pytest reports it as a failure)
    """

    def __init__(self) -> None:
        self._seen: dict[str, None] = {}
        self._failed: set[str] = set()
        self._skipped: set[str] = set()

    def record(self, report: Any) -> None:
        nodeid: str = report.nodeid
        self._seen.setdefault(nodeid, None)
        if report.failed:
            self._failed.add(nodeid)
        elif report.skipped and not hasattr(report, "wasxfail"):
            self._skipped.add(nodeid)

    def failed(self) -> set[str]:
        return set(self._failed)

    def passed(self) -> set[str]:
        return {t for t in self._seen if t not in self._failed and t not in self._skipped}

    def skipped(self) -> set[str]:
        return self._skipped - self._failed

    def merge_ids(self, ids: Iterable[str]) -> None:  # pragma: no cover - convenience
        for nodeid in ids:
            self._seen.setdefault(nodeid, None)
