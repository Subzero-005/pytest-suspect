"""Measure pytest-suspect on a real project by planting one bug at a time.

Usage::

    python scripts/mutate.py PROJECT_DIR --python PROJECT_VENV/bin/python \\
        [--mutants 30] [--seed 1] [--source src] [--pytest-args "--no-cov"] \\
        [--results results.json]

The project needs a working test suite and pytest-suspect installed in the
interpreter given by ``--python``. For each mutant the script:

1. applies one small, realistic change inside a function (``+`` -> ``-``,
   ``<`` -> ``<=``, ``and`` -> ``or``, dropping a ``not``, ``n`` -> ``n + 1``,
   negating an ``if``) by rewriting only that expression on its line
2. runs the test suite with ``--suspect``
3. if at least one test fails (the bug is "detected"), records the rank of the
   mutated function with Ochiai, Tarantula and DStar
4. restores the original file, always, even if interrupted

Mutants no test catches are skipped, since there is nothing to localize. Ranks
use the plugin's own tie-breaking; ``worst`` ranks also count every unit with the
same score as ranked ahead, which is the pessimistic convention used in the
fault-localization literature.
"""

from __future__ import annotations

import argparse
import ast
import json
import random
import shlex
import shutil
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pytest_suspect.collect import detect_sources, is_test_file
from pytest_suspect.mapping import module_name

FORMULAS = ("ochiai", "tarantula", "dstar")
EXCLUDED_PARTS = {"tests", "test", "testing", "docs", "doc", "bench", "benchmarks", "examples"}

_BINOP_SWAP: dict[type, type] = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.FloorDiv,
    ast.FloorDiv: ast.Mult,
    ast.Div: ast.Mult,
    ast.Mod: ast.FloorDiv,
}
_CMP_SWAP: dict[type, type] = {
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
}


@dataclass(frozen=True)
class Mutant:
    file: Path
    line: int
    col: int
    end_col: int
    kind: str
    original: str
    replacement: str
    function: str  # qualified name the plugin should report

    def describe(self) -> str:
        return f"{self.file.name}:{self.line} {self.original!r} -> {self.replacement!r}"


def _mutations(node: ast.AST) -> list[tuple[str, ast.AST]]:
    """Possible single mutations of ``node`` as (kind, mutated copy)."""
    out: list[tuple[str, ast.AST]] = []
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOP_SWAP:
        out.append(("binop", ast.BinOp(node.left, _BINOP_SWAP[type(node.op)](), node.right)))
    elif isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _CMP_SWAP:
        swapped = _CMP_SWAP[type(node.ops[0])]()
        out.append(("compare", ast.Compare(node.left, [swapped], node.comparators)))
    elif isinstance(node, ast.BoolOp) and len(node.values) == 2:
        other = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        out.append(("boolop", ast.BoolOp(other, node.values)))
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        out.append(("drop-not", node.operand))
    elif isinstance(node, ast.Constant) and type(node.value) is int and 0 <= node.value <= 100:
        out.append(("constant", ast.Constant(node.value + 1)))
    return out


def _candidates(file: Path, module: str) -> list[Mutant]:
    source = file.read_text(encoding="utf-8")
    lines = source.splitlines()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    result: list[Mutant] = []

    def visit_stmt(stmt: ast.AST, scope: list[str], in_function: bool) -> None:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            is_function = not isinstance(stmt, ast.ClassDef)
            for sub in stmt.body:
                visit_stmt(sub, [*scope, stmt.name], in_function or is_function)
            return
        if in_function and isinstance(stmt, (ast.If, ast.While)):
            add(stmt.test, "negate-if", ast.UnaryOp(ast.Not(), stmt.test), scope)
        visit_expr(stmt, scope, in_function, False)

    def visit_expr(node: ast.AST, scope: list[str], in_function: bool, in_fstring: bool) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            visit_stmt(node, scope, in_function)
            return
        fstring = in_fstring or isinstance(node, ast.JoinedStr)
        if in_function and not fstring and isinstance(node, ast.expr):
            for kind, mutated in _mutations(node):
                add(node, kind, mutated, scope)
        for child in ast.iter_child_nodes(node):
            visit_expr(child, scope, in_function, fstring)

    def add(node: ast.AST, kind: str, mutated: ast.AST, scope: list[str]) -> None:
        line, end = getattr(node, "lineno", None), getattr(node, "end_lineno", None)
        if line is None or line != end or not scope:
            return
        text = lines[line - 1]
        col, end_col = node.col_offset, node.end_col_offset
        original = text.encode()[col:end_col].decode(errors="replace")
        replacement = ast.unparse(mutated)
        if kind == "negate-if" or isinstance(mutated, (ast.BinOp, ast.BoolOp)):
            replacement = f"({replacement})"
        if replacement.strip("()") == original.strip("()"):
            return
        result.append(
            Mutant(
                file,
                line,
                col,
                end_col or col,
                kind,
                original,
                replacement,
                ".".join([module, *scope]),
            )
        )

    for stmt in tree.body:
        visit_stmt(stmt, [], False)
    return result


def find_mutants(root: Path, explicit_source: list[str]) -> list[Mutant]:
    sources = detect_sources(root, explicit_source)
    roots = [*sources, root.resolve()]
    mutants: list[Mutant] = []
    for source in sources:
        for file in sorted(source.rglob("*.py")):
            relative = file.relative_to(source).parts
            if is_test_file(str(file)) or EXCLUDED_PARTS & set(relative[:-1]):
                continue
            if any(part.startswith(".") for part in relative):
                continue
            mutants.extend(_candidates(file, module_name(file, roots)))
    return mutants


def apply(mutant: Mutant) -> str:
    """Write the mutant; returns the original file text for restoring."""
    original = mutant.file.read_text(encoding="utf-8")
    lines = original.splitlines(keepends=True)
    raw = lines[mutant.line - 1].encode()
    lines[mutant.line - 1] = (
        raw[: mutant.col] + mutant.replacement.encode() + raw[mutant.end_col :]
    ).decode()
    mutant.file.write_text("".join(lines), encoding="utf-8")
    return original


def ranks(report: dict[str, Any], function: str) -> tuple[Optional[int], Optional[int]]:
    suspects = report["suspects"]
    for position, suspect in enumerate(suspects, start=1):
        if suspect["name"] == function:
            worst = sum(1 for s in suspects if s["rank_score"] >= suspect["rank_score"] - 1e-9)
            return position, worst
    return None, None


def evaluate(
    mutant: Mutant, root: Path, python: str, pytest_args: list[str], timeout: int
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "mutant": mutant.describe(),
        "kind": mutant.kind,
        "function": mutant.function,
    }
    report_file = root / ".pytest-suspect" / "mutant.json"
    original = apply(mutant)
    try:
        start = time.perf_counter()
        try:
            subprocess.run(
                [
                    python,
                    "-B",
                    "-m",
                    "pytest",
                    "-q",
                    "-p",
                    "no:cacheprovider",
                    "--suspect",
                    "--suspect-no-diff",
                    "--suspect-json",
                    str(report_file),
                    *pytest_args,
                ],
                cwd=root,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {**record, "status": "timeout"}
        record["seconds"] = round(time.perf_counter() - start, 2)
        if not report_file.exists():
            return {**record, "status": "no-report"}
        data = json.loads(report_file.read_text())
        report_file.unlink()
        record["failed"] = data["counts"]["failed"]
        record["passed"] = data["counts"]["passed"]
        if data["status"] != "ok":
            return {**record, "status": data["status"]}
        for formula in FORMULAS:
            out = root / ".pytest-suspect" / f"mutant-{formula}.json"
            subprocess.run(
                [
                    python,
                    "-m",
                    "pytest_suspect",
                    "report",
                    "--no-diff",
                    "--formula",
                    formula,
                    "--json",
                    str(out),
                    "--rootdir",
                    str(root),
                ],
                cwd=root,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
            best, worst = ranks(json.loads(out.read_text()), mutant.function)
            out.unlink()
            record[formula] = {"rank": best, "worst": worst}
        record["status"] = "ok"
        return record
    finally:
        mutant.file.write_text(original, encoding="utf-8")


def summarize(records: list[dict[str, Any]], project: str) -> str:
    scored = [r for r in records if r.get("status") == "ok"]
    lines = [f"### {project}: {len(scored)} detected mutants", ""]
    if not scored:
        return "\n".join([*lines, "No detected mutants."])
    lines.append("| formula | top-1 | top-3 | top-5 | top-10 | median rank | top-1 (worst) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for formula in FORMULAS:
        found = [r[formula]["rank"] for r in scored]
        worst = [r[formula]["worst"] for r in scored]

        def pct(values: list[Optional[int]], k: int) -> str:
            hits = sum(1 for v in values if v is not None and v <= k)
            return f"{hits / len(values):.0%}"

        median = statistics.median(v if v is not None else 10**6 for v in found)
        lines.append(
            f"| {formula} | {pct(found, 1)} | {pct(found, 3)} | {pct(found, 5)} "
            f"| {pct(found, 10)} | {median:g} | {pct(worst, 1)} |"
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("project", type=Path)
    parser.add_argument("--python", default=sys.executable, help="project interpreter")
    parser.add_argument("--source", action="append", default=[], help="like --suspect-source")
    parser.add_argument("--mutants", type=int, default=30, help="detected mutants to evaluate")
    parser.add_argument("--max-tries", type=int, default=200, help="give up after this many")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--pytest-args", default="", help="extra pytest arguments")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--results", type=Path)
    parser.add_argument("--markdown", type=Path, help="append the summary table to this file")
    args = parser.parse_args()

    root = args.project.resolve()
    # A mutant can keep the file size (e.g. "==" -> "!="); with a stale .pyc from
    # the same second Python would run old code. Never use bytecode caches.
    for cache in root.rglob("__pycache__"):
        if ".venv" not in cache.parts and not any(p.startswith(".venv") for p in cache.parts):
            shutil.rmtree(cache, ignore_errors=True)
    candidates = find_mutants(root, args.source)
    random.Random(args.seed).shuffle(candidates)
    print(f"{len(candidates)} candidate mutants in {root.name}", flush=True)
    records: list[dict[str, Any]] = []
    detected = 0
    for tries, mutant in enumerate(candidates[: args.max_tries], start=1):
        record = evaluate(mutant, root, args.python, shlex.split(args.pytest_args), args.timeout)
        records.append(record)
        if record["status"] == "ok":
            detected += 1
            r = record["ochiai"]
            print(
                f"[{detected}/{args.mutants}] try {tries}: {record['mutant']} "
                f"-> ochiai rank {r['rank']} (worst {r['worst']}), "
                f"{record['failed']} failing",
                flush=True,
            )
        if detected >= args.mutants:
            break
    summary = summarize(records, root.name)
    print("\n" + summary)
    if args.results:
        args.results.write_text(json.dumps(records, indent=2))
    if args.markdown:
        with args.markdown.open("a", encoding="utf-8") as handle:
            handle.write(summary + "\n\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
