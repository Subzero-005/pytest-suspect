# pytest-suspect

**When your tests fail, pytest-suspect tells you where the bug probably is.**

[![CI](https://github.com/Subzero-005/pytest-suspect/actions/workflows/ci.yml/badge.svg)](https://github.com/Subzero-005/pytest-suspect/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/pytest-suspect.svg)](https://pypi.org/project/pytest-suspect/)
[![Python](https://img.shields.io/pypi/pyversions/pytest-suspect.svg)](https://pypi.org/project/pytest-suspect/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

![pytest-suspect demo](https://raw.githubusercontent.com/Subzero-005/pytest-suspect/main/docs/demo.gif)

pytest-suspect is a pytest plugin and CLI. It records which lines each test runs and, after a
failing run, prints a short ranked list of the functions, classes and lines most likely to contain
the bug, using spectrum-based fault localization (SBFL). It needs no configuration and never
changes your test results or pytest's exit code.

## Install

```bash
pip install pytest-suspect            # plain terminal output
pip install "pytest-suspect[rich]"    # coloured table
```

Python 3.9+, pytest 7+ and coverage.py 7+, on Linux, macOS and Windows.

## Quick start

```bash
pytest --suspect              # run your suite as usual, plus a suspects table on failure
pytest-suspect run -x tests/  # same thing; every argument goes to pytest
pytest-suspect report --level line --formula dstar   # re-rank the last run, no re-run
```

## Example output

```text
========================= 3 failed, 8 passed in 0.05s ==========================
=========== pytest-suspect: likely bug locations (ochiai, function) ============
#  score  suspect                      location                failing  diff
1  0.866  shop.pricing.apply_discount  src/shop/pricing.py:8       3/3  changed
2  0.816  shop.pricing.total           src/shop/pricing.py:18      2/3
3  0.471  shop.pricing.subtotal        src/shop/pricing.py:2       2/3
4  0.289  shop.pricing.add_tax         src/shop/pricing.py:12      1/3
Confidence: medium (#1 leads #2 by 6%, 3 failing tests)
Based on 3 failing and 8 passing tests; 0 line(s) no test ran are not ranked.
```

`location` is the most suspicious line ("hot line") inside the unit, `failing` is how many of the
failing tests ran it, and `changed` marks code you changed relative to your main branch.

## How scoring works

1. coverage.py tags every executed line with the id of the test that ran it (setup, call and teardown included).
2. For each line, count `ef` / `ep`: failing / passing tests that ran it (`nf`, `np` for those that didn't).
3. Score it, by default with Ochiai: `ef / sqrt((ef + nf) * (ef + ep))`. Lines run mostly by failing tests score high.
4. A function scores as its best line; a class as its best method. Lines changed in your git diff get a 1.5x boost.
5. Rank by score, then changed-in-diff, then fewer passing tests, then file/line order.

More detail in [docs/how-it-works.md](docs/how-it-works.md).

## Options

Every option can also go in `pyproject.toml` (see below). The command line wins over the file.

| Flag | pyproject key | Default | What it does |
|---|---|---|---|
| `--suspect` | | off | Turn the plugin on. |
| `--suspect-top N` | `top` | `5` | Number of suspects to show. |
| `--suspect-formula` | `formula` | `ochiai` | `ochiai`, `tarantula` or `dstar`. |
| `--suspect-level` | `level` | `function` | Rank `function`, `class`, `line` or `file`. |
| `--suspect-aggregate` | `aggregate` | `max` | Combine line scores into a unit score by `max` or `mean`. |
| `--suspect-source PATH` | `source` | `src/` or rootdir | Code to measure (repeatable). |
| `--suspect-exclude GLOB` | `exclude` | none | Files to leave out, relative to the rootdir (repeatable). |
| `--suspect-base REF` | `base` | merge-base with main/master | Git ref to diff against. |
| `--suspect-diff-weight X` | `diff_weight` | `1.5` | Score multiplier for changed lines. |
| `--suspect-no-diff` | `diff = false` | diff on | Turn off the git boost. |
| `--suspect-per-test` | `per_test` | off | Also show the top 3 suspects for each failing test. |
| `--suspect-rerun N` | `rerun` | `0` | Re-run failures N times; tests that pass on a rerun are treated as flaky and ignored. |
| `--suspect-json PATH` | `json` | | Full ranked data as JSON. |
| `--suspect-md PATH` | `md` | | Short Markdown report for PR comments. |
| `--suspect-sarif PATH` | `sarif` | | SARIF 2.1.0 for GitHub code scanning. |
| `--suspect-no-cache` | `cache = false` | cache on | Don't save raw data to `.pytest-suspect/`. |

```toml
[tool.pytest-suspect]
formula = "dstar"
top = 10
level = "function"
source = ["src"]
exclude = ["src/mypkg/_generated/*"]
diff_weight = 2.0
```

Full reference: [docs/configuration.md](docs/configuration.md).

## Pull requests and CI

The bundled GitHub Action runs your tests, comments the suspects on the pull request (updating a
single comment), and can upload SARIF so suspects show up in code scanning:

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0
- uses: Subzero-005/pytest-suspect@v1
  with:
    pytest-args: "-q"
    sarif: "true"
```

See [docs/github-action.md](docs/github-action.md) and [examples/suspect-pr.yml](examples/suspect-pr.yml).

## Special cases

- **No failing tests:** prints "All tests passed, nothing to localize."
- **All tests fail, or fewer than 5 pass:** still ranks, but warns that confidence is low.
- **Collection errors:** localization is skipped and the reason is printed.
- **pytest-xdist:** works with `-n`; worker coverage is merged before scoring.
- **Flaky tests:** use `--suspect-rerun N`. Reruns never change the reported results.
- **Code no test ran** is never ranked; the count of such lines is reported.
- **Internal errors** print one warning line; your run, results and exit code are untouched.
- **pytest-cov / `coverage run`:** works alongside them. pytest-suspect tags tests on the running measurement instead of starting its own, so your coverage reports, `--cov-fail-under` and exit code are unchanged. (On Python 3.14+, run `coverage run` with `COVERAGE_CORE=ctrace`; pytest-cov is handled automatically.)

## Limits

- It ranks **likely** suspects. It does not prove where the bug is.
- It needs at least one failing test, and it gets sharper with more passing tests that run nearby code.
- Bugs of omission (missing code) show up as the code around the gap, not the gap itself.
- If every test runs the buggy line, no spectrum method can single it out. Try `--suspect-level line` or `--suspect-per-test`.
- Code that only runs at import time (module-level setup, registries built on import) runs before any test, so a bug there can't be tied to the tests it breaks.

## Accuracy and overhead

**Real projects.** `scripts/mutate.py` plants one realistic bug at a time in a real project
(operator swaps, off-by-one constants, flipped or dropped conditions) and checks where
pytest-suspect ranks the bugged function. Over 90 detected bugs in
[toolz](https://github.com/pytoolz/toolz), [python-semver](https://github.com/python-semver/python-semver)
and [humanize](https://github.com/python-humanize/humanize):

| formula | top-1 | top-3 | top-5 |
|---|---:|---:|---:|
| ochiai (default) | 77% | 97% | 98% |
| dstar | 79% | 97% | 98% |
| tarantula | 63% | 92% | 96% |

The two bugs never ranked were in code that runs only at import time (see Limits). Planted bugs
are easier to find than many bugs that occur in the wild, so read these as an upper-end estimate.
Per-project results and the sample-project table are in [docs/benchmarks.md](docs/benchmarks.md).

**Overhead.** On a generated worst-case project (1,040 tiny tests, all time spent in traced code)
a run with the plugin takes 1.8x as long on macOS and 2.1x on GitHub's Linux runners, against a
target of under 2x. Suites whose tests do more work (I/O, fixtures, libraries) see a lower ratio.

## Python API

```python
from pathlib import Path
from pytest_suspect import Settings, analyze, load_run

run = load_run(Path(".pytest-suspect"))
result = analyze(run, Settings(formula="dstar", level="class"))
for unit in result.units[:5]:
    print(unit.rank, f"{unit.score:.2f}", unit.name, f"{unit.path}:{unit.line}")
```

See [docs/api.md](docs/api.md) for the stable API, custom formulas and the JSON schema.

## Mixed-language repositories

For repositories with JavaScript, TypeScript or Java next to Python, see
[testweave](https://github.com/Subzero-005/testweave). It runs every project's tests
with one command and one report, and `testweave test --localize` runs pytest-suspect
on the Python projects.

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). In short:

```bash
git clone https://github.com/Subzero-005/pytest-suspect && cd pytest-suspect
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest                     # unit, integration and end-to-end tests
ruff check . && ruff format --check . && mypy
python scripts/accuracy.py # accuracy on the sample projects
```

New sample projects (a small package with one planted bug, its tests and an `EXPECTED` file naming
the buggy function) are especially useful.

## License

MIT. See [LICENSE](LICENSE).
