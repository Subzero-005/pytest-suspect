"""Top-1 / top-3 / top-5 accuracy of every formula on the bundled sample projects.

Usage: python scripts/accuracy.py [--markdown PATH]

Each project in tests/fixtures/projects has one planted bug whose qualified
function name is stored in EXPECTED. The script runs the project's tests once
with --suspect, then re-ranks the cached data with every formula.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECTS = ROOT / "tests" / "fixtures" / "projects"
FORMULAS = ("ochiai", "tarantula", "dstar")


def rank_of(names: list[str], expected: str) -> int | None:
    return names.index(expected) + 1 if expected in names else None


def evaluate(project: Path, workdir: Path) -> dict[str, int | None]:
    target = workdir / project.name
    shutil.copytree(project, target)
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--suspect"],
        cwd=target,
        capture_output=True,
        check=False,
    )
    expected = (project / "EXPECTED").read_text().strip()
    ranks: dict[str, int | None] = {}
    for formula in FORMULAS:
        out = target / f"{formula}.json"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest_suspect",
                "report",
                "--no-diff",
                "--formula",
                formula,
                "--json",
                str(out),
            ],
            cwd=target,
            capture_output=True,
            check=True,
        )
        names = [s["name"] for s in json.loads(out.read_text())["suspects"]]
        ranks[formula] = rank_of(names, expected)
    return ranks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--markdown", type=Path, help="append a Markdown table to this file")
    args = parser.parse_args()
    projects = sorted(p for p in PROJECTS.iterdir() if (p / "EXPECTED").is_file())
    results: dict[str, dict[str, int | None]] = {}
    with tempfile.TemporaryDirectory() as tmp:
        for project in projects:
            results[project.name] = evaluate(project, Path(tmp))

    lines = ["| project | " + " | ".join(FORMULAS) + " |", "|---|" + "---:|" * len(FORMULAS)]
    for name, ranks in results.items():
        cells = [str(ranks[f]) if ranks[f] else "-" for f in FORMULAS]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    total = len(results)
    for k in (1, 3, 5):
        cells = []
        for formula in FORMULAS:
            hits = sum(1 for r in results.values() if r[formula] and r[formula] <= k)
            cells.append(f"{hits}/{total} ({hits / total:.0%})")
        lines.append(f"| **top-{k}** | " + " | ".join(cells) + " |")
    table = "\n".join(lines)
    print("Rank of the planted bug (function level):\n")
    print(table)
    if args.markdown:
        with args.markdown.open("a", encoding="utf-8") as handle:
            handle.write("### pytest-suspect accuracy on sample projects\n\n" + table + "\n")
    top5 = sum(1 for r in results.values() if r["ochiai"] and r["ochiai"] <= 5)
    return 0 if top5 == total else 1


if __name__ == "__main__":
    sys.exit(main())
