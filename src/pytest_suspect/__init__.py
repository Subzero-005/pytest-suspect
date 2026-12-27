"""pytest-suspect: rank the code most likely to contain the bug when tests fail.

Stable public API (semantic versioning applies to these names)::

    from pytest_suspect import analyze, load_run, Settings, register_formula

    run = load_run(Path(".pytest-suspect"))
    result = analyze(run, Settings(formula="dstar", level="class"))
    for unit in result.units[:5]:
        print(unit.rank, unit.score, unit.name, unit.path, unit.line)
"""

from __future__ import annotations

__version__ = "1.0.1"

from .analysis import Analysis, Confidence, RunData, analyze, load_run, save_run
from .config import Settings
from .formulas import FORMULAS, Formula, register_formula
from .rank import RankedUnit

__all__ = [
    "FORMULAS",
    "Analysis",
    "Confidence",
    "Formula",
    "RankedUnit",
    "RunData",
    "Settings",
    "__version__",
    "analyze",
    "load_run",
    "register_formula",
    "save_run",
]
