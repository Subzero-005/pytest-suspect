"""Command line: ``run`` tests with localization, or re-rank the cached run with ``report``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Optional

from . import __version__
from .analysis import analyze, cache_dir_for, load_run
from .config import AGGREGATES, LEVELS, load_file_config, resolve_settings
from .formulas import FORMULAS
from .report import write_files
from .report.terminal import PrintWriter, render_terminal


def _find_rootdir(start: Path) -> Path:
    """Nearest directory (upwards) holding a cache, pyproject.toml or .git; else ``start``."""
    for candidate in (start, *start.parents):
        if (candidate / ".pytest-suspect" / "last-run.json").is_file():
            return candidate
    for candidate in (start, *start.parents):
        if (candidate / "pyproject.toml").is_file() or (candidate / ".git").exists():
            return candidate
    return start


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pytest-suspect",
        description="Rank the code most likely to contain the bug when your tests fail.",
    )
    parser.add_argument("--version", action="version", version=f"pytest-suspect {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    run = sub.add_parser(
        "run",
        help="run pytest with --suspect (extra arguments go to pytest)",
        description="Run pytest with --suspect. Every argument is passed to pytest.",
        add_help=False,
    )
    run.add_argument("pytest_args", nargs=argparse.REMAINDER)

    report = sub.add_parser(
        "report",
        help="re-rank the last run from .pytest-suspect/ without re-running tests",
    )
    report.add_argument("--rootdir", type=Path, default=None, help="project root (auto-detected)")
    report.add_argument("--formula", choices=sorted(FORMULAS), default=None)
    report.add_argument("--level", choices=LEVELS, default=None)
    report.add_argument("--aggregate", choices=AGGREGATES, default=None)
    report.add_argument("--top", type=int, default=None)
    report.add_argument("--exclude", action="append", default=None, metavar="GLOB")
    report.add_argument("--base", default=None, metavar="REF")
    report.add_argument("--diff-weight", type=float, default=None, metavar="X")
    report.add_argument("--no-diff", dest="diff", action="store_const", const=False, default=None)
    report.add_argument("--per-test", action="store_const", const=True, default=None)
    report.add_argument("--json", default=None, metavar="PATH")
    report.add_argument("--md", default=None, metavar="PATH")
    report.add_argument("--sarif", default=None, metavar="PATH")
    report.add_argument("-v", "--verbose", action="count", default=0)
    return parser


def _run(pytest_args: Sequence[str]) -> int:
    import pytest

    args = list(pytest_args)
    if args and args[0] == "--":
        args = args[1:]
    return int(pytest.main(["--suspect", *args]))


def _exclude_filter(patterns: Sequence[str]) -> Any:
    import fnmatch

    def keep(path: str) -> bool:
        return not any(fnmatch.fnmatch(path, p) for p in patterns)

    return keep


def _report(args: argparse.Namespace) -> int:
    rootdir = (args.rootdir or _find_rootdir(Path.cwd())).resolve()
    cache_dir = cache_dir_for(str(rootdir))
    try:
        run = load_run(cache_dir)
    except FileNotFoundError:
        print(
            f"pytest-suspect: no cached run in {cache_dir}. Run `pytest --suspect` first.",
            file=sys.stderr,
        )
        return 2
    except (ValueError, KeyError) as exc:
        print(f"pytest-suspect: unreadable cache ({exc}). Re-run the tests.", file=sys.stderr)
        return 2

    file_config, warnings = load_file_config(rootdir)
    cli = {
        "formula": args.formula,
        "level": args.level,
        "aggregate": args.aggregate,
        "top": args.top,
        "exclude": args.exclude,
        "base": args.base,
        "diff_weight": args.diff_weight,
        "diff": args.diff,
        "per_test": args.per_test,
        "json": args.json,
        "md": args.md,
        "sarif": args.sarif,
    }
    settings, more = resolve_settings(cli, file_config)
    if settings.exclude:
        from .collect import relative_posix

        keep = _exclude_filter(settings.exclude)
        run.coverage.hits = {
            f: lines
            for f, lines in run.coverage.hits.items()
            if keep(relative_posix(f, run.rootdir))
        }
    analysis = analyze(run, settings)
    analysis.warnings[:0] = warnings + more
    writer = PrintWriter()
    render_terminal(
        writer, analysis, color=sys.stdout.isatty(), width=writer.width, verbose=args.verbose
    )
    for path in write_files(analysis, Path.cwd()):
        print(f"pytest-suspect: wrote {path}")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["run"] and arguments[1:2] not in (["-h"], ["--help"]):
        # Everything after ``run`` belongs to pytest, options included.
        return _run(arguments[1:])
    parser = _build_parser()
    args = parser.parse_args(arguments)
    if args.command == "run":
        return _run(args.pytest_args)
    if args.command == "report":
        return _report(args)
    parser.print_help()
    return 0
