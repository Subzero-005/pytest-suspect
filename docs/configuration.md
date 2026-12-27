# Configuration

pytest-suspect works without configuration. Settings come from three places, later ones winning:

1. built-in defaults
2. `[tool.pytest-suspect]` in the rootdir's `pyproject.toml` (`[tool.pytest_suspect]` also works;
   dashes and underscores in keys are interchangeable)
3. command-line flags

Invalid values print a warning and fall back to the default; they never stop the test run.

## Reference

| Key | Flag | Type | Default | Description |
|---|---|---|---|---|
| `formula` | `--suspect-formula` | `ochiai` \| `tarantula` \| `dstar` | `ochiai` | Scoring formula. |
| `top` | `--suspect-top` | int ≥ 1 | `5` | Suspects shown in the terminal and SARIF (JSON always has all). |
| `level` | `--suspect-level` | `function` \| `class` \| `line` \| `file` | `function` | Unit of ranking. |
| `aggregate` | `--suspect-aggregate` | `max` \| `mean` | `max` | How line scores combine into a unit score. |
| `source` | `--suspect-source` | path or list | `src/` or rootdir | Directories to measure, relative to the rootdir. |
| `exclude` | `--suspect-exclude` | glob or list | `[]` | Files to drop, matched against paths relative to the rootdir. |
| `diff` | `--suspect-no-diff` | bool | `true` | Boost code changed in git. |
| `base` | `--suspect-base` | git ref | merge-base with main/master | What "changed" is relative to. |
| `diff_weight` | `--suspect-diff-weight` | float ≥ 1 | `1.5` | Boost factor for changed lines. |
| `per_test` | `--suspect-per-test` | bool | `false` | Show top 3 suspects per failing test. |
| `rerun` | `--suspect-rerun` | int ≥ 0 | `0` | Reruns per failure for flakiness detection. |
| `json` | `--suspect-json` | path | none | Write the JSON report. |
| `md` | `--suspect-md` | path | none | Write the Markdown report. |
| `sarif` | `--suspect-sarif` | path | none | Write the SARIF report. |
| `cache` | `--suspect-no-cache` | bool | `true` | Save raw data to `.pytest-suspect/`. |

Relative report paths are resolved against the rootdir (pytest) or the current directory
(`pytest-suspect report`).

## Always on

To run localization on every test run, add the flag to pytest's own options:

```toml
[tool.pytest.ini_options]
addopts = "--suspect"
```

## `pytest-suspect report`

Re-ranks the cached last run. It accepts `--formula`, `--level`, `--aggregate`, `--top`,
`--exclude`, `--base`, `--diff-weight`, `--no-diff`, `--per-test`, `--json`, `--md`, `--sarif`,
`-v` and `--rootdir`, and reads the same `pyproject.toml` section. It exits with 2 when there is
no cache.
