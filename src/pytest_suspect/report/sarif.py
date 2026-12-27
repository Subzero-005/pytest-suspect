"""SARIF 2.1.0 output for GitHub code scanning."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..analysis import Analysis

SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
RULE_ID = "pytest-suspect/likely-fault"
INFO_URI = "https://github.com/Subzero-005/pytest-suspect"


def to_sarif(analysis: Analysis) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for unit in analysis.units[: analysis.settings.top]:
        shown = ", ".join(unit.failing_tests[:3])
        more = len(unit.failing_tests) - 3
        if more > 0:
            shown += f" and {more} more"
        results.append(
            {
                "ruleId": RULE_ID,
                "level": "warning" if unit.rank == 1 else "note",
                "message": {
                    "text": (
                        f"Suspect #{unit.rank} (score {unit.score:.2f}): {unit.name}. "
                        f"Executed by {unit.failing_count} of {unit.total_failed} failing "
                        f"test(s): {shown}."
                    )
                },
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": unit.path, "uriBaseId": "%SRCROOT%"},
                            "region": {"startLine": unit.line},
                        },
                        "logicalLocations": [{"fullyQualifiedName": unit.name}],
                    }
                ],
                "partialFingerprints": {"suspectUnit": f"{unit.name}:{unit.kind}"},
                "properties": {
                    "rank": unit.rank,
                    "score": round(unit.score, 6),
                    "changed": unit.changed,
                },
            }
        )
    return {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "pytest-suspect",
                        "version": analysis.version,
                        "informationUri": INFO_URI,
                        "rules": [
                            {
                                "id": RULE_ID,
                                "name": "LikelyFault",
                                "shortDescription": {"text": "Likely location of a test failure"},
                                "fullDescription": {
                                    "text": (
                                        "Code executed mostly by failing tests and rarely by "
                                        "passing tests (spectrum-based fault localization)."
                                    )
                                },
                                "helpUri": INFO_URI,
                                "defaultConfiguration": {"level": "note"},
                            }
                        ],
                    }
                },
                "results": results,
                "properties": {
                    "formula": analysis.settings.formula,
                    "failed": analysis.total_failed,
                    "passed": analysis.total_passed,
                },
            }
        ],
    }


def write_sarif(analysis: Analysis, path: Path) -> None:
    path.write_text(json.dumps(to_sarif(analysis), indent=2) + "\n", encoding="utf-8")
