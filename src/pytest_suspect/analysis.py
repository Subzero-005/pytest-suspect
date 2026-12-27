"""The localization pipeline: raw run data + settings -> ranked analysis."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from . import __version__
from .collect import RawCoverage, normalize_path, relative_posix
from .config import Settings
from .formulas import get_formula
from .gitdiff import DiffInfo, changed_lines
from .mapping import module_name
from .rank import RankedUnit, file_map_cache, rank_units, tied_at_top
from .spectrum import Spectrum

#: Below this many passing tests rankings are flagged as low confidence.
MIN_PASSING_TESTS = 5
#: Per-test view shows this many suspects for each failing test.
PER_TEST_TOP = 3
CACHE_SCHEMA = 1


@dataclass
class RunData:
    """Everything recorded during a test run; serializable to the cache."""

    rootdir: str
    sources: list[str]
    passed: list[str]
    failed: list[str]
    coverage: RawCoverage
    flaky: list[str] = field(default_factory=list)
    collection_errors: int = 0

    def to_json(self) -> dict[str, Any]:
        root = self.rootdir

        def to_rel(path: str) -> str:
            return relative_posix(path, root)

        return {
            "schema": CACHE_SCHEMA,
            "tool_version": __version__,
            "rootdir": root,
            "sources": [to_rel(s) for s in self.sources],
            "passed": sorted(self.passed),
            "failed": sorted(self.failed),
            "flaky": sorted(self.flaky),
            "collection_errors": self.collection_errors,
            "coverage": self.coverage.to_wire(to_rel),
        }

    @classmethod
    def from_json(cls, data: dict[str, Any], rootdir: Optional[str] = None) -> RunData:
        if data.get("schema") != CACHE_SCHEMA:
            raise ValueError("cache was written by an incompatible pytest-suspect version")
        root = rootdir or data["rootdir"]

        def to_abs(path: str) -> str:
            return normalize_path(os.path.join(root, path))

        return cls(
            rootdir=root,
            sources=[to_abs(s) for s in data.get("sources", [])],
            passed=list(data.get("passed", [])),
            failed=list(data.get("failed", [])),
            flaky=list(data.get("flaky", [])),
            collection_errors=int(data.get("collection_errors", 0)),
            coverage=RawCoverage.from_wire(data.get("coverage", {}), to_abs),
        )


@dataclass(frozen=True)
class Confidence:
    level: str  # "high" | "medium" | "low"
    reason: str


@dataclass
class Analysis:
    """Result of localization, consumed by every reporter."""

    status: str  # ok | no-failures | no-tests | collection-error | no-coverage
    message: str
    settings: Settings
    units: list[RankedUnit] = field(default_factory=list)
    per_test: dict[str, list[RankedUnit]] = field(default_factory=dict)
    total_failed: int = 0
    total_passed: int = 0
    flaky: list[str] = field(default_factory=list)
    uncovered_lines: int = 0
    confidence: Optional[Confidence] = None
    tied: int = 0
    warnings: list[str] = field(default_factory=list)
    diff_base: Optional[str] = None
    version: str = __version__

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def assess_confidence(units: list[RankedUnit], total_failed: int, total_passed: int) -> Confidence:
    """Confidence from the gap between #1 and #2 and the amount of evidence.

    * low: no or few (< 5) passing tests, or the top suspects are tied
    * otherwise points: relative gap >= 20% gives 2, >= 5% gives 1; two or
      more failing tests give 1 more. 3 points is high, 1-2 medium, 0 low.
    """
    if not units:
        return Confidence("low", "no suspects")
    if total_passed == 0:
        return Confidence("low", "every test failed, so nothing separates the suspects")
    if total_passed < MIN_PASSING_TESTS:
        return Confidence("low", f"only {total_passed} passing test(s)")
    tied = tied_at_top(units)
    if tied > 1:
        return Confidence("low", f"top {tied} suspects are tied")
    first = units[0].rank_score
    second = units[1].rank_score if len(units) > 1 else 0.0
    gap = (first - second) / first if first > 0 else 0.0
    points = (2 if gap >= 0.20 else 1 if gap >= 0.05 else 0) + (1 if total_failed >= 2 else 0)
    level = "high" if points >= 3 else "medium" if points >= 1 else "low"
    failing = f"{total_failed} failing test{'s' if total_failed != 1 else ''}"
    if len(units) == 1:
        return Confidence(level, f"single suspect, {failing}")
    return Confidence(level, f"#1 leads #2 by {gap:.0%}, {failing}")


def analyze(
    run: RunData,
    settings: Settings,
    *,
    diff: Optional[DiffInfo] = None,
    use_git: bool = True,
) -> Analysis:
    """Run the full pipeline on recorded data."""
    flaky = set(run.flaky)
    failed = set(run.failed) - flaky
    passed = set(run.passed) - set(run.failed)
    base = Analysis(
        status="ok",
        message="",
        settings=settings,
        total_failed=len(failed),
        total_passed=len(passed),
        flaky=sorted(flaky),
        uncovered_lines=run.coverage.uncovered_count(),
    )
    if run.collection_errors:
        base.status = "collection-error"
        base.message = (
            f"{run.collection_errors} collection error(s): tests did not all run, "
            "so localization was skipped. Fix the collection errors first."
        )
        return base
    if not failed and not passed:
        base.status = "no-tests"
        base.message = "No tests ran, nothing to localize."
        return base
    if not failed:
        base.status = "no-failures"
        if flaky:
            base.message = (
                f"Only flaky failures ({len(flaky)} test(s) passed on rerun), nothing to localize."
            )
        else:
            base.message = "All tests passed, nothing to localize."
        return base

    spectrum = Spectrum.from_hits(run.coverage.hits, passed, failed)
    if diff is None and use_git and settings.diff:
        diff = changed_lines(run.rootdir, settings.base)
        if diff is None and settings.base:
            base.warnings.append(
                f"could not diff against git ref {settings.base!r}; "
                "ranking without the changed-code boost"
            )
    if diff is not None and settings.diff:
        base.diff_base = diff.base
    else:
        diff = None

    roots = [*run.sources, run.rootdir]
    file_map = file_map_cache(lambda path: module_name(path, roots))
    formula = get_formula(settings.formula)

    def do_rank(spec: Spectrum) -> list[RankedUnit]:
        return rank_units(
            spec,
            formula,
            file_map,
            rootdir=run.rootdir,
            level=settings.level,
            aggregate=settings.aggregate,
            diff=diff,
            diff_weight=settings.diff_weight,
        )

    base.units = do_rank(spectrum)
    if not base.units:
        base.status = "no-coverage"
        sources = ", ".join(relative_posix(s, run.rootdir) or "." for s in run.sources) or "?"
        base.message = (
            "The failing tests executed no measured project code "
            f"(measured: {sources}). Point --suspect-source at your package."
        )
        return base

    if settings.per_test:
        for test in sorted(failed):
            base.per_test[test] = do_rank(spectrum.only_failing(test))[:PER_TEST_TOP]

    base.tied = tied_at_top(base.units)
    base.confidence = assess_confidence(base.units, len(failed), len(passed))
    if not passed:
        base.warnings.append(
            "All tests failed: every executed line looks equally suspicious. "
            "Add passing tests for sharper results."
        )
    elif len(passed) < MIN_PASSING_TESTS:
        base.warnings.append(
            f"Only {len(passed)} passing test(s): rankings are low confidence. "
            "More passing tests sharpen results."
        )
    return base


def cache_dir_for(rootdir: str) -> Path:
    return Path(rootdir) / ".pytest-suspect"


def save_run(run: RunData, cache_dir: Path) -> Path:
    """Write the run to ``cache_dir/last-run.json``."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    gitignore = cache_dir / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("# Created by pytest-suspect\n*\n", encoding="utf-8")
    path = cache_dir / "last-run.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(run.to_json(), separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)
    return path


def load_run(cache_dir: Path, rootdir: Optional[str] = None) -> RunData:
    """Load the last run saved in ``cache_dir`` (raises FileNotFoundError / ValueError)."""
    path = cache_dir / "last-run.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return RunData.from_json(data, rootdir)
