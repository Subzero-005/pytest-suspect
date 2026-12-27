# Contributing to pytest-suspect

Thanks for helping! Bug reports, sample projects, formulas and docs fixes are all welcome.

## Setup

```bash
git clone https://github.com/Subzero-005/pytest-suspect && cd pytest-suspect
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Checks (CI runs all of these)

```bash
pytest                       # ~150 tests, about 10 seconds
ruff check . && ruff format --check .
mypy                         # strict
python scripts/accuracy.py   # planted-bug ranks per formula
python scripts/overhead.py   # runtime overhead
python scripts/mutate.py PROJECT --python PROJECT/.venv/bin/python   # real-project accuracy
```

## Layout

```
src/pytest_suspect/
  plugin.py      pytest hooks, xdist roles, reruns, cache writing
  collect.py     coverage.py collector, outcome tracking, file filtering
  spectrum.py    sparse bitset spectra
  formulas.py    Ochiai, Tarantula, DStar, formula registry
  mapping.py     ast line -> function/class mapping
  rank.py        scoring, aggregation, tie-breaking
  gitdiff.py     changed lines from git
  analysis.py    the pipeline, confidence, cache I/O
  config.py      pyproject + CLI settings
  report/        terminal, json, markdown, sarif
  cli.py         pytest-suspect run / report
tests/
  unit/                  fast tests per module
  test_plugin.py         real pytest sessions via pytester
  test_end_to_end.py     planted bug must rank in the top 3
  fixtures/projects/     sample projects
```

## Adding a sample project

1. Create `tests/fixtures/projects/<name>/` with `pytest.ini` (`pythonpath = src`),
   `src/<package>/...` containing exactly one planted bug (mark it with a comment), and
   `tests/test_*.py` with a realistic mix of passing and failing tests.
2. Put the qualified name of the buggy function in `EXPECTED`, e.g. `shop.pricing.apply_discount`.
3. Run `pytest tests/test_end_to_end.py` and `python scripts/accuracy.py`.

## Ground rules

- The plugin must never change test outcomes or the exit code, and must never crash a run.
  Wrap new hook code accordingly and add a test.
- Keep the core free of network calls and AI services.
- Add a CHANGELOG entry under "Unreleased" for user-visible changes.

## Releasing (maintainers)

1. Bump `__version__` in `src/pytest_suspect/__init__.py` and date the CHANGELOG section.
2. Tag `vX.Y.Z` and push the tag. The release workflow builds the package, publishes it to
   TestPyPI and then PyPI through trusted publishing (no API tokens), and creates a GitHub
   release. The `testpypi` and `pypi` environments must be set up as trusted publishers on each
   index first.
