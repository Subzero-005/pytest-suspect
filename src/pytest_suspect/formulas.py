"""Suspiciousness formulas for spectrum-based fault localization.

Every formula receives the four spectrum counts of one code element:

* ``ef`` - failing tests that executed it
* ``ep`` - passing tests that executed it
* ``nf`` - failing tests that did not execute it
* ``np`` - passing tests that did not execute it

and returns a suspiciousness score. Formulas never raise on zero counts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

ScoreFunc = Callable[[int, int, int, int], float]


@dataclass(frozen=True)
class Formula:
    """A named scoring function.

    ``bounded`` is True when scores are already in ``[0, 1]``. Unbounded
    formulas are rescaled to ``[0, 1]`` by the ranker.
    """

    name: str
    func: ScoreFunc
    bounded: bool = True
    description: str = ""

    def __call__(self, ef: int, ep: int, nf: int, np: int) -> float:
        return self.func(ef, ep, nf, np)


def ochiai(ef: int, ep: int, nf: int, np: int) -> float:
    """Ochiai: ``ef / sqrt((ef + nf) * (ef + ep))``."""
    denominator = math.sqrt((ef + nf) * (ef + ep))
    if denominator == 0:
        return 0.0
    return ef / denominator


def tarantula(ef: int, ep: int, nf: int, np: int) -> float:
    """Tarantula: ``(ef/F) / (ef/F + ep/P)`` with ``F = ef + nf`` and ``P = ep + np``."""
    total_failed = ef + nf
    total_passed = ep + np
    if ef == 0 or total_failed == 0:
        return 0.0
    fail_ratio = ef / total_failed
    pass_ratio = ep / total_passed if total_passed else 0.0
    return fail_ratio / (fail_ratio + pass_ratio)


def dstar(ef: int, ep: int, nf: int, np: int, star: int = 2) -> float:
    """DStar: ``ef**star / (ep + nf)``.

    Returns ``math.inf`` when the element was run by every failing test and
    by no passing test (``ep + nf == 0``); the ranker maps that to 1.0.
    """
    if ef == 0:
        return 0.0
    denominator = ep + nf
    if denominator == 0:
        return math.inf
    return float(ef**star) / denominator


FORMULAS: dict[str, Formula] = {
    "ochiai": Formula("ochiai", ochiai, True, "ef / sqrt((ef+nf) * (ef+ep))"),
    "tarantula": Formula("tarantula", tarantula, True, "(ef/F) / (ef/F + ep/P)"),
    "dstar": Formula("dstar", dstar, False, "ef^2 / (ep + nf), rescaled to 0-1"),
}

DEFAULT_FORMULA = "ochiai"


def register_formula(
    name: str, func: ScoreFunc, *, bounded: bool = True, description: str = ""
) -> Formula:
    """Register a custom formula so it can be selected with ``--suspect-formula``."""
    key = name.lower()
    formula = Formula(key, func, bounded, description)
    FORMULAS[key] = formula
    return formula


def get_formula(name: str) -> Formula:
    """Look a formula up by (case-insensitive) name."""
    try:
        return FORMULAS[name.lower()]
    except KeyError:
        choices = ", ".join(sorted(FORMULAS))
        raise ValueError(f"unknown formula {name!r}; choose one of: {choices}") from None
