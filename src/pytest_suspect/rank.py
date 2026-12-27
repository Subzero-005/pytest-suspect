"""Score lines, aggregate them into code units and rank the units."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .collect import relative_posix
from .formulas import Formula
from .gitdiff import DiffInfo
from .mapping import FileMap
from .spectrum import Spectrum, popcount

_EPSILON = 1e-9


@dataclass(frozen=True)
class LineScore:
    file: str
    line: int
    score: float
    rank_score: float
    mask: int
    changed: bool
    ef: int
    ep: int


@dataclass
class RankedUnit:
    """One ranked suspect.

    ``score`` is the formula score in ``[0, 1]``; ``rank_score`` additionally
    includes the git-diff boost and is what the ranking is sorted by.
    """

    rank: int
    name: str
    kind: str
    file: str
    path: str
    line: int
    score: float
    rank_score: float
    failing_tests: list[str] = field(default_factory=list)
    passing_count: int = 0
    total_failed: int = 0
    changed: bool = False

    @property
    def failing_count(self) -> int:
        return len(self.failing_tests)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank": self.rank,
            "name": self.name,
            "kind": self.kind,
            "path": self.path,
            "line": self.line,
            "score": round(self.score, 6),
            "rank_score": round(self.rank_score, 6),
            "changed": self.changed,
            "failing_count": self.failing_count,
            "total_failed": self.total_failed,
            "passing_count": self.passing_count,
            "failing_tests": list(self.failing_tests),
        }


def score_lines(
    spectrum: Spectrum,
    formula: Formula,
    diff: Optional[DiffInfo] = None,
    diff_weight: float = 1.0,
) -> list[LineScore]:
    """Score every covered line. Unbounded formulas are rescaled to ``[0, 1]``."""
    raw: list[tuple[str, int, int, float, int, int]] = []
    for file, line, mask in spectrum.lines():
        counts = spectrum.counts(mask)
        value = formula(counts.ef, counts.ep, counts.nf, counts.np)
        if math.isnan(value) or value < 0:
            value = 0.0
        raw.append((file, line, mask, value, counts.ef, counts.ep))
    if not formula.bounded:
        raw = _rescale(raw)
    result = []
    for file, line, mask, value, ef, ep in raw:
        changed = diff is not None and diff.is_changed(file, line)
        boosted = value * diff_weight if changed else value
        result.append(LineScore(file, line, value, boosted, mask, changed, ef, ep))
    return result


def _rescale(
    raw: list[tuple[str, int, int, float, int, int]],
) -> list[tuple[str, int, int, float, int, int]]:
    finite = [r[3] for r in raw if math.isfinite(r[3])]
    has_inf = any(math.isinf(r[3]) for r in raw)
    top = max(finite, default=0.0)
    ceiling = 0.99 if has_inf else 1.0
    out = []
    for file, line, mask, value, ef, ep in raw:
        if math.isinf(value):
            scaled = 1.0
        elif top > 0:
            scaled = value / top * ceiling
        else:
            scaled = 0.0
        out.append((file, line, mask, scaled, ef, ep))
    return out


@dataclass
class _Group:
    name: str
    kind: str
    lines: list[LineScore] = field(default_factory=list)


def _group_key(
    level: str, line: LineScore, file_map: FileMap, rootdir: str
) -> tuple[tuple[str, ...], str, str]:
    unit = file_map.unit_for_line(line.line)
    if level == "line":
        return (line.file, str(line.line)), unit.name, "line"
    if level == "file":
        path = relative_posix(line.file, rootdir)
        return (line.file,), path, "file"
    if level == "class":
        if unit.class_name:
            return ("class", unit.class_name), unit.class_name, "class"
        return ("module", unit.module), f"module:{unit.module}", "module"
    return ("unit", unit.name), unit.name, unit.kind


def rank_units(
    spectrum: Spectrum,
    formula: Formula,
    file_map: Callable[[str], FileMap],
    *,
    rootdir: str,
    level: str = "function",
    aggregate: str = "max",
    diff: Optional[DiffInfo] = None,
    diff_weight: float = 1.5,
) -> list[RankedUnit]:
    """Rank code units by suspiciousness.

    Ties are broken by: changed in the diff, then fewer passing tests covering
    the unit, then file and line order. Units with a zero score are dropped.
    """
    lines = score_lines(spectrum, formula, diff, diff_weight)
    groups: dict[tuple[str, ...], _Group] = {}
    for line_score in lines:
        key, name, kind = _group_key(level, line_score, file_map(line_score.file), rootdir)
        group = groups.get(key)
        if group is None:
            group = groups[key] = _Group(name, kind)
        group.lines.append(line_score)

    units: list[RankedUnit] = []
    for group in groups.values():
        if aggregate == "mean":
            score = sum(ls.score for ls in group.lines) / len(group.lines)
            rank_score = sum(ls.rank_score for ls in group.lines) / len(group.lines)
        else:
            score = max(ls.score for ls in group.lines)
            rank_score = max(ls.rank_score for ls in group.lines)
        if score <= _EPSILON:
            continue
        hot = min(group.lines, key=lambda ls: (-ls.rank_score, ls.ep, ls.file, ls.line))
        mask = 0
        for ls in group.lines:
            mask |= ls.mask
        units.append(
            RankedUnit(
                rank=0,
                name=group.name,
                kind=group.kind,
                file=hot.file,
                path=relative_posix(hot.file, rootdir),
                line=hot.line,
                score=score,
                rank_score=rank_score,
                failing_tests=spectrum.tests_in(mask & spectrum.failed_mask),
                passing_count=popcount(mask & spectrum.passed_mask),
                total_failed=spectrum.total_failed,
                changed=any(ls.changed for ls in group.lines),
            )
        )
    units.sort(
        key=lambda u: (-round(u.rank_score, 9), not u.changed, u.passing_count, u.path, u.line)
    )
    for position, unit in enumerate(units, start=1):
        unit.rank = position
    return units


def tied_at_top(units: list[RankedUnit]) -> int:
    """How many leading units share the top score (1 means no tie)."""
    if not units:
        return 0
    top = units[0].rank_score
    count = 0
    for unit in units:
        if abs(unit.rank_score - top) <= _EPSILON:
            count += 1
        else:
            break
    return count


def file_map_cache(module_for: Callable[[str], str]) -> Callable[[str], FileMap]:
    """Memoized ``path -> FileMap`` factory."""
    cache: dict[str, FileMap] = {}

    def get(path: str) -> FileMap:
        file_map = cache.get(path)
        if file_map is None:
            file_map = cache[path] = FileMap(path, module_for(path))
        return file_map

    return get


__all__ = [
    "LineScore",
    "RankedUnit",
    "file_map_cache",
    "rank_units",
    "score_lines",
    "tied_at_top",
]
