"""Terminal table, written through pytest's terminal reporter (or plain stdout)."""

from __future__ import annotations

import io
import shutil
from typing import Any, Optional, Protocol

from ..analysis import Analysis
from ..rank import RankedUnit

TITLE = "pytest-suspect"


class Writer(Protocol):
    def write_sep(self, sep: str, title: Optional[str] = None, **markup: bool) -> None: ...

    def write_line(self, line: str, **markup: bool) -> None: ...


class PrintWriter:
    """Minimal :class:`Writer` for the stand-alone CLI."""

    def __init__(self, width: Optional[int] = None, stream: Any = None) -> None:
        self.width = width or shutil.get_terminal_size((100, 24)).columns
        self.stream = stream

    def write_sep(self, sep: str, title: Optional[str] = None, **markup: bool) -> None:
        if title:
            side = max(3, (self.width - len(title) - 2) // 2)
            line = f"{sep * side} {title} {sep * side}"
        else:
            line = sep * self.width
        print(line[: self.width], file=self.stream)

    def write_line(self, line: str, **markup: bool) -> None:
        print(line, file=self.stream)


def _rich_available() -> bool:
    try:
        import rich  # noqa: F401
    except ImportError:
        return False
    return True


def _rows(units: list[RankedUnit], show_diff: bool) -> list[list[str]]:
    rows = []
    for unit in units:
        row = [
            str(unit.rank),
            f"{unit.score:.3f}",
            unit.name,
            f"{unit.path}:{unit.line}",
            f"{unit.failing_count}/{unit.total_failed}",
        ]
        if show_diff:
            row.append("changed" if unit.changed else "")
        rows.append(row)
    return rows


def _headers(show_diff: bool) -> list[str]:
    headers = ["#", "score", "suspect", "location", "failing"]
    if show_diff:
        headers.append("diff")
    return headers


def _plain_table(writer: Writer, units: list[RankedUnit], show_diff: bool) -> None:
    headers = _headers(show_diff)
    rows = _rows(units, show_diff)
    widths = [max(len(r[i]) for r in [headers, *rows]) for i in range(len(headers))]
    right = {0, 1, 4}

    def fmt(row: list[str]) -> str:
        cells = [
            cell.rjust(widths[i]) if i in right else cell.ljust(widths[i])
            for i, cell in enumerate(row)
        ]
        return "  ".join(cells).rstrip()

    writer.write_line(fmt(headers), bold=True)
    for row in rows:
        writer.write_line(fmt(row))


def _table_width(units: list[RankedUnit], show_diff: bool) -> int:
    """Characters one row of the table needs (columns plus two-space gaps)."""
    headers = _headers(show_diff)
    rows = [headers, *_rows(units, show_diff)]
    widths = [max(len(r[i]) for r in rows) for i in range(len(headers))]
    return sum(widths) + 2 * (len(widths) - 1)


def _stacked(writer: Writer, units: list[RankedUnit], color: bool) -> None:
    """Two lines per suspect, for terminals too narrow for the table."""
    for unit in units:
        details = f"{unit.path}:{unit.line} · {unit.failing_count}/{unit.total_failed} failing"
        if unit.changed:
            details += " · changed"
        writer.write_line(
            f"#{unit.rank}  {unit.score:.3f}  {unit.name}",
            bold=color and unit.rank == 1,
            red=color and unit.score >= 0.8,
        )
        writer.write_line(f"    {details}")


def _rich_table(writer: Writer, units: list[RankedUnit], show_diff: bool, width: int) -> None:
    from rich.console import Console
    from rich.table import Table

    rows = _rows(units, show_diff)
    table = Table(box=None, pad_edge=False, header_style="bold")
    for i, header in enumerate(_headers(show_diff)):
        if header == "location":
            # Never shorten the location: the line number is the most useful part.
            widest = max(len(r[i]) for r in rows) if rows else len(header)
            table.add_column(header, no_wrap=True, min_width=widest)
        elif header == "suspect":
            table.add_column(header, overflow="fold")  # wrap long names, don't cut them
        else:
            table.add_column(header, justify="right" if i in (0, 1, 4) else "left", no_wrap=True)
    for unit, row in zip(units, rows):
        style = "bold red" if unit.score >= 0.8 else "yellow" if unit.score >= 0.5 else "default"
        cells = list(row)
        cells[1] = f"[{style}]{cells[1]}[/]"
        cells[2] = f"[bold]{cells[2]}[/]" if unit.rank == 1 else cells[2]
        if show_diff and unit.changed:
            cells[-1] = "[magenta]changed[/]"
        table.add_row(*cells)
    buffer = io.StringIO()
    Console(file=buffer, force_terminal=True, width=width, highlight=False).print(table)
    for line in buffer.getvalue().rstrip("\n").splitlines():
        writer.write_line(line)


def render_terminal(
    writer: Writer,
    analysis: Analysis,
    *,
    color: bool = False,
    width: int = 100,
    verbose: int = 0,
) -> None:
    """Print the suspects section."""
    settings = analysis.settings
    writer.write_sep("=", f"{TITLE}: likely bug locations ({settings.formula}, {settings.level})")
    for warning in analysis.warnings:
        writer.write_line(f"warning: {warning}", yellow=True)
    if not analysis.ok:
        writer.write_line(analysis.message, green=analysis.status == "no-failures")
        return

    units = analysis.units[: settings.top]
    # Only spend a column on "changed" when at least one shown suspect changed.
    show_diff = analysis.diff_base is not None and any(u.changed for u in units)
    if _table_width(units, show_diff) > width:
        _stacked(writer, units, color)
    elif color and _rich_available():
        _rich_table(writer, units, show_diff, width)
    else:
        _plain_table(writer, units, show_diff)

    if analysis.tied > 1:
        writer.write_line(
            f"Note: the top {analysis.tied} suspects are tied at "
            f"{analysis.units[0].score:.3f}; check all of them.",
            yellow=True,
        )
    if analysis.confidence:
        level = analysis.confidence.level
        writer.write_line(
            f"Confidence: {level} ({analysis.confidence.reason})",
            green=level == "high",
            yellow=level == "medium",
            red=level == "low",
        )
    details = [f"{analysis.total_failed} failing", f"{analysis.total_passed} passing tests"]
    summary = f"Based on {details[0]} and {details[1]}"
    if analysis.flaky:
        summary += f"; ignored {len(analysis.flaky)} flaky test(s)"
    summary += f"; {analysis.uncovered_lines} line(s) no test ran are not ranked."
    writer.write_line(summary)

    if verbose > 0 and units:
        writer.write_line("")
        writer.write_line("Failing tests covering each suspect:")
        for unit in units:
            writer.write_line(f"  #{unit.rank} {unit.name}: {', '.join(unit.failing_tests)}")

    if analysis.per_test:
        writer.write_sep("-", "suspects per failing test")
        for test, test_units in analysis.per_test.items():
            writer.write_line(test, bold=True)
            if not test_units:
                writer.write_line("    (no measured project code ran)")
            for unit in test_units:
                writer.write_line(
                    f"  {unit.rank}. {unit.score:.3f}  {unit.name}  {unit.path}:{unit.line}"
                )
