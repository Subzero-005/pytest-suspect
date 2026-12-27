"""Integration tests: run real pytest sessions with the plugin in a subprocess."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

CLI = (sys.executable, "-m", "pytest_suspect")

CALC = """
def add(a, b):
    return a + b


def sub(a, b):
    return a + b  # bug


def mul(a, b):
    return a * b


def unused():
    return 42
"""

TESTS = """
from calc import add, mul, sub


def test_add():
    assert add(1, 2) == 3


def test_add_neg():
    assert add(-1, -2) == -3


def test_mul():
    assert mul(2, 3) == 6


def test_mul_zero():
    assert mul(5, 0) == 0


def test_sub():
    assert sub(5, 3) == 2


def test_sub_zero():
    assert sub(0, 0) == 0
"""


@pytest.fixture
def calc(pytester: pytest.Pytester) -> pytest.Pytester:
    pytester.makepyfile(calc=CALC, test_calc=TESTS)
    return pytester


def run(pytester: pytest.Pytester, *args: str) -> pytest.RunResult:
    return pytester.runpytest_subprocess("-p", "no:cacheprovider", *args)


def read_json(pytester: pytest.Pytester, name: str = "s.json") -> dict:  # type: ignore[type-arg]
    return json.loads((pytester.path / name).read_text())


def test_inactive_without_flag(calc: pytest.Pytester) -> None:
    result = run(calc)
    assert "pytest-suspect" not in result.stdout.str()
    assert not (calc.path / ".pytest-suspect").exists()


def test_ranks_bug_and_keeps_exit_code(calc: pytest.Pytester) -> None:
    plain = run(calc)
    result = run(calc, "--suspect")
    assert result.ret == plain.ret == 1
    result.assert_outcomes(passed=5, failed=1)
    result.stdout.re_match_lines([r"^1\s+0\.707\s+calc\.sub\s+calc\.py:6\s+1/1"])
    result.stdout.fnmatch_lines(["Confidence: *", "Based on 1 failing and 5 passing tests*"])
    assert (calc.path / ".pytest-suspect" / "last-run.json").is_file()
    # The section is printed after pytest's final summary line.
    lines = result.stdout.lines
    summary = max(i for i, line in enumerate(lines) if "1 failed, 5 passed" in line)
    section = max(i for i, line in enumerate(lines) if "likely bug locations" in line)
    assert section > summary


def test_never_executed_code_not_ranked(calc: pytest.Pytester) -> None:
    run(calc, "--suspect", "--suspect-json", "s.json")
    data = read_json(calc)
    assert "calc.unused" not in [s["name"] for s in data["suspects"]]
    assert data["counts"]["uncovered_lines"] == 1


def test_no_failures(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        calc=CALC, test_calc="from calc import add\n\ndef test_a():\n    assert add(1, 1) == 2\n"
    )
    result = run(pytester, "--suspect")
    assert result.ret == 0
    result.stdout.fnmatch_lines(["All tests passed, nothing to localize."])


def test_all_fail(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        calc=CALC,
        test_calc="from calc import sub\n\ndef test_a():\n    assert sub(3, 1) == 2\n\n"
        "def test_b():\n    assert sub(5, 1) == 4\n",
    )
    result = run(pytester, "--suspect")
    assert result.ret == 1
    result.stdout.fnmatch_lines(["warning: All tests failed*", "Confidence: low*"])


def test_collection_error(calc: pytest.Pytester) -> None:
    calc.makepyfile(test_broken="import does_not_exist\n")
    result = run(calc, "--suspect")
    assert result.ret == 2
    result.stdout.fnmatch_lines(["*collection error(s)*localization was skipped*"])


def test_outcome_semantics(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        calc=CALC,
        test_calc="""
import pytest
from calc import add, sub

@pytest.fixture
def broken_teardown():
    yield
    raise RuntimeError("teardown")

def test_ok():
    assert add(1, 1) == 2

@pytest.mark.skip
def test_skipped():
    sub(1, 1)

@pytest.mark.xfail(reason="known")
def test_xfail_fails():
    assert add(1, 1) == 3

@pytest.mark.xfail(strict=True)
def test_strict_xpass():
    assert add(1, 1) == 2

def test_teardown_error(broken_teardown):
    add(2, 2)

@pytest.mark.parametrize("a,b,c", [(1, 1, 0), (2, 1, 1), (2, 2, 0)])
def test_sub(a, b, c):
    assert sub(a, b) == c
""",
    )
    result = run(pytester, "--suspect", "--suspect-json", "s.json")
    assert result.ret == 1
    data = read_json(pytester)
    # failed: strict xpass, teardown error, 3 sub params -> 5; passed: ok + xfail_fails = 2
    assert data["counts"] == {**data["counts"], "failed": 5, "passed": 2}


def test_reports_written(calc: pytest.Pytester) -> None:
    result = run(
        calc,
        "--suspect",
        "--suspect-json",
        "s.json",
        "--suspect-md",
        "out/s.md",
        "--suspect-sarif",
        "s.sarif",
    )
    result.stdout.fnmatch_lines(["pytest-suspect: wrote *s.json"])
    assert read_json(calc)["suspects"][0]["name"] == "calc.sub"
    assert "`calc.sub`" in (calc.path / "out" / "s.md").read_text()
    sarif = json.loads((calc.path / "s.sarif").read_text())
    assert sarif["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["region"] == {
        "startLine": 6
    }


def test_levels_and_formulas(calc: pytest.Pytester) -> None:
    for level in ("function", "class", "line", "file"):
        for formula in ("ochiai", "tarantula", "dstar"):
            result = run(
                calc, "--suspect", f"--suspect-level={level}", f"--suspect-formula={formula}"
            )
            assert result.ret == 1
            result.stdout.fnmatch_lines([f"*likely bug locations ({formula}, {level})*"])


def test_pyproject_config_and_cli_override(calc: pytest.Pytester) -> None:
    calc.makepyprojecttoml('[tool.pytest-suspect]\nformula = "tarantula"\ntop = 1\nbogus = 1\n')
    result = run(calc, "--suspect")
    result.stdout.fnmatch_lines(
        ["*(tarantula, function)*", "warning: ignoring unknown option 'bogus'*"]
    )
    assert not any(line.startswith("2 ") for line in result.stdout.lines)
    result = run(calc, "--suspect", "--suspect-formula", "dstar")
    result.stdout.fnmatch_lines(["*(dstar, function)*"])


def test_per_test_view(calc: pytest.Pytester) -> None:
    result = run(calc, "--suspect", "--suspect-per-test")
    result.stdout.fnmatch_lines(
        ["*suspects per failing test*", "test_calc.py::test_sub", "  1. 0.707  calc.sub*"]
    )


def test_flaky_rerun(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        calc=CALC,
        test_calc="""
from pathlib import Path
from calc import add, sub

def test_flaky():
    marker = Path("ran-once")
    first = not marker.exists()
    marker.write_text("x")
    assert not first and add(1, 1) == 2

def test_ok():
    assert add(1, 2) == 3

def test_sub():
    assert sub(3, 1) == 2
""",
    )
    result = run(pytester, "--suspect", "--suspect-rerun", "2", "--suspect-json", "s.json")
    assert result.ret == 1
    result.assert_outcomes(passed=1, failed=2)  # reruns never change reported results
    data = read_json(pytester)
    assert data["flaky_tests"] == ["test_calc.py::test_flaky"]
    assert data["counts"]["failed"] == 1
    assert data["suspects"][0]["name"] == "calc.sub"


def test_internal_error_does_not_break_run(calc: pytest.Pytester) -> None:
    calc.makeconftest(
        """
import pytest_suspect.plugin as plugin

def boom(*args, **kwargs):
    raise RuntimeError("kaboom")

plugin.analyze = boom
"""
    )
    result = run(calc, "--suspect")
    assert result.ret == 1
    result.assert_outcomes(passed=5, failed=1)
    result.stdout.fnmatch_lines(
        ["pytest-suspect: internal error while ranking suspects: RuntimeError: kaboom*"]
    )


def _coverage_run(calc: pytest.Pytester) -> pytest.RunResult:
    return calc.run(
        sys.executable,
        "-m",
        "coverage",
        "run",
        "-m",
        "pytest",
        "--suspect",
        "-p",
        "no:cacheprovider",
    )


def test_shares_coverage_run(calc: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COVERAGE_CORE", "ctrace")
    result = _coverage_run(calc)
    assert result.ret == 1
    result.stdout.re_match_lines([r"^1\s+0\.707\s+calc\.sub\s+calc\.py:6"])
    report = calc.run(sys.executable, "-m", "coverage", "report")
    assert report.ret == 0  # the user's own coverage data is still written
    report.stdout.fnmatch_lines(["*calc.py*"])


def test_coverage_run_with_sysmon_is_explained(
    calc: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    if sys.version_info < (3, 12):
        pytest.skip("sys.monitoring needs Python 3.12+")
    import coverage

    if coverage.version_info < (7, 9):
        pytest.skip("this coverage.py version has no sysmon core")
    monkeypatch.setenv("COVERAGE_CORE", "sysmon")
    result = _coverage_run(calc)
    assert result.ret == 1
    result.stdout.fnmatch_lines(["pytest-suspect: disabled: *sys.monitoring*COVERAGE_CORE=ctrace*"])


def test_pytest_cov_gets_a_context_core(calc: pytest.Pytester) -> None:
    """With pytest-cov, --suspect picks a core that keeps contexts (needed on 3.14+)."""
    pytest.importorskip("pytest_cov")
    calc.makeconftest(
        "import os\n\ndef pytest_sessionstart(session):\n"
        "    print('CORE=' + os.environ.get('COVERAGE_CORE', ''))\n"
    )
    result = run(calc, "--suspect", "--cov=.", "-s")
    result.stdout.fnmatch_lines(["CORE=*trace"])
    result = run(calc, "--cov=.", "-s")
    result.stdout.fnmatch_lines(["CORE="])


def test_shares_pytest_cov(calc: pytest.Pytester) -> None:
    pytest.importorskip("pytest_cov")
    result = run(calc, "--suspect", "--cov=.", "--cov-report=term")
    assert result.ret == 1
    result.stdout.fnmatch_lines(["TOTAL*"])  # pytest-cov still reports
    result.stdout.re_match_lines([r"^1\s+0\.707\s+calc\.sub\s+calc\.py:6"])
    assert "disabled" not in result.stdout.str()


def test_pytest_cov_test_contexts_are_understood(calc: pytest.Pytester) -> None:
    pytest.importorskip("pytest_cov")
    result = run(calc, "--suspect", "--cov=.", "--cov-context=test", "--suspect-json", "s.json")
    assert result.ret == 1
    data = read_json(calc)
    assert data["suspects"][0]["name"] == "calc.sub"
    assert data["suspects"][0]["failing_tests"] == ["test_calc.py::test_sub"]


def test_pytest_cov_fail_under_exit_code_unchanged(calc: pytest.Pytester) -> None:
    pytest.importorskip("pytest_cov")
    args = ("--cov=.", "--cov-fail-under=100", "-k", "add")
    plain = run(calc, *args)
    with_suspect = run(calc, "--suspect", *args)
    assert plain.ret == with_suspect.ret != 0


def test_pytest_cov_with_xdist(calc: pytest.Pytester) -> None:
    pytest.importorskip("pytest_cov")
    pytest.importorskip("xdist")
    result = run(calc, "--suspect", "-n", "2", "--cov=.", "--suspect-json", "s.json")
    assert result.ret == 1
    data = read_json(calc)
    assert data["suspects"][0]["name"] == "calc.sub"
    assert (data["counts"]["failed"], data["counts"]["passed"]) == (1, 5)


def test_src_layout_and_explicit_source(pytester: pytest.Pytester) -> None:
    (pytester.path / "src" / "mypkg").mkdir(parents=True)
    (pytester.path / "src" / "mypkg" / "__init__.py").write_text("")
    (pytester.path / "src" / "mypkg" / "calc.py").write_text(CALC)
    (pytester.path / "tests").mkdir()
    (pytester.path / "tests" / "test_calc.py").write_text(
        TESTS.replace("from calc", "from mypkg.calc")
    )
    pytester.makeini("[pytest]\npythonpath = src\n")
    result = run(pytester, "--suspect")
    result.stdout.re_match_lines([r"^1\s+0\.707\s+mypkg\.calc\.sub\s+src/mypkg/calc\.py:7"])
    result = run(pytester, "--suspect", "--suspect-source", "nowhere")
    result.stdout.fnmatch_lines(["*executed no measured project code*"])


def test_exclude(calc: pytest.Pytester) -> None:
    result = run(calc, "--suspect", "--suspect-exclude", "calc.py")
    result.stdout.fnmatch_lines(["*executed no measured project code*"])


def test_xdist(calc: pytest.Pytester) -> None:
    pytest.importorskip("xdist")
    result = run(calc, "--suspect", "-n", "2", "--suspect-json", "s.json")
    assert result.ret == 1
    data = read_json(calc)
    assert data["suspects"][0]["name"] == "calc.sub"
    assert data["counts"]["failed"] == 1
    assert data["counts"]["passed"] == 5
    assert data["counts"]["uncovered_lines"] == 1


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_git_diff_boost(pytester: pytest.Pytester) -> None:
    fixed = CALC.replace("return a + b  # bug", "return a - b")
    pytester.makepyfile(
        calc=fixed,
        test_calc=TESTS + "\n\ndef test_mul_three():\n    assert mul(3, 2) == 6\n",
    )
    git(pytester.path, "init", "-q", "-b", "main")
    git(pytester.path, "add", ".")
    git(pytester.path, "commit", "-q", "-m", "init")
    # New, uncommitted change introduces a bug in mul.
    (pytester.path / "calc.py").write_text(fixed.replace("return a * b", "return a * b + (a == 3)"))
    result = run(pytester, "--suspect", "--suspect-json", "s.json")
    assert result.ret == 1
    data = read_json(pytester)
    top = data["suspects"][0]
    assert (top["name"], top["changed"]) == ("calc.mul", True)
    assert top["rank_score"] == pytest.approx(top["score"] * 1.5)
    assert data["diff"]["enabled"]
    result.stdout.re_match_lines([r"^1\s+\S+\s+calc\.mul\s+calc\.py:\d+\s+1/1\s+changed"])
    no_diff = run(pytester, "--suspect", "--suspect-no-diff", "--suspect-json", "s.json")
    assert no_diff.ret == result.ret
    assert not read_json(pytester)["diff"]["enabled"]


def test_cli_report_from_cache(calc: pytest.Pytester) -> None:
    run(calc, "--suspect")
    result = calc.run(*CLI, "report", "--formula", "tarantula", "--level", "line", "--md", "r.md")
    assert result.ret == 0
    result.stdout.fnmatch_lines(["*(tarantula, line)*", "*calc.sub*calc.py:6*"])
    assert (calc.path / "r.md").is_file()


def test_cli_report_without_cache(pytester: pytest.Pytester) -> None:
    result = pytester.run(*CLI, "report")
    assert result.ret == 2
    result.stderr.fnmatch_lines(["*no cached run*"])


def test_cli_run_passes_exit_code(calc: pytest.Pytester) -> None:
    result = calc.run(*CLI, "run", "-q", "-p", "no:cacheprovider")
    assert result.ret == 1
    result.stdout.fnmatch_lines(["*likely bug locations*"])
    assert calc.run(*CLI, "run", "-q", "-k", "add").ret == 0


def test_cli_version_and_help(pytester: pytest.Pytester) -> None:
    from pytest_suspect import __version__
    from pytest_suspect.cli import main

    assert main([]) == 0
    result = pytester.run(*CLI, "--version")
    result.stdout.fnmatch_lines([f"pytest-suspect {__version__}"])
    script = Path(sys.executable).parent / (
        "pytest-suspect.exe" if sys.platform == "win32" else "pytest-suspect"
    )
    if script.exists():  # console-script entry point is installed
        assert pytester.run(str(script), "--version").ret == 0


def test_custom_formula_from_conftest(calc: pytest.Pytester) -> None:
    calc.makeconftest(
        """
from pytest_suspect import register_formula

register_formula("justef", lambda ef, ep, nf, np: float(ef), bounded=False)
"""
    )
    calc.makepyprojecttoml('[tool.pytest-suspect]\nformula = "justef"\n')
    result = run(calc, "--suspect")
    result.stdout.fnmatch_lines(["*likely bug locations (justef, function)*"])
