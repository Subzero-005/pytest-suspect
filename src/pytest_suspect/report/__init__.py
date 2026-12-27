"""Output formats for an :class:`~pytest_suspect.analysis.Analysis`."""

from __future__ import annotations

from pathlib import Path

from ..analysis import Analysis
from .json import write_json
from .markdown import write_markdown
from .sarif import write_sarif


def write_files(analysis: Analysis, base_dir: Path) -> list[Path]:
    """Write every file report requested in the settings; returns the paths written."""
    written = []
    settings = analysis.settings
    for target, writer in (
        (settings.json, write_json),
        (settings.md, write_markdown),
        (settings.sarif, write_sarif),
    ):
        if target:
            path = Path(target)
            if not path.is_absolute():
                path = base_dir / path
            path.parent.mkdir(parents=True, exist_ok=True)
            writer(analysis, path)
            written.append(path)
    return written


__all__ = ["write_files", "write_json", "write_markdown", "write_sarif"]
