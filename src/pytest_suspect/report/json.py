"""Full machine-readable report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..analysis import Analysis


def to_dict(analysis: Analysis) -> dict[str, Any]:
    settings = analysis.settings
    return {
        "tool": "pytest-suspect",
        "version": analysis.version,
        "schema": 1,
        "status": analysis.status,
        "message": analysis.message,
        "formula": settings.formula,
        "level": settings.level,
        "aggregate": settings.aggregate,
        "counts": {
            "failed": analysis.total_failed,
            "passed": analysis.total_passed,
            "flaky": len(analysis.flaky),
            "suspects": len(analysis.units),
            "uncovered_lines": analysis.uncovered_lines,
        },
        "confidence": (
            {"level": analysis.confidence.level, "reason": analysis.confidence.reason}
            if analysis.confidence
            else None
        ),
        "tied_at_top": analysis.tied,
        "diff": {
            "enabled": analysis.diff_base is not None,
            "base": analysis.diff_base,
            "weight": settings.diff_weight,
        },
        "flaky_tests": list(analysis.flaky),
        "warnings": list(analysis.warnings),
        "suspects": [unit.to_dict() for unit in analysis.units],
        "per_test": {
            test: [unit.to_dict() for unit in units] for test, units in analysis.per_test.items()
        },
    }


def write_json(analysis: Analysis, path: Path) -> None:
    path.write_text(json.dumps(to_dict(analysis), indent=2) + "\n", encoding="utf-8")
