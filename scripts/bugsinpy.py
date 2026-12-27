"""Benchmark pytest-suspect on real bugs from BugsInPy.

BugsInPy (https://github.com/soarsmu/BugsInPy) catalogues real bugs from
popular Python projects, each with a buggy commit, a fix patch and the tests
that expose it. For every requested bug this script:

1. checks out the buggy version with ``bugsinpy-checkout``
2. installs the project's dependencies with ``bugsinpy-compile``
3. installs pytest-suspect into that environment and runs the test files the
   bug's test command touches, with ``--suspect --suspect-json``
4. takes the functions edited by the fix patch (``bug_patch.txt``) as ground
   truth and records the best rank any of them reached

Usage::

    git clone https://github.com/soarsmu/BugsInPy ~/BugsInPy
    export PATH=$PATH:~/BugsInPy/framework/bin
    python scripts/bugsinpy.py --bugsinpy ~/BugsInPy --work /tmp/bip \\
        black:1 black:2 httpie:1 --results results.json

Bugs whose environment cannot be built are reported as "setup-failed" rather
than counted as misses. Setting up projects takes minutes per bug.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pytest_suspect.mapping import FileMap, module_name

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@")


def patched_functions(patch: str, checkout: Path) -> set[str]:
    """Qualified names of functions whose buggy-side lines the fix patch touches."""
    names: set[str] = set()
    current: Path | None = None
    line_no = 0
    for raw in patch.splitlines():
        if raw.startswith("--- "):
            target = raw[4:].split("\t")[0].strip()
            current = checkout / target[2:] if target.startswith("a/") else None
            if current is not None and (current.suffix != ".py" or "test" in current.parts):
                current = None
        elif raw.startswith("@@"):
            match = HUNK.match(raw)
            line_no = int(match.group(1)) if match else 0
        elif current is not None and raw.startswith("-") and not raw.startswith("---"):
            names.add(_unit(current, line_no, checkout))
            line_no += 1
        elif current is not None and raw.startswith("+") and not raw.startswith("+++"):
            names.add(_unit(current, max(line_no - 1, 1), checkout))
        elif current is not None and raw.startswith(" "):
            line_no += 1
    return {n for n in names if n}


def _unit(path: Path, line: int, checkout: Path) -> str:
    roots = [checkout / "src", checkout] if (checkout / "src").is_dir() else [checkout]
    return FileMap(str(path), module_name(path, roots)).unit_for_line(line).name


def run(cmd: str, cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd, cwd=cwd, shell=True, capture_output=True, text=True, env=env, check=False
    )


def test_targets(bug_dir: Path) -> list[str]:
    """Test files named in the bug's run_test.sh (whole files, so passing tests run too)."""
    script = (bug_dir / "run_test.sh").read_text()
    files: list[str] = []
    for token in shlex.split(script.replace("\n", " ")):
        path = token.split("::")[0]
        if path.endswith(".py") and path not in files:
            files.append(path)
    return files


def evaluate(project: str, bug: str, bip: Path, work: Path) -> dict[str, Any]:
    bug_dir = bip / "projects" / project / "bugs" / bug
    checkout = work / f"{project}-{bug}"
    record: dict[str, Any] = {"bug": f"{project}:{bug}"}
    if not checkout.exists():
        out = run(f"bugsinpy-checkout -p {project} -v 0 -i {bug} -w {work}", work)
        produced = work / project
        if out.returncode != 0 or not produced.exists():
            return {**record, "status": "setup-failed", "detail": out.stderr[-500:]}
        produced.rename(checkout)
    compiled = run("bugsinpy-compile", checkout)
    if compiled.returncode != 0:
        return {**record, "status": "setup-failed", "detail": compiled.stderr[-500:]}
    python = checkout / "env" / "bin" / "python"
    python_cmd = str(python) if python.exists() else sys.executable
    run(
        f"{python_cmd} -m pip install -q {shlex.quote(str(Path(__file__).parent.parent))}", checkout
    )
    targets = test_targets(bug_dir)
    report = checkout / "suspect.json"
    run(
        f"{python_cmd} -m pytest -q -p no:cacheprovider --suspect --suspect-no-diff "
        f"--suspect-top 10 --suspect-json {report} " + " ".join(map(shlex.quote, targets)),
        checkout,
    )
    if not report.exists():
        return {**record, "status": "no-report"}
    data = json.loads(report.read_text())
    truth = patched_functions((bug_dir / "bug_patch.txt").read_text(), checkout)
    names = [s["name"] for s in data["suspects"]]
    ranks = [names.index(t) + 1 for t in truth if t in names]
    return {
        **record,
        "status": data["status"],
        "truth": sorted(truth),
        "rank": min(ranks) if ranks else None,
        "failed": data["counts"]["failed"],
        "passed": data["counts"]["passed"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("bugs", nargs="+", help="project:bug_id, e.g. black:1")
    parser.add_argument("--bugsinpy", type=Path, required=True, help="BugsInPy checkout")
    parser.add_argument("--work", type=Path, required=True, help="scratch directory")
    parser.add_argument("--results", type=Path, help="write all records as JSON")
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    os.environ["PATH"] += os.pathsep + str(args.bugsinpy / "framework" / "bin")
    records = []
    for spec in args.bugs:
        project, bug = spec.split(":")
        record = evaluate(project, bug, args.bugsinpy, args.work)
        records.append(record)
        print(json.dumps(record))
    scored = [r for r in records if r.get("status") == "ok"]
    if scored:
        for k in (1, 3, 5, 10):
            hits = sum(1 for r in scored if r["rank"] and r["rank"] <= k)
            print(f"top-{k}: {hits}/{len(scored)} ({hits / len(scored):.0%})")
    if args.results:
        args.results.write_text(json.dumps(records, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
