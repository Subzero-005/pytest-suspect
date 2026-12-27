# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-27

### Added
- Stable public API: `analyze`, `load_run`, `save_run`, `Settings`, `RunData`, `Analysis`,
  `Confidence`, `RankedUnit`, `FORMULAS`, `Formula`, `register_formula` ([docs/api.md](docs/api.md)).
- Documentation: how it works, configuration reference, API, GitHub Action, benchmarks.
- Benchmark scripts: `scripts/accuracy.py` (sample projects, run in CI), `scripts/overhead.py`,
  and the `scripts/bugsinpy.py` harness for real bugs.
- Terminal demo GIF generated from a real run (`scripts/make_demo_gif.py`).
- Python 3.14 support and CI coverage.

### Changed
- Executable lines are now counted from compiled code objects instead of a full coverage.py
  analysis, and the coverage context is switched once per test. Together these keep overhead
  under 2x on the benchmark suite.

### Fixed
- Per-test attribution on Python 3.14+, where coverage.py's default `sysmon` core drops dynamic
  contexts: the C tracer is now requested explicitly.

## [0.4.0] - 2026-12-27

### Added
- `--suspect-md`: short Markdown report sized for pull-request comments.
- `--suspect-sarif`: SARIF 2.1.0 report for GitHub code scanning.
- Composite GitHub Action (`action.yml`) that comments the suspects on pull requests and can
  upload SARIF.

## [0.3.0] - 2026-12-27

### Added
- Git-diff boost: lines changed against `--suspect-base` (default merge-base with main/master,
  plus uncommitted and untracked changes) are weighted by `--suspect-diff-weight` and marked
  `changed`.
- Confidence line (high / medium / low) from the gap between #1 and #2 and the number of failing
  tests.
- `--suspect-per-test`: top suspects for each failing test.
- pytest-xdist support: worker coverage is merged on the controller.
- `--suspect-rerun N`: flaky tests that pass on a rerun are ignored.

## [0.2.0] - 2026-12-27

### Added
- `--suspect-level class|line|file` and `--suspect-aggregate max|mean`.
- Tarantula and DStar formulas.
- `--suspect-json` report.
- `[tool.pytest-suspect]` configuration in `pyproject.toml`.
- Raw data cache in `.pytest-suspect/` and `pytest-suspect report` to re-rank without
  re-running tests.

## [0.1.0] - 2026-12-27

### Added
- pytest plugin (`--suspect`) collecting per-test coverage via coverage.py dynamic contexts.
- Ochiai scoring, function-level ranking with hot lines and tie-breaking.
- Terminal table (coloured with rich when installed).
- Handling for no failures, all-failing suites, few passing tests and collection errors.
- `pytest-suspect run` command.

[1.0.0]: https://github.com/Subzero-005/pytest-suspect/releases/tag/v1.0.0
[0.4.0]: https://github.com/Subzero-005/pytest-suspect/releases/tag/v0.4.0
[0.3.0]: https://github.com/Subzero-005/pytest-suspect/releases/tag/v0.3.0
[0.2.0]: https://github.com/Subzero-005/pytest-suspect/releases/tag/v0.2.0
[0.1.0]: https://github.com/Subzero-005/pytest-suspect/releases/tag/v0.1.0
