# Benchmarks

## Sample projects (run in CI)

`python scripts/accuracy.py` runs each project in `tests/fixtures/projects` (one planted bug each)
and re-ranks the result with every formula. Rank of the planted bug at function level:

| project | bug | ochiai | tarantula | dstar |
|---|---|---:|---:|---:|
| helper_bug | wrong slice in a private helper | 1 | 1 | 1 |
| missing_condition | missing upper bound check | 1 | 2 | 1 |
| off_by_one | slice end off by one | 1 | 2 | 1 |
| wrong_class_method | wrong formula in one subclass method | 1 | 1 | 1 |
| wrong_operator | `+` instead of `-` | 1 | 2 | 1 |
| wrong_operator_oneliner | `40` instead of `400` in a one-line predicate | 2 | 2 | 1 |
| **top-1** | | 5/6 | 2/6 | 6/6 |
| **top-3 / top-5** | | 6/6 | 6/6 | 6/6 |

The end-to-end tests require every planted bug to be in the top 3 with the default formula.

These projects are small and were written for testing, so these numbers show that the pipeline
works. They don't predict real-world accuracy.

## Real bugs: BugsInPy

`scripts/bugsinpy.py` evaluates pytest-suspect on [BugsInPy](https://github.com/soarsmu/BugsInPy),
a collection of real bugs from projects such as black, httpie, pandas and youtube-dl:

```bash
git clone https://github.com/soarsmu/BugsInPy ~/BugsInPy
python scripts/bugsinpy.py --bugsinpy ~/BugsInPy --work /tmp/bip black:1 black:2 httpie:1 \
    --results results.json
```

For each bug it checks out the buggy commit, builds the project's environment with the BugsInPy
tools, runs the relevant test files with `--suspect`, and takes the functions edited by the
official fix patch as ground truth. It prints top-1/3/5/10 accuracy over the bugs that could be
built.

No BugsInPy results are published yet. Many BugsInPy environments pin old Python versions and
take a long time to build, so the run is manual rather than part of CI. If you run it, please open
an issue or pull request with your `results.json`.

## Overhead

`python scripts/overhead.py` generates a package of 40 modules × 25 loop-heavy functions with
1,040 tests and times `pytest` with and without `--suspect` (median of several runs):

| Suite | pytest | pytest --suspect | ratio |
|---|---:|---:|---:|
| 1,040 tests (Python 3.9, macOS) | 0.42 s | 0.73 s | 1.76x |
| 3,280 tests (`--modules 80 --functions 40`) | 1.06 s | 2.03 s | 1.92x |
| 1,040 tests (Python 3.12, GitHub ubuntu-latest runner) | 0.43 s | 0.90 s | 2.07x |

On this worst case the target of under 2x is met on macOS but slightly missed on GitHub's Linux
runners.

This is close to the worst case: each test is tiny and all of its time is spent in traced project
code. Suites whose tests spend time in I/O, fixtures or third-party code see a lower ratio. The
cost is coverage.py's line tracer plus one context switch per test. Ranking itself takes
milliseconds.
