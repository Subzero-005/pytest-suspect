from __future__ import annotations

import itertools
import math

import pytest

from pytest_suspect.formulas import (
    FORMULAS,
    dstar,
    get_formula,
    ochiai,
    register_formula,
    tarantula,
)


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ((2, 1, 0, 5), 2 / math.sqrt(2 * 3)),  # 0.8165
        ((1, 0, 1, 10), 1 / math.sqrt(2)),  # 0.7071
        ((3, 0, 0, 0), 1.0),
        ((1, 3, 1, 0), 1 / math.sqrt(2 * 4)),  # 0.3536
        ((0, 5, 2, 0), 0.0),
        ((0, 0, 0, 0), 0.0),
    ],
)
def test_ochiai(counts: tuple[int, int, int, int], expected: float) -> None:
    assert ochiai(*counts) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ((2, 1, 0, 3), 0.8),  # (2/2) / (2/2 + 1/4)
        ((1, 2, 1, 2), 0.5),  # (1/2) / (1/2 + 2/4)
        ((1, 0, 0, 0), 1.0),  # no passing tests at all
        ((3, 0, 1, 6), 1.0),  # never run by a passing test
        ((0, 4, 2, 0), 0.0),
        ((0, 0, 0, 0), 0.0),
    ],
)
def test_tarantula(counts: tuple[int, int, int, int], expected: float) -> None:
    assert tarantula(*counts) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ((2, 1, 1, 5), 2.0),  # 2^2 / (1 + 1)
        ((3, 2, 1, 0), 9 / 3),  # 3^2 / (2 + 1)
        ((1, 4, 0, 0), 0.25),
        ((0, 1, 1, 1), 0.0),
    ],
)
def test_dstar(counts: tuple[int, int, int, int], expected: float) -> None:
    assert dstar(*counts) == pytest.approx(expected)


def test_dstar_perfect_element_is_infinite() -> None:
    assert dstar(3, 0, 0, 4) == math.inf


def test_dstar_star_parameter() -> None:
    assert dstar(3, 2, 1, 0, star=3) == pytest.approx(27 / 3)


@pytest.mark.parametrize("name", sorted(FORMULAS))
def test_formulas_never_raise_and_bounded_ones_stay_in_range(name: str) -> None:
    formula = FORMULAS[name]
    for ef, ep, nf, np in itertools.product(range(4), repeat=4):
        value = formula(ef, ep, nf, np)
        assert value >= 0
        if formula.bounded:
            assert 0.0 <= value <= 1.0
        if ef == 0:
            assert value == 0


def test_more_failing_coverage_is_more_suspicious() -> None:
    for name, formula in FORMULAS.items():
        assert formula(3, 1, 0, 9) > formula(1, 1, 2, 9), name
        assert formula(2, 0, 0, 10) > formula(2, 5, 0, 5), name


def test_get_formula_is_case_insensitive() -> None:
    assert get_formula("Ochiai").name == "ochiai"


def test_get_formula_unknown() -> None:
    with pytest.raises(ValueError, match="choose one of"):
        get_formula("nope")


def test_register_formula() -> None:
    try:
        formula = register_formula("JustEf", lambda ef, ep, nf, np: float(ef), bounded=False)
        assert get_formula("justef") is formula
        assert formula(4, 0, 0, 0) == 4.0
    finally:
        FORMULAS.pop("justef", None)
