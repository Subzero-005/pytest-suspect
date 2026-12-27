from __future__ import annotations

from pathlib import Path

import pytest

from pytest_suspect.collect import normalize_path
from pytest_suspect.formulas import FORMULAS
from pytest_suspect.gitdiff import DiffInfo
from pytest_suspect.mapping import module_name
from pytest_suspect.rank import file_map_cache, rank_units, score_lines, tied_at_top
from pytest_suspect.spectrum import Spectrum

CODE = """\
def entry(x):
    return helper(x) + other(x)


def helper(x):
    if x > 10:
        return x - 1
    return x


def other(x):
    return 0


class Box:
    def open(self):
        return 1

    def close(self):
        return 2
"""
# line numbers: entry 1-2, helper 5-8 (bug branch line 7), other 11-12, Box 15-20


@pytest.fixture
def project(tmp_path: Path) -> tuple[str, str]:
    path = tmp_path / "mod.py"
    path.write_text(CODE)
    return normalize_path(str(tmp_path)), normalize_path(str(path))


def rank(root: str, spectrum: Spectrum, **kwargs: object) -> list:  # type: ignore[type-arg]
    file_map = file_map_cache(lambda p: module_name(p, [root]))
    formula = kwargs.pop("formula", FORMULAS["ochiai"])
    return rank_units(spectrum, formula, file_map, rootdir=root, **kwargs)  # type: ignore[arg-type]


def spectrum_for(file: str) -> Spectrum:
    hits = {
        file: {
            2: ["f1", "f2", "p1", "p2", "p3"],
            6: ["f1", "f2", "p1", "p2", "p3"],
            7: ["f1", "f2"],
            8: ["p1", "p2", "p3"],
            12: ["f1", "f2", "p1", "p2", "p3"],
            17: ["p1"],
            20: ["f1", "p1", "p2"],
        }
    }
    return Spectrum.from_hits(hits, passed=["p1", "p2", "p3"], failed=["f1", "f2"])


def test_buggy_function_ranks_first(project: tuple[str, str]) -> None:
    root, file = project
    units = rank(root, spectrum_for(file))
    assert units[0].name == "mod.helper"
    assert units[0].line == 7
    assert units[0].score == pytest.approx(1.0)
    assert units[0].failing_tests == ["f1", "f2"]
    assert units[0].passing_count == 3
    assert [u.rank for u in units] == list(range(1, len(units) + 1))


def test_zero_score_units_are_not_ranked(project: tuple[str, str]) -> None:
    root, file = project
    names = [u.name for u in rank(root, spectrum_for(file))]
    assert "mod.Box.open" not in names  # only run by a passing test


def test_tie_break_prefers_fewer_passing_tests(project: tuple[str, str]) -> None:
    root, file = project
    # entry (line 2) and other (line 12) both have ef=2, ep=3 -> same score, same passing
    # count, so file/line order decides; Box.close has ef=1 so it scores lower.
    units = rank(root, spectrum_for(file))
    tied = [u for u in units if u.name in ("mod.entry", "mod.other")]
    assert [u.name for u in tied] == ["mod.entry", "mod.other"]
    hits = {file: {2: ["f1", "p1", "p2"], 12: ["f1", "p1"]}}
    spec = Spectrum.from_hits(hits, passed=["p1", "p2"], failed=["f1"])
    # entry: ef=1 ep=2 -> 0.577; other: ef=1 ep=1 -> 0.707; no tie, other first.
    assert rank(root, spec)[0].name == "mod.other"
    hits = {file: {2: ["f1", "p1"], 12: ["f1", "p2"], 13: []}}
    spec = Spectrum.from_hits(hits, passed=["p1", "p2"], failed=["f1"])
    units = rank(root, spec)
    assert tied_at_top(units) == 2


def test_fewer_passing_breaks_exact_ties(project: tuple[str, str]) -> None:
    root, file = project
    # helper: line 7 ef=1 ep=0 (score 1.0), line 8 adds 2 passing tests to the unit
    # Box.close: line 20 ef=1 ep=0 (score 1.0), no other lines
    hits = {file: {7: ["f1"], 8: ["p1", "p2"], 20: ["f1"]}}
    spec = Spectrum.from_hits(hits, passed=["p1", "p2"], failed=["f1"])
    units = rank(root, spec)
    assert [u.name for u in units[:2]] == ["mod.Box.close", "mod.helper"]


def test_diff_boost_reorders_and_marks(project: tuple[str, str]) -> None:
    root, file = project
    diff = DiffInfo(base="abc", lines={file: {12}})
    units = rank(root, spectrum_for(file), diff=diff, diff_weight=1.5)
    other = next(u for u in units if u.name == "mod.other")
    assert other.changed
    assert other.rank_score == pytest.approx(other.score * 1.5)
    assert other.rank < next(u for u in units if u.name == "mod.entry").rank
    assert not units[0].changed or units[0].name == "mod.other"


def test_changed_wins_exact_tie(project: tuple[str, str]) -> None:
    root, file = project
    hits = {file: {7: ["f1"], 20: ["f1"]}}
    spec = Spectrum.from_hits(hits, passed=["p1"], failed=["f1"])
    diff = DiffInfo(base="abc", lines={file: {20}})
    units = rank(root, spec, diff=diff, diff_weight=1.0)
    assert units[0].name == "mod.Box.close"
    assert units[0].changed


def test_class_level(project: tuple[str, str]) -> None:
    root, file = project
    units = rank(root, spectrum_for(file), level="class")
    names = [u.name for u in units]
    assert "module:mod" in names  # free functions group under their module
    assert "mod.Box" in names
    assert units[0].name == "module:mod"


def test_line_level(project: tuple[str, str]) -> None:
    root, file = project
    units = rank(root, spectrum_for(file), level="line")
    assert (units[0].name, units[0].line, units[0].kind) == ("mod.helper", 7, "line")
    assert len({(u.path, u.line) for u in units}) == len(units)


def test_file_level(project: tuple[str, str]) -> None:
    root, file = project
    units = rank(root, spectrum_for(file), level="file")
    assert [u.name for u in units] == ["mod.py"]
    assert units[0].line == 7


def test_mean_aggregate_dilutes(project: tuple[str, str]) -> None:
    root, file = project
    max_units = {u.name: u for u in rank(root, spectrum_for(file))}
    mean_units = {u.name: u for u in rank(root, spectrum_for(file), aggregate="mean")}
    assert mean_units["mod.helper"].score < max_units["mod.helper"].score


def test_unbounded_formula_rescaled(project: tuple[str, str]) -> None:
    _root, file = project
    lines = score_lines(spectrum_for(file), FORMULAS["dstar"])
    assert max(ls.score for ls in lines) == 1.0
    assert all(0.0 <= ls.score <= 1.0 for ls in lines)
    finite_top = sorted({ls.score for ls in lines})[-2]
    assert finite_top <= 0.99


@pytest.mark.parametrize("name", sorted(FORMULAS))
def test_every_formula_finds_the_bug(project: tuple[str, str], name: str) -> None:
    root, file = project
    assert rank(root, spectrum_for(file), formula=FORMULAS[name])[0].name == "mod.helper"


def test_tied_at_top_empty() -> None:
    assert tied_at_top([]) == 0
