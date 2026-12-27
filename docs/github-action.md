# GitHub Action

`Subzero-005/pytest-suspect@v1` runs your tests with `--suspect` and:

- writes the Markdown report to the job summary;
- when tests fail on a pull request, posts the suspects as a PR comment and updates that same
  comment on later pushes;
- optionally uploads SARIF so suspects appear as code-scanning alerts on the changed lines;
- exits with pytest's exit code, so the job still fails when tests fail.

## Usage

```yaml
permissions:
  contents: read
  pull-requests: write
  security-events: write   # only for sarif: "true"

steps:
  - uses: actions/checkout@v4
    with:
      fetch-depth: 0       # history for the changed-code boost
  - uses: actions/setup-python@v5
    with:
      python-version: "3.12"
  - run: pip install -e ".[test]"
  - uses: Subzero-005/pytest-suspect@v1
    with:
      pytest-args: "-q tests/"
      top: "5"
      sarif: "true"
```

## Inputs

| Input | Default | Description |
|---|---|---|
| `pytest-args` | `""` | Extra pytest arguments. |
| `top` | `5` | Suspects to report. |
| `install` | `action` | `action` installs the exact version of the action you pinned (e.g. `@v1.0.0`) from its own source, with no PyPI needed; `pypi` installs from PyPI; `none` uses the copy already in your environment. |
| `version` | `""` | Version specifier used with `install: pypi`, e.g. `==1.0.0`. |
| `comment` | `true` | Comment on the pull request when tests fail. |
| `sarif` | `false` | Upload SARIF to code scanning. |
| `working-directory` | `.` | Where to run pytest. |
| `github-token` | `github.token` | Token used for the comment. |

## Outputs

`exit-code` (pytest's exit code) and `markdown-path`.

pytest-cov in your `addopts` is fine: pytest-suspect shares its measurement, so your coverage
reports and `--cov-fail-under` behave exactly as before.

Pull requests from forks get a read-only token, so the comment step cannot post there. The job
summary still shows the report.
