from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

from pytest_suspect.analysis import Analysis, Confidence
from pytest_suspect.config import Settings
from pytest_suspect.rank import RankedUnit
from pytest_suspect.report import write_files
from pytest_suspect.report.json import to_dict
from pytest_suspect.report.markdown import MARKER, render_markdown
from pytest_suspect.report.sarif import to_sarif
from pytest_suspect.report.terminal import PrintWriter, render_terminal


def make(**kw: Any) -> Analysis:
    units = [
        RankedUnit(
            1,
            "pkg.mod.bad",
            "function",
            "/r/src/pkg/mod.py",
            "src/pkg/mod.py",
            7,
            0.91,
            1.365,
            ["t::a", "t::b"],
            1,
            2,
            True,
        ),
        RankedUnit(
            2,
            "pkg.mod.ok",
            "function",
            "/r/src/pkg/mod.py",
            "src/pkg/mod.py",
            2,
            0.5,
            0.5,
            ["t::a"],
            4,
            2,
            False,
        ),
    ]
    defaults: dict[str, Any] = {
        "status": "ok",
        "message": "",
        "settings": Settings(),
        "units": units,
        "total_failed": 2,
        "total_passed": 9,
        "uncovered_lines": 12,
        "confidence": Confidence("high", "#1 leads #2 by 45%, 2 failing tests"),
        "tied": 1,
        "diff_base": "abc123",
        "per_test": {"t::a": units[:1]},
    }
    defaults.update(kw)
    return Analysis(**defaults)


class Lines:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def write_sep(self, sep: str, title: str | None = None, **markup: bool) -> None:
        self.lines.append(f"{sep * 3} {title}")

    def write_line(self, line: str, **markup: bool) -> None:
        self.lines.append(line)


def test_terminal_plain() -> None:
    out = Lines()
    render_terminal(out, make(), verbose=1)
    text = "\n".join(out.lines)
    assert "pytest-suspect: likely bug locations (ochiai, function)" in text
    assert "pkg.mod.bad" in text
    assert "src/pkg/mod.py:7" in text
    assert "changed" in text
    assert "Confidence: high" in text
    assert "12 line(s) no test ran are not ranked" in text
    assert "t::a, t::b" in text  # verbose: failing tests per suspect
    assert "suspects per failing test" in text


def test_terminal_tie_and_status() -> None:
    out = Lines()
    render_terminal(out, make(tied=2))
    assert any("top 2 suspects are tied" in line for line in out.lines)
    out = Lines()
    render_terminal(
        out, make(status="no-failures", message="All tests passed, nothing to localize.")
    )
    assert out.lines[-1] == "All tests passed, nothing to localize."


def test_terminal_rich() -> None:
    out = Lines()
    render_terminal(out, make(), color=True, width=120)
    text = "\n".join(out.lines)
    assert "pkg.mod.bad" in text
    assert "\x1b[" in text


def test_rich_table_never_cuts_the_location() -> None:
    import re

    for width, color in [(w, c) for w in (40, 50, 60, 80, 120) for c in (True, False)]:
        out = Lines()
        render_terminal(out, make(), color=color, width=width)
        text = re.sub(r"\x1b\[[0-9;]*m", "", "\n".join(out.lines))
        assert "src/pkg/mod.py:7" in text, text
        assert "src/pkg/mod.py:2" in text, text
        assert "…" not in text, text


def test_narrow_terminal_uses_two_lines_per_suspect() -> None:
    out = Lines()
    render_terminal(out, make(), width=40)
    assert out.lines[1].startswith("#1  0.910  pkg.mod.bad")
    assert out.lines[2] == "    src/pkg/mod.py:7 · 2/2 failing · changed"


def test_diff_column_only_when_something_changed() -> None:
    analysis = make()
    for unit in analysis.units:
        unit.changed = False
    out = Lines()
    render_terminal(out, analysis)
    assert "diff" not in out.lines[1]


def test_print_writer() -> None:
    stream = io.StringIO()
    writer = PrintWriter(width=40, stream=stream)
    writer.write_sep("=", "hi")
    writer.write_line("x")
    assert stream.getvalue().splitlines()[1] == "x"
    assert " hi " in stream.getvalue()


def test_json() -> None:
    data = to_dict(make())
    assert data["tool"] == "pytest-suspect"
    assert data["formula"] == "ochiai"
    assert data["counts"]["failed"] == 2
    assert data["suspects"][0]["name"] == "pkg.mod.bad"
    assert data["suspects"][0]["failing_tests"] == ["t::a", "t::b"]
    assert data["diff"]["enabled"] is True
    assert data["confidence"]["level"] == "high"
    json.dumps(data)


def test_markdown() -> None:
    text = render_markdown(make())
    assert text.startswith(MARKER)
    assert "| 1 | 0.91 | `pkg.mod.bad` **changed** | `src/pkg/mod.py:7` | 2/2 |" in text
    assert "confidence **high**" in text
    assert "<details>" in text
    assert "proof" in text


def test_markdown_not_ok() -> None:
    text = render_markdown(make(status="no-failures", message="All tests passed."))
    assert "All tests passed." in text
    assert "|" not in text


def test_sarif() -> None:
    sarif = to_sarif(make())
    assert sarif["version"] == "2.1.0"
    run = sarif["runs"][0]
    assert run["tool"]["driver"]["name"] == "pytest-suspect"
    results = run["results"]
    assert results[0]["level"] == "warning"
    assert results[1]["level"] == "note"
    location = results[0]["locations"][0]["physicalLocation"]
    assert location["artifactLocation"]["uri"] == "src/pkg/mod.py"
    assert location["region"]["startLine"] == 7
    assert results[0]["ruleId"] == run["tool"]["driver"]["rules"][0]["id"]


def test_write_files(tmp_path: Path) -> None:
    settings = Settings(json="out/s.json", md="s.md", sarif=str(tmp_path / "s.sarif"))
    written = write_files(make(settings=settings), tmp_path)
    assert sorted(p.name for p in written) == ["s.json", "s.md", "s.sarif"]
    assert (tmp_path / "out" / "s.json").is_file()
