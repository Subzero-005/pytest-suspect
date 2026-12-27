"""pytest plugin: ``pytest --suspect``.

Roles:

* single process - measures coverage, records outcomes, analyzes, reports
* xdist worker - measures coverage, records outcomes, ships raw data to the controller
* xdist controller - merges worker data, analyzes, reports

The plugin never changes test outcomes or the exit code: any internal error is
reported as one warning line and the run carries on.
"""

from __future__ import annotations

import contextlib
import os
import shutil
from collections.abc import Generator
from pathlib import Path
from typing import Any, Optional

import pytest

from .analysis import Analysis, RunData, analyze, cache_dir_for, save_run
from .collect import (
    RERUN_CONTEXT,
    CoverageCollector,
    FileFilter,
    OutcomeTracker,
    RawCoverage,
    SharedCollector,
    detect_sources,
    export_data,
    normalize_path,
)
from .config import AGGREGATES, LEVELS, Settings, load_file_config, resolve_settings
from .formulas import FORMULAS
from .report import write_files
from .report.terminal import render_terminal

PLUGIN_NAME = "pytest-suspect-session"
WORKER_KEY = "pytest_suspect"


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("suspect", "fault localization (pytest-suspect)")
    group.addoption(
        "--suspect",
        action="store_true",
        default=False,
        help="when tests fail, rank the code most likely to contain the bug",
    )
    group.addoption(
        "--suspect-top", type=int, default=None, metavar="N", help="suspects to show (default 5)"
    )
    group.addoption(
        "--suspect-formula",
        choices=sorted(FORMULAS),
        default=None,
        help="suspiciousness formula (default ochiai)",
    )
    group.addoption(
        "--suspect-level",
        choices=LEVELS,
        default=None,
        help="rank functions, classes, lines or files (default function)",
    )
    group.addoption(
        "--suspect-aggregate",
        choices=AGGREGATES,
        default=None,
        help="combine line scores into a unit score by max or mean (default max)",
    )
    group.addoption(
        "--suspect-source",
        action="append",
        default=None,
        metavar="PATH",
        help="project source to measure (repeatable; default src/ or the rootdir)",
    )
    group.addoption(
        "--suspect-exclude",
        action="append",
        default=None,
        metavar="GLOB",
        help="exclude matching files (relative to rootdir) from ranking (repeatable)",
    )
    group.addoption(
        "--suspect-base",
        default=None,
        metavar="REF",
        help="git ref to diff against (default merge-base with main/master)",
    )
    group.addoption(
        "--suspect-diff-weight",
        type=float,
        default=None,
        metavar="X",
        help="score multiplier for lines changed in the diff (default 1.5)",
    )
    group.addoption(
        "--suspect-no-diff",
        dest="suspect_diff",
        action="store_const",
        const=False,
        default=None,
        help="do not boost code changed in git",
    )
    group.addoption(
        "--suspect-per-test",
        action="store_const",
        const=True,
        default=None,
        help="also show the top suspects for each failing test",
    )
    group.addoption(
        "--suspect-rerun",
        type=int,
        default=None,
        metavar="N",
        help="re-run failures N times and ignore tests that pass on any rerun (flaky)",
    )
    group.addoption("--suspect-json", default=None, metavar="PATH", help="write a JSON report")
    group.addoption(
        "--suspect-md", default=None, metavar="PATH", help="write a Markdown report (PR comments)"
    )
    group.addoption("--suspect-sarif", default=None, metavar="PATH", help="write a SARIF report")
    group.addoption(
        "--suspect-no-cache",
        dest="suspect_cache",
        action="store_const",
        const=False,
        default=None,
        help="do not save raw data to .pytest-suspect/",
    )


_CLI_KEYS = {
    "formula": "suspect_formula",
    "top": "suspect_top",
    "level": "suspect_level",
    "aggregate": "suspect_aggregate",
    "source": "suspect_source",
    "exclude": "suspect_exclude",
    "diff": "suspect_diff",
    "base": "suspect_base",
    "diff_weight": "suspect_diff_weight",
    "per_test": "suspect_per_test",
    "rerun": "suspect_rerun",
    "json": "suspect_json",
    "md": "suspect_md",
    "sarif": "suspect_sarif",
    "cache": "suspect_cache",
}


_CORE_ENV = "COVERAGE_CORE"
_SET_CORE_KEY = pytest.StashKey[bool]()


def _tracer_core() -> str:
    """A coverage core that records dynamic contexts, preferring the C tracer."""
    try:
        from coverage.tracer import CTracer  # noqa: F401
    except ImportError:
        return "pytrace"
    return "ctrace"


@pytest.hookimpl(hookwrapper=True)
def pytest_load_initial_conftests(
    early_config: pytest.Config, parser: pytest.Parser, args: list[str]
) -> Generator[None, None, None]:
    """Before pytest-cov starts measuring, make sure it uses a core that keeps contexts.

    coverage.py's sys.monitoring core (the default on Python 3.14+) cannot record
    which test ran each line. The core only changes how lines are traced, not
    which lines count as covered.
    """
    namespace = early_config.known_args_namespace
    if (
        getattr(namespace, "suspect", False)
        and getattr(namespace, "cov_source", None)
        and not getattr(namespace, "no_cov", False)
        and _CORE_ENV not in os.environ
    ):
        os.environ[_CORE_ENV] = _tracer_core()
        early_config.stash[_SET_CORE_KEY] = True
    yield


def _uses_sysmon(cov: Any) -> bool:
    try:
        info = dict(cov.sys_info())
    except Exception:
        return False
    return "monitor" in str(info.get("core", "")).lower()


@pytest.hookimpl(trylast=True)
def pytest_configure(config: pytest.Config) -> None:
    if not config.getoption("suspect", False):
        return
    plugin = SuspectPlugin(config)
    config.pluginmanager.register(plugin, PLUGIN_NAME)
    plugin.start()


def _xdist_role(config: pytest.Config) -> str:
    if hasattr(config, "workerinput"):
        return "worker"
    dist = getattr(config.option, "dist", "no")
    if dist and dist != "no":
        return "controller"
    return "single"


class SuspectPlugin:
    def __init__(self, config: pytest.Config) -> None:
        self.config = config
        self.role = _xdist_role(config)
        self.rootdir = normalize_path(str(config.rootpath))
        cli = {key: config.getoption(opt, None) for key, opt in _CLI_KEYS.items()}
        file_config, warnings = load_file_config(config.rootpath)
        self.settings: Settings
        self.settings, more = resolve_settings(cli, file_config)
        self.warnings: list[str] = warnings + more
        self.tracker = OutcomeTracker()
        self.collector: Optional[CoverageCollector | SharedCollector] = None
        #: "pytest-cov" or "coverage" when sharing someone else's measurement
        self.shared: Optional[str] = None
        self.file_filter: Optional[FileFilter] = None
        self.sources: list[str] = []
        self.coverage = RawCoverage()
        self.flaky: set[str] = set()
        self.collection_errors = 0
        self.analysis: Optional[Analysis] = None
        self.error: Optional[str] = None
        self.disabled: Optional[str] = None
        self.written: list[Path] = []

    # -- error handling -------------------------------------------------
    def _fail(self, where: str, exc: BaseException) -> None:
        if self.error is None:
            self.error = f"internal error while {where}: {type(exc).__name__}: {exc}"
        if self.collector is not None:
            with contextlib.suppress(Exception):
                self.collector.stop()
            self.collector = None

    # -- lifecycle -------------------------------------------------------
    def start(self) -> None:
        try:
            paths = detect_sources(self.config.rootpath, self.settings.source)
            self.sources = [normalize_path(str(p)) for p in paths]
            self.file_filter = FileFilter(self.rootdir, self.sources, self.settings.exclude)
            cov_plugin = self._active_pytest_cov()
            import coverage

            current = coverage.Coverage.current()
            if current is not None and _uses_sysmon(current):
                self.disabled = (
                    "the running coverage measurement uses sys.monitoring, which cannot "
                    "record which test ran each line. Re-run with COVERAGE_CORE=ctrace."
                )
                return
            if cov_plugin is not None:
                # Share pytest-cov's measurement; it also merges xdist workers.
                self.shared = "pytest-cov"
                self.collector = SharedCollector(lambda: self._pytest_cov_data(cov_plugin))
                return
            if self.role == "controller":
                return
            if current is not None:  # e.g. ``coverage run -m pytest``
                self.shared = "coverage"
                self.collector = SharedCollector(current.get_data)
                return
            self.collector = CoverageCollector([Path(s) for s in self.sources], self.file_filter)
            self.collector.start()
        except Exception as exc:
            self._fail("starting coverage", exc)

    def _active_pytest_cov(self) -> Any:
        plugin = self.config.pluginmanager.get_plugin("_cov")
        if plugin is None or getattr(plugin, "_disabled", False):
            return None
        if getattr(getattr(plugin, "options", None), "no_cov", False):
            return None
        return plugin

    @staticmethod
    def _pytest_cov_data(cov_plugin: Any) -> Any:
        cov = getattr(getattr(cov_plugin, "cov_controller", None), "cov", None)
        return cov.get_data() if cov is not None else None

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(
        self, item: pytest.Item, nextitem: Optional[pytest.Item]
    ) -> Generator[None, None, None]:
        # Setup, call and teardown all count for the test. The context is only
        # reset after the last test, which halves the number of switches.
        if self.collector is not None:
            try:
                self.collector.switch(item.nodeid)
            except Exception as exc:
                self._fail("switching coverage context", exc)
        yield
        if nextitem is None and self.collector is not None:
            try:
                self.collector.switch("")
            except Exception as exc:
                self._fail("switching coverage context", exc)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        try:
            self.tracker.record(report)
        except Exception as exc:
            self._fail("recording a test outcome", exc)

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.failed:
            self.collection_errors += 1

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtestloop(self, session: pytest.Session) -> Generator[None, Any, None]:
        outcome = yield
        excinfo = getattr(outcome, "excinfo", None)
        try:
            if self.settings.rerun and excinfo is None and self.role != "controller":
                self._rerun_failures(session)
        except Exception as exc:
            self._fail("re-running failures", exc)
        self._stop_and_export()

    def _rerun_failures(self, session: pytest.Session) -> None:
        from _pytest.runner import runtestprotocol

        failed = self.tracker.failed()
        items = [item for item in session.items if item.nodeid in failed]
        for item in items:
            if self.collector is not None:
                self.collector.switch(RERUN_CONTEXT)
            for _ in range(self.settings.rerun):
                reports = runtestprotocol(item, log=False, nextitem=None)
                if not any(r.failed for r in reports):
                    self.flaky.add(item.nodeid)
                    break
        if self.collector is not None:
            self.collector.switch("")

    def _stop_and_export(self) -> None:
        # A shared measurement is read in pytest_sessionfinish, once its owner has
        # stopped and combined it.
        if self.collector is None or isinstance(self.collector, SharedCollector):
            return
        try:
            self.collector.stop()
            self.coverage.merge(self.collector.export())
        except Exception as exc:
            self._fail("reading coverage data", exc)
        self.collector = None

    def _export_shared(self) -> None:
        collector = self.collector
        if not isinstance(collector, SharedCollector):
            return
        self.collector = None
        if self.role == "worker" and self.shared == "pytest-cov":
            return  # pytest-cov ships worker data to the controller itself
        try:
            data = collector.data()
            if data is not None and self.file_filter is not None:
                base = str(self.config.invocation_params.dir)
                self.coverage.merge(export_data(data, self.file_filter, base))
        except Exception as exc:
            self._fail("reading the shared coverage data", exc)

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node: Any, error: Any) -> None:
        """xdist controller: merge one worker's data."""
        try:
            payload = getattr(node, "workeroutput", {}).get(WORKER_KEY)
            if not payload:
                return
            if payload.get("error") and self.error is None:
                self.error = f"on a worker: {payload['error']}"
            self.coverage.merge(RawCoverage.from_wire(payload.get("coverage", {})))
            self.flaky.update(payload.get("flaky", []))
        except Exception as exc:
            self._fail("merging xdist worker data", exc)

    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        self._stop_and_export()
        self._export_shared()
        if self.role == "worker":
            payload: dict[str, Any] = {"flaky": sorted(self.flaky), "error": self.error}
            try:
                payload["coverage"] = self.coverage.to_wire()
            except Exception as exc:
                payload["error"] = payload["error"] or f"{type(exc).__name__}: {exc}"
            self.config.workeroutput[WORKER_KEY] = payload  # type: ignore[attr-defined]
            return
        if self.disabled or self.error:
            return
        try:
            run = RunData(
                rootdir=self.rootdir,
                sources=self.sources,
                passed=sorted(self.tracker.passed()),
                failed=sorted(self.tracker.failed()),
                coverage=self.coverage,
                flaky=sorted(self.flaky),
                collection_errors=self.collection_errors,
            )
            if self.settings.cache:
                try:
                    save_run(run, cache_dir_for(self.rootdir))
                except OSError as exc:
                    self.warnings.append(f"could not write cache: {exc}")
            self.analysis = analyze(run, self.settings)
            self.analysis.warnings[:0] = self.warnings
            self.written = write_files(self.analysis, Path(self.rootdir))
        except Exception as exc:
            self._fail("ranking suspects", exc)

    @pytest.hookimpl(tryfirst=True)
    def pytest_unconfigure(self, config: pytest.Config) -> None:
        if config.stash.get(_SET_CORE_KEY, False):
            os.environ.pop(_CORE_ENV, None)
        if self.collector is not None:
            with contextlib.suppress(Exception):
                self.collector.stop()
        if self.role == "worker":
            return
        reporter = config.pluginmanager.get_plugin("terminalreporter")
        if reporter is None:
            return
        try:
            self._report(reporter)
        except Exception as exc:
            reporter.write_line(f"pytest-suspect: could not print the report ({exc})", yellow=True)

    def _report(self, reporter: Any) -> None:
        if self.disabled:
            reporter.write_line(f"pytest-suspect: disabled: {self.disabled}", yellow=True)
            return
        if self.error:
            reporter.write_line(
                f"pytest-suspect: {self.error}. Tests and exit code are unaffected.",
                yellow=True,
            )
            return
        if self.analysis is None:
            return
        width = getattr(getattr(reporter, "_tw", None), "fullwidth", None) or (
            shutil.get_terminal_size((100, 24)).columns
        )
        render_terminal(
            reporter,
            self.analysis,
            color=bool(getattr(reporter, "hasmarkup", False)),
            width=width,
            verbose=self.config.getoption("verbose", 0) or 0,
        )
        for path in self.written:
            try:
                shown = os.path.relpath(path)
            except ValueError:  # another drive on Windows
                shown = str(path)
            reporter.write_line(f"pytest-suspect: wrote {shown}")
