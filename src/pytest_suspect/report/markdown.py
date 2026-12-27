"""Short Markdown summary, sized for a pull-request comment."""

from __future__ import annotations

from pathlib import Path

from ..analysis import Analysis

MARKER = "<!-- pytest-suspect -->"


def _code(text: str) -> str:
    return "`" + text.replace("`", "'").replace("|", "\\|") + "`"


def render_markdown(analysis: Analysis, top: int | None = None) -> str:
    limit = top or analysis.settings.top
    lines = [MARKER, "### pytest-suspect: likely bug locations", ""]
    if not analysis.ok:
        lines.append(analysis.message)
        return "\n".join(lines) + "\n"
    confidence = analysis.confidence.level if analysis.confidence else "low"
    lines.append(
        f"**{analysis.total_failed} failing / {analysis.total_passed} passing** tests"
        f" · formula `{analysis.settings.formula}` · level `{analysis.settings.level}`"
        f" · confidence **{confidence}**"
    )
    lines += ["", "| # | Score | Suspect | Location | Failing tests |", "|--:|--:|---|---|--:|"]
    for unit in analysis.units[:limit]:
        name = _code(unit.name) + (" **changed**" if unit.changed else "")
        lines.append(
            f"| {unit.rank} | {unit.score:.2f} | {name} | {_code(f'{unit.path}:{unit.line}')}"
            f" | {unit.failing_count}/{unit.total_failed} |"
        )
    if analysis.tied > 1:
        lines += ["", f"The top {analysis.tied} suspects are tied; check all of them."]
    for warning in analysis.warnings:
        lines += ["", f"> {warning}"]
    if analysis.per_test:
        lines += ["", "<details><summary>Suspects per failing test</summary>", ""]
        for test, units in analysis.per_test.items():
            lines.append(f"- {_code(test)}")
            for unit in units:
                lines.append(
                    f"  {unit.rank}. {_code(unit.name)} {unit.score:.2f}"
                    f" ({_code(f'{unit.path}:{unit.line}')})"
                )
        lines += ["", "</details>"]
    lines += [
        "",
        "<sub>Ranked by spectrum-based fault localization. Suspects are likely locations,"
        " not proof of the bug.</sub>",
    ]
    return "\n".join(lines) + "\n"


def write_markdown(analysis: Analysis, path: Path) -> None:
    path.write_text(render_markdown(analysis), encoding="utf-8")
