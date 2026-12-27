from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from pytest_suspect.collect import normalize_path
from pytest_suspect.gitdiff import DiffInfo, changed_lines, parse_diff, resolve_base

DIFF = """\
diff --git a/pkg/a.py b/pkg/a.py
index 111..222 100644
--- a/pkg/a.py
+++ b/pkg/a.py
@@ -3 +3 @@ def f():
-    return 1
+    return 2
@@ -10,0 +11,2 @@ def g():
+    x = 1
+    y = 2
@@ -20,3 +22,0 @@ def h():
diff --git a/old.py b/old.py
deleted file mode 100644
--- a/old.py
+++ /dev/null
@@ -1,2 +0,0 @@
-x
-y
"""


def test_parse_diff(tmp_path: Path) -> None:
    changed = parse_diff(DIFF, str(tmp_path))
    key = normalize_path(str(tmp_path / "pkg" / "a.py"))
    assert changed == {key: {3, 11, 12, 22, 23}}


def test_diff_info_lookup(tmp_path: Path) -> None:
    file = str(tmp_path / "a.py")
    info = DiffInfo("base", {normalize_path(file): {4}}, {normalize_path(str(tmp_path / "n.py"))})
    assert info.is_changed(file, 4)
    assert not info.is_changed(file, 5)
    assert info.is_changed(str(tmp_path / "n.py"), 99)
    assert not info.empty


def test_no_git_repo(tmp_path: Path) -> None:
    assert changed_lines(str(tmp_path)) is None


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_changed_lines_in_repo(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.py").write_text("one\ntwo\nthree\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "init")
    git(tmp_path, "checkout", "-q", "-b", "feature")
    (tmp_path / "a.py").write_text("one\nTWO\nthree\n")
    git(tmp_path, "commit", "-q", "-am", "change")
    (tmp_path / "a.py").write_text("one\nTWO\nthree\nfour\n")  # uncommitted
    (tmp_path / "new.py").write_text("x\n")  # untracked
    info = changed_lines(str(tmp_path))
    assert info is not None
    a = str(tmp_path / "a.py")
    assert info.is_changed(a, 2)
    assert info.is_changed(a, 4)
    assert not info.is_changed(a, 1)
    assert info.is_changed(str(tmp_path / "new.py"), 1)
    assert resolve_base(str(tmp_path), "does-not-exist") is None
    assert changed_lines(str(tmp_path), "does-not-exist") is None
    explicit = changed_lines(str(tmp_path), "HEAD")
    assert explicit is not None
    assert not explicit.is_changed(a, 2)  # committed on HEAD
    assert explicit.is_changed(a, 4)


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_repo_without_commits(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    assert changed_lines(str(tmp_path)) is None
