# How pytest-suspect works

pytest-suspect implements **spectrum-based fault localization (SBFL)**. The idea: code that
failing tests run often and passing tests run rarely is more likely to contain the bug.

## 1. Per-test coverage

With `--suspect`, the plugin starts a coverage.py measurement limited to your project source:

- `--suspect-source` if given, else `src/` if it exists, else the rootdir.
- Test files (`test_*.py`, `*_test.py`, `conftest.py`), `tests/` folders, virtualenvs,
  `site-packages`, build output and anything matching `exclude` are never ranked.

Before each test, the plugin switches coverage.py's *dynamic context* to the test's node id, so
every line executed during setup, call and teardown is tagged with that test. Lines that run only
at import time (`def` lines, module constants) carry no test id and are never attributed to a
test. The context only changes when the next test starts, which keeps overhead low.

**Sharing an existing measurement.** If pytest-cov is active (for example `--cov` in your
`addopts`) or the run is inside `coverage run`, pytest-suspect does not start a second
measurement. It switches the test context on the one already running and, at the end of the
session, reads its data, which pytest-cov has already combined across xdist workers. Coverage
numbers are unchanged: contexts only add test ids to the data, as `--cov-context=test` does, so
reports, `--cov-fail-under` and the exit code behave as before. pytest-cov's own
`<test>|setup/run/teardown` context names are understood too.

coverage.py's `sys.monitoring` core (the default on Python 3.14+) cannot record contexts. When
pytest-cov is active, pytest-suspect sets `COVERAGE_CORE` to the C tracer (or the Python tracer if
the C one is unavailable) just before pytest-cov starts, unless you set `COVERAGE_CORE` yourself.
This changes how lines are traced, not which lines count as covered. A `coverage run` process has
already started measuring by then, so pytest-suspect tells you to re-run it with
`COVERAGE_CORE=ctrace` instead of producing a wrong ranking.

On Python 3.12+ coverage.py can use `sys.monitoring`, which does not support dynamic contexts.
pytest-suspect asks for the C tracer instead, which coverage.py replaces with its Python tracer if
the C extension is missing.

## 2. Outcomes

Each test's phase reports (`pytest_runtest_logreport`) become one verdict:

| Situation | Counts as |
|---|---|
| any phase failed or errored (setup, call, teardown) | failed |
| skipped | ignored |
| `xfail` that failed | passed (it behaved as expected) |
| non-strict xpass | passed |
| strict xpass | failed |
| parametrized test | each parameter set is its own test |

With `--suspect-rerun N`, every failed test is re-run up to N times out of band (no reports, no
effect on results or exit code). A test that passes on any rerun is flaky and is left out of the
analysis.

## 3. The spectrum

For each covered line the plugin keeps the set of tests that ran it as a Python integer used as a
bitset (bit *i* = test *i*). That is sparse (lines no test ran cost nothing) and fast:
`ef = popcount(line_bits & failed_bits)`.

- `ef` / `ep`: failing / passing tests that ran the line
- `nf` / `np`: failing / passing tests that did not

## 4. Formulas

| Formula | Score | Notes |
|---|---|---|
| Ochiai (default) | `ef / sqrt((ef+nf) * (ef+ep))` | Robust default, already in 0-1. |
| Tarantula | `(ef/F) / (ef/F + ep/P)` | Classic; often ties callers and callees. |
| DStar (`*` = 2) | `ef² / (ep + nf)` | Often the most precise. Unbounded, so rescaled to 0-1; a line run by every failing test and no passing test scores 1. |

Zero denominators give 0 (or infinity, for DStar), never an exception. Custom formulas can be
registered with `pytest_suspect.register_formula`.

## 5. Mapping lines to code

Each source file is parsed with `ast`. A line maps to the innermost function or method containing
it (decorators included), named `module.Class.method`. Nested functions are named
`module.outer.inner`. Class-body lines map to the class, and module-level lines to `module:<name>`.

## 6. Aggregation and levels

| Level | Unit | Score |
|---|---|---|
| `function` (default) | function / method | max (or mean) of its line scores |
| `class` | class; free functions group under `module:<name>` | max of its lines |
| `line` | single line | the line score |
| `file` | file | max of its lines |

The line with the best score is the unit's **hot line**, shown as its location.

## 7. Git-diff boost

Inside a git repository, lines changed relative to the base (`--suspect-base`, default: the
merge-base of `HEAD` with `main`, `master`, `origin/main` or `origin/master`), plus uncommitted
and untracked changes, are multiplied by `--suspect-diff-weight` (1.5) for ranking and marked
`changed`. The displayed score stays the unboosted formula score. Without git, or outside a
repository, the boost is silently skipped.

## 8. Ranking, ties and confidence

Units with a zero score are dropped. The rest are sorted by boosted score, then changed-in-diff,
then fewer passing tests covering the unit, then file and line. When several units share the top
score, the report says so.

Confidence:

- **low** if no or fewer than 5 tests passed, or the top suspects are tied;
- otherwise points: relative gap between #1 and #2 of at least 20% scores 2, at least 5% scores
  1, and 2 or more failing tests add 1. 3 points is **high**, 1-2 **medium**, 0 **low**.

## 9. Cache

After each run the raw data (outcomes, per-test line coverage, executable lines) is written to
`.pytest-suspect/last-run.json`, with a `.gitignore` inside. `pytest-suspect report` re-ranks it
with any formula, level or output format without re-running tests.

## 10. pytest-xdist

Each worker measures its own tests and sends compact coverage data to the controller in its
`workeroutput` when it finishes. The controller merges them (outcomes already arrive through the
normal report stream) and analyzes as usual.
