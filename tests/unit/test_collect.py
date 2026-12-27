from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from pytest_suspect.collect import (
    FileFilter,
    OutcomeTracker,
    RawCoverage,
    detect_sources,
    is_test_file,
    relative_posix,
)


def report(nodeid: str, when: str, outcome: str, wasxfail: bool = False) -> SimpleNamespace:
    rep = SimpleNamespace(
        nodeid=nodeid,
        when=when,
        outcome=outcome,
        failed=outcome == "failed",
        passed=outcome == "passed",
        skipped=outcome == "skipped",
    )
    if wasxfail:
        rep.wasxfail = "reason"
    return rep


def test_outcomes() -> None:
    tracker = OutcomeTracker()
    for rep in [
        report("ok", "setup", "passed"),
        report("ok", "call", "passed"),
        report("ok", "teardown", "passed"),
        report("bad", "call", "failed"),
        report("setup_err", "setup", "failed"),
        report("teardown_err", "call", "passed"),
        report("teardown_err", "teardown", "failed"),
        report("skip", "setup", "skipped"),
        report("xfail_failed", "call", "skipped", wasxfail=True),
        report("xpass", "call", "passed", wasxfail=True),
        report("xpass_strict", "call", "failed"),
        report("rerun", "call", "rerun"),
        report("rerun", "call", "passed"),
    ]:
        tracker.record(rep)
    assert tracker.failed() == {"bad", "setup_err", "teardown_err", "xpass_strict"}
    assert tracker.passed() == {"ok", "xfail_failed", "xpass", "rerun"}
    assert tracker.skipped() == {"skip"}


def test_detect_sources(tmp_path: Path) -> None:
    assert detect_sources(tmp_path) == [tmp_path.resolve()]
    (tmp_path / "src").mkdir()
    assert detect_sources(tmp_path) == [(tmp_path / "src").resolve()]
    assert detect_sources(tmp_path, ["lib"]) == [(tmp_path / "lib").resolve()]


def test_is_test_file() -> None:
    assert is_test_file("/a/test_x.py")
    assert is_test_file("/a/x_test.py")
    assert is_test_file("/a/conftest.py")
    assert not is_test_file("/a/testing_utils.py")
    assert not is_test_file("/a/contest.py")


def test_file_filter(tmp_path: Path) -> None:
    root = str(tmp_path)
    keep = FileFilter(root, [root], exclude=["pkg/generated/*"])
    assert keep(str(tmp_path / "pkg" / "core.py"))
    assert not keep(str(tmp_path / "pkg" / "generated" / "x.py"))
    assert not keep(str(tmp_path / "tests" / "helpers.py"))
    assert not keep(str(tmp_path / ".venv" / "lib" / "site-packages" / "x.py"))
    assert not keep(str(tmp_path / "pkg" / "test_core.py"))
    assert not keep(str(tmp_path / "pkg" / "data.txt"))
    assert not keep("/somewhere/else/mod.py")


def test_file_filter_root_inside_a_tests_folder(tmp_path: Path) -> None:
    root = tmp_path / "tests" / "project"
    keep = FileFilter(str(root), [str(root)])
    assert keep(str(root / "pkg" / "core.py"))


def test_relative_posix(tmp_path: Path) -> None:
    assert relative_posix(str(tmp_path / "a" / "b.py"), str(tmp_path)) == "a/b.py"
    assert relative_posix("/x/y.py", str(tmp_path)).endswith("x/y.py")


def test_raw_coverage_roundtrip_merge_and_uncovered() -> None:
    a = RawCoverage(hits={"f.py": {1: {"t1"}, 2: {"t1", "t2"}}}, statements={"f.py": {1, 2, 3}})
    b = RawCoverage(hits={"f.py": {3: {"t3"}}, "g.py": {1: {"t3"}}}, statements={"g.py": {1, 2}})
    restored = RawCoverage.from_wire(a.to_wire())
    assert restored == a
    assert a.uncovered_count() == 1
    a.merge(b)
    assert a.hits["f.py"][3] == {"t3"}
    assert a.uncovered_count() == 1  # g.py line 2


def test_raw_coverage_path_mapping() -> None:
    raw = RawCoverage(hits={"/root/f.py": {1: {"t"}}}, statements={"/root/f.py": {1}})
    wire = raw.to_wire(lambda p: p.replace("/root/", ""))
    assert list(wire["hits"]) == ["f.py"]
    back = RawCoverage.from_wire(wire, lambda p: "/new/" + p)
    assert back.hits == {"/new/f.py": {1: {"t"}}}
