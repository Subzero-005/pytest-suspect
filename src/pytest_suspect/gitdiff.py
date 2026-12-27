"""Find lines changed relative to a git base, to boost recently changed code."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from typing import Optional

from .collect import normalize_path

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_DEFAULT_BRANCHES = ("main", "master", "origin/main", "origin/master")


@dataclass
class DiffInfo:
    """Changed lines per normalized file path; ``whole_files`` are new/untracked files."""

    base: str
    lines: dict[str, set[int]] = field(default_factory=dict)
    whole_files: set[str] = field(default_factory=set)

    def is_changed(self, file: str, line: int) -> bool:
        key = normalize_path(file)
        return key in self.whole_files or line in self.lines.get(key, ())

    @property
    def empty(self) -> bool:
        return not self.lines and not self.whole_files


def _git(args: list[str], cwd: str) -> Optional[str]:
    try:
        completed = subprocess.run(
            ["git", "-c", "core.quotePath=false", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout


def resolve_base(cwd: str, base: Optional[str] = None) -> Optional[str]:
    """Commit to diff against: ``base`` if given, else the merge-base with main/master."""
    if base:
        out = _git(["rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"], cwd)
        return out.strip() if out else None
    for branch in _DEFAULT_BRANCHES:
        out = _git(["merge-base", "HEAD", branch], cwd)
        if out and out.strip():
            return out.strip()
    out = _git(["rev-parse", "--verify", "--quiet", "HEAD"], cwd)
    return out.strip() if out else None


def parse_diff(diff: str, toplevel: str) -> dict[str, set[int]]:
    """Parse ``git diff --unified=0`` output into ``{normalized path: changed new-side lines}``."""
    changed: dict[str, set[int]] = {}
    current: Optional[set[int]] = None
    for raw_line in diff.splitlines():
        if raw_line.startswith("+++ "):
            target = raw_line[4:].strip()
            if target.startswith('"') and target.endswith('"'):
                target = target[1:-1]
            if target == "/dev/null":
                current = None
                continue
            if target.startswith("b/"):
                target = target[2:]
            current = changed.setdefault(normalize_path(os.path.join(toplevel, target)), set())
        elif raw_line.startswith("@@") and current is not None:
            match = _HUNK.match(raw_line)
            if not match:
                continue
            start = int(match.group(1))
            count = int(match.group(2)) if match.group(2) is not None else 1
            if count == 0:
                # Pure deletion after line ``start``: flag the lines around the gap.
                current.update(n for n in (start, start + 1) if n > 0)
            else:
                current.update(range(start, start + count))
    return {path: lines for path, lines in changed.items() if lines}


def changed_lines(cwd: str, base: Optional[str] = None) -> Optional[DiffInfo]:
    """Lines changed vs ``base`` (committed and uncommitted), or None without git."""
    toplevel_out = _git(["rev-parse", "--show-toplevel"], cwd)
    if not toplevel_out:
        return None
    toplevel = toplevel_out.strip()
    base_sha = resolve_base(cwd, base)
    if base_sha is None:
        return None
    diff = _git(
        [
            "diff",
            "--unified=0",
            "--no-color",
            "--no-ext-diff",
            "--src-prefix=a/",
            "--dst-prefix=b/",
            base_sha,
            "--",
        ],
        toplevel,
    )
    if diff is None:
        return None
    info = DiffInfo(base=base_sha, lines=parse_diff(diff, toplevel))
    untracked = _git(["ls-files", "--others", "--exclude-standard", "-z"], toplevel)
    if untracked:
        for name in untracked.split("\0"):
            if name:
                info.whole_files.add(normalize_path(os.path.join(toplevel, name)))
    return info
