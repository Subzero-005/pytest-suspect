from __future__ import annotations

from pathlib import Path

from pytest_suspect.mapping import FileMap, module_name

SOURCE = """\
import os

CONSTANT = 1


def top(x):
    return x + 1


class Outer:
    attr = 2

    def method(self):
        def helper():
            return 3
        return helper()

    @staticmethod
    def static():
        return 4

    class Inner:
        def deep(self):
            return 5


async def coro():
    return 6
"""


def fmap() -> FileMap:
    return FileMap("/p/pkg/mod.py", "pkg.mod", SOURCE)


def test_module_level_lines() -> None:
    assert fmap().unit_for_line(1).name == "module:pkg.mod"
    assert fmap().unit_for_line(3).kind == "module"


def test_function() -> None:
    unit = fmap().unit_for_line(7)
    assert (unit.name, unit.kind, unit.class_name) == ("pkg.mod.top", "function", None)


def test_class_body_line_maps_to_class() -> None:
    unit = fmap().unit_for_line(11)
    assert (unit.name, unit.kind) == ("pkg.mod.Outer", "class")


def test_method_and_nested_function() -> None:
    assert fmap().unit_for_line(16).name == "pkg.mod.Outer.method"
    nested = fmap().unit_for_line(15)
    assert nested.name == "pkg.mod.Outer.method.helper"
    assert nested.class_name == "pkg.mod.Outer"


def test_decorated_method_includes_decorator() -> None:
    assert fmap().unit_for_line(18).name == "pkg.mod.Outer.static"
    assert fmap().unit_for_line(20).name == "pkg.mod.Outer.static"


def test_inner_class() -> None:
    unit = fmap().unit_for_line(24)
    assert unit.name == "pkg.mod.Outer.Inner.deep"
    assert unit.class_name == "pkg.mod.Outer.Inner"


def test_async_function() -> None:
    assert fmap().unit_for_line(28).name == "pkg.mod.coro"


def test_out_of_range_line() -> None:
    assert fmap().unit_for_line(999).kind == "module"
    assert fmap().unit_for_line(0).kind == "module"


def test_syntax_error_falls_back_to_module() -> None:
    broken = FileMap("/p/x.py", "x", "def broken(:\n    pass\n")
    assert broken.unit_for_line(2).name == "module:x"


def test_reads_file_from_disk(tmp_path: Path) -> None:
    path = tmp_path / "m.py"
    path.write_text("def f():\n    return 1\n")
    assert FileMap(str(path), "m").unit_for_line(2).name == "m.f"


def test_missing_file_is_safe(tmp_path: Path) -> None:
    assert FileMap(str(tmp_path / "gone.py"), "gone").unit_for_line(1).kind == "module"


def test_module_name(tmp_path: Path) -> None:
    src = tmp_path / "src"
    assert module_name(src / "pkg" / "core.py", [src]) == "pkg.core"
    assert module_name(src / "pkg" / "__init__.py", [src]) == "pkg"
    assert module_name(tmp_path / "flat.py", [src, tmp_path]) == "flat"
    assert module_name(src / "pkg" / "a.py", [tmp_path, src]) == "pkg.a"  # most specific root
    assert module_name("/elsewhere/z.py", [src]) == "z"
