from __future__ import annotations

import pytest

from pytest_suspect.spectrum import Counts, Spectrum, popcount


def make() -> Spectrum:
    hits = {
        "a.py": {1: ["t_pass1", "t_fail1"], 2: ["t_fail1", "t_fail2"], 3: ["t_skip"]},
        "b.py": {5: ["t_pass1", "t_pass2"]},
    }
    return Spectrum.from_hits(hits, passed=["t_pass1", "t_pass2"], failed=["t_fail1", "t_fail2"])


def test_popcount() -> None:
    assert popcount(0) == 0
    assert popcount(0b1011) == 3
    assert popcount(1 << 500) == 1


def test_totals() -> None:
    spectrum = make()
    assert spectrum.total_failed == 2
    assert spectrum.total_passed == 2
    assert spectrum.failing_tests() == ["t_fail1", "t_fail2"]
    assert spectrum.passing_tests() == ["t_pass1", "t_pass2"]


def test_counts_per_line() -> None:
    spectrum = make()
    assert spectrum.counts(spectrum.coverage["a.py"][1]) == Counts(ef=1, ep=1, nf=1, np=1)
    assert spectrum.counts(spectrum.coverage["a.py"][2]) == Counts(ef=2, ep=0, nf=0, np=2)
    assert spectrum.counts(spectrum.coverage["b.py"][5]) == Counts(ef=0, ep=2, nf=2, np=0)


def test_unknown_tests_and_their_lines_are_dropped() -> None:
    assert 3 not in make().coverage["a.py"]


def test_failed_wins_over_passed() -> None:
    spectrum = Spectrum.from_hits({"x.py": {1: ["t"]}}, passed=["t"], failed=["t"])
    assert spectrum.total_failed == 1
    assert spectrum.total_passed == 0


def test_tests_in() -> None:
    spectrum = make()
    assert spectrum.tests_in(spectrum.coverage["a.py"][2]) == ["t_fail1", "t_fail2"]


def test_only_failing() -> None:
    single = make().only_failing("t_fail2")
    assert single.total_failed == 1
    assert single.total_passed == 2
    assert single.counts(single.coverage["a.py"][1]) == Counts(ef=0, ep=1, nf=1, np=1)


def test_only_failing_rejects_passing_test() -> None:
    with pytest.raises(ValueError, match="not a failing test"):
        make().only_failing("t_pass1")


def test_large_suite_is_sparse() -> None:
    tests = [f"t{i}" for i in range(5000)]
    hits = {"big.py": {1: tests[:10], 2: tests[-1:]}}
    spectrum = Spectrum.from_hits(hits, passed=tests[1:], failed=tests[:1])
    assert spectrum.counts(spectrum.coverage["big.py"][1]) == Counts(1, 9, 0, 4990)
