# Python API

These names are the stable public API from 1.0. They follow semantic versioning:

```python
from pytest_suspect import (
    analyze,
    load_run,
    save_run,  # pipeline
    Settings,
    RunData,
    Analysis,
    Confidence,
    RankedUnit,
    FORMULAS,
    Formula,
    register_formula,  # formulas
    __version__,
)
```

Everything else (modules such as `pytest_suspect.rank` or `pytest_suspect.collect`) is internal
and may change in minor releases.

## Re-ranking a cached run

```python
from pathlib import Path
from pytest_suspect import Settings, analyze, load_run

run = load_run(Path(".pytest-suspect"))
result = analyze(run, Settings(formula="ochiai", level="function", top=10), use_git=False)

if result.ok:
    print(result.confidence.level, result.confidence.reason)
    for unit in result.units[:10]:
        print(unit.rank, round(unit.score, 3), unit.name, unit.path, unit.line, unit.changed)
else:
    print(result.status, result.message)
```

`Analysis.status` is one of `ok`, `no-failures`, `no-tests`, `collection-error`, `no-coverage`.

`RankedUnit` fields: `rank`, `name`, `kind` (`function`, `class`, `module`, `line`, `file`),
`file` (absolute), `path` (relative to the rootdir), `line` (hot line), `score` (0-1),
`rank_score` (with the diff boost), `failing_tests`, `passing_count`, `total_failed`, `changed`.

## Custom formulas

```python
from pytest_suspect import register_formula


def op2(ef: int, ep: int, nf: int, np: int) -> float:
    return ef - ep / (ep + np + 1)


register_formula("op2", op2, bounded=False)  # unbounded scores are rescaled to 0-1
```

Register it in a `conftest.py` or plugin, then select it with `formula = "op2"` in
`pyproject.toml`. The `--suspect-formula` flag only offers the built-in names.

## JSON report schema (version 1)

```json
{
  "tool": "pytest-suspect", "version": "1.0.0", "schema": 1,
  "status": "ok", "message": "",
  "formula": "ochiai", "level": "function", "aggregate": "max",
  "counts": {"failed": 3, "passed": 8, "flaky": 0, "suspects": 4, "uncovered_lines": 0},
  "confidence": {"level": "medium", "reason": "#1 leads #2 by 6%, 3 failing tests"},
  "tied_at_top": 1,
  "diff": {"enabled": true, "base": "<sha>", "weight": 1.5},
  "flaky_tests": [], "warnings": [],
  "suspects": [
    {"rank": 1, "name": "shop.pricing.apply_discount", "kind": "function",
     "path": "src/shop/pricing.py", "line": 8, "score": 0.866025, "rank_score": 0.866025,
     "changed": false, "failing_count": 3, "total_failed": 3, "passing_count": 2,
     "failing_tests": ["tests/test_pricing.py::test_discount_ten_percent", "..."]}
  ],
  "per_test": {"tests/test_pricing.py::test_total_with_discount": [{"rank": 1, "...": "..."}]}
}
```

New keys may be added in minor releases; existing keys keep their meaning while `schema` is 1.
