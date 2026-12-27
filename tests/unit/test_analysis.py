from __future__ import annotations

from pathlib import Path

import pytest

from pytest_suspect.analysis import (
    RunData,
    analyze,
    assess_confidence,
    load_run,
    save_run,
)
from pytest_suspect.collect import RawCoverage, normalize_path
from pytest_suspect.config import Settings
from pytest_suspect.rank import RankedUnit

CODE = "def good(x):\n    return x\n\n\ndef bad(x):\n    return -x\n"


def make_run(tmp_path: Path, failed: list[str], passed: list[str], **kw: object) -> RunData:
    path = tmp_path / "mod.py"
    path.write_text(CODE)
    file = normalize_path(str(path))
    everyone = set(failed) | set(passed)
    hits = {file: {2: set(everyone), 6: set(failed) | {passed[0]} if passed else set(failed)}}
    return RunData(
        rootdir=normalize_path(str(tmp_path)),
        sources=[normalize_path(str(tmp_path))],
        passed=passed,
        failed=failed,
        coverage=RawCoverage(hits=hits, statements={file: {1, 2, 5, 6}}),
        **kw,  # type: ignore[arg-type]
    )


PASSING = [f"p{i}" for i in range(6)]
NO_GIT = Settings(diff=False)


def test_ok(tmp_path: Path) -> None:
    result = analyze(make_run(tmp_path, ["f1", "f2"], PASSING), NO_GIT)
    assert result.ok
    assert result.units[0].name == "mod.bad"
    assert result.total_failed == 2
    assert result.total_passed == 6
    assert result.uncovered_lines == 2
    assert result.confidence is not None
    assert result.warnings == []


def test_no_failures(tmp_path: Path) -> None:
    result = analyze(make_run(tmp_path, [], PASSING), NO_GIT)
    assert result.status == "no-failures"
    assert result.message == "All tests passed, nothing to localize."


def test_only_flaky_failures(tmp_path: Path) -> None:
    result = analyze(make_run(tmp_path, ["f1"], PASSING, flaky=["f1"]), NO_GIT)
    assert result.status == "no-failures"
    assert "flaky" in result.message


def test_no_tests(tmp_path: Path) -> None:
    run = make_run(tmp_path, [], ["p0"])
    run.passed = []
    assert analyze(run, NO_GIT).status == "no-tests"


def test_collection_error(tmp_path: Path) -> None:
    result = analyze(make_run(tmp_path, ["f1"], PASSING, collection_errors=1), NO_GIT)
    assert result.status == "collection-error"
    assert "collection error" in result.message


def test_no_coverage(tmp_path: Path) -> None:
    run = make_run(tmp_path, ["f1"], PASSING)
    run.coverage = RawCoverage()
    result = analyze(run, NO_GIT)
    assert result.status == "no-coverage"
    assert "--suspect-source" in result.message


def test_all_tests_fail_warns(tmp_path: Path) -> None:
    run = make_run(tmp_path, ["f1", "f2"], [])
    result = analyze(run, NO_GIT)
    assert result.ok
    assert "All tests failed" in result.warnings[0]
    assert result.confidence is not None
    assert result.confidence.level == "low"


def test_few_passing_tests_warn(tmp_path: Path) -> None:
    result = analyze(make_run(tmp_path, ["f1"], ["p1", "p2"]), NO_GIT)
    assert "Only 2 passing" in result.warnings[0]


def test_per_test(tmp_path: Path) -> None:
    result = analyze(make_run(tmp_path, ["f1", "f2"], PASSING), NO_GIT.replace(per_test=True))
    assert set(result.per_test) == {"f1", "f2"}
    assert result.per_test["f1"][0].name == "mod.bad"
    assert result.per_test["f1"][0].total_failed == 1


def test_bad_base_warns(tmp_path: Path) -> None:
    result = analyze(make_run(tmp_path, ["f1"], PASSING), Settings(base="nope-ref"))
    assert any("nope-ref" in w for w in result.warnings)


def unit(score: float, rank: int = 1) -> RankedUnit:
    return RankedUnit(rank, "n", "function", "f", "f", 1, score, score)


@pytest.mark.parametrize(
    ("scores", "failed", "passed", "level"),
    [
        ([0.9, 0.5], 3, 10, "high"),
        ([0.9, 0.5], 1, 10, "medium"),
        ([0.9, 0.84], 3, 10, "medium"),
        ([0.9, 0.89], 1, 10, "low"),
        ([0.9, 0.9], 3, 10, "low"),
        ([0.9, 0.5], 3, 2, "low"),
        ([0.9, 0.5], 3, 0, "low"),
        ([0.9], 2, 10, "high"),
        ([], 2, 10, "low"),
    ],
)
def test_confidence(scores: list[float], failed: int, passed: int, level: str) -> None:
    units = [unit(s, i + 1) for i, s in enumerate(scores)]
    assert assess_confidence(units, failed, passed).level == level


def test_cache_roundtrip(tmp_path: Path) -> None:
    run = make_run(tmp_path, ["f1"], PASSING, flaky=["p9"])
    cache = tmp_path / ".pytest-suspect"
    save_run(run, cache)
    assert (cache / ".gitignore").read_text().strip().endswith("*")
    loaded = load_run(cache)
    assert loaded.failed == run.failed
    assert loaded.flaky == ["p9"]
    assert loaded.coverage.hits == run.coverage.hits
    assert loaded.sources == run.sources
    assert analyze(loaded, NO_GIT).units[0].name == "mod.bad"


def test_cache_schema_mismatch(tmp_path: Path) -> None:
    cache = tmp_path / ".pytest-suspect"
    cache.mkdir()
    (cache / "last-run.json").write_text('{"schema": 999}')
    with pytest.raises(ValueError, match="incompatible"):
        load_run(cache)
