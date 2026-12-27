"""Run every sample project (one planted bug each) and require the bug in the top 3."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

PROJECTS = Path(__file__).parent / "fixtures" / "projects"
NAMES = sorted(p.name for p in PROJECTS.iterdir() if (p / "EXPECTED").is_file())


@pytest.mark.parametrize("name", NAMES)
def test_planted_bug_in_top_3(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    # pytester decodes the child's output as UTF-8; on Windows the child would
    # otherwise write pytest.approx's "±" in the ANSI code page.
    monkeypatch.setenv("PYTHONUTF8", "1")
    source = PROJECTS / name
    shutil.copytree(source, pytester.path, dirs_exist_ok=True)
    expected = (source / "EXPECTED").read_text().strip()
    result = pytester.runpytest_subprocess(
        "--suspect", "--suspect-json", "suspect.json", "-p", "no:cacheprovider"
    )
    assert result.ret == 1, result.stdout.str()
    data = json.loads((pytester.path / "suspect.json").read_text())
    names = [s["name"] for s in data["suspects"]]
    assert expected in names[:3], f"{expected} not in top 3: {names[:5]}"


def test_there_are_at_least_five_projects() -> None:
    assert len(NAMES) >= 5
