"""Map source lines to the code units (functions, methods, classes) that contain them."""

from __future__ import annotations

import ast
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional, Union

UnitKind = Literal["function", "class", "module"]

_FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)


@dataclass(frozen=True)
class CodeUnit:
    """A function, method, class body or module.

    ``name`` is fully qualified, e.g. ``pkg.mod.Class.method``; module-level
    code is named ``module:pkg.mod``. ``class_name`` is the qualified name of
    the innermost enclosing class, if any.
    """

    name: str
    kind: UnitKind
    file: str
    start: int
    end: int
    module: str
    class_name: Optional[str] = None


def module_name(path: Union[str, Path], roots: Sequence[Union[str, Path]]) -> str:
    """Dotted module name of ``path`` relative to the most specific matching root.

    ``src/pkg/mod.py`` with root ``src`` gives ``pkg.mod``; a package
    ``__init__.py`` gives the package name.
    """
    file_path = Path(os.path.abspath(path))
    candidates = sorted((Path(os.path.abspath(r)) for r in roots), key=lambda r: -len(r.parts))
    for root in candidates:
        try:
            relative = file_path.relative_to(root)
        except ValueError:
            continue
        parts = list(relative.with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        if parts:
            return ".".join(parts)
        return file_path.parent.name or file_path.stem
    return file_path.stem


class FileMap:
    """Line -> innermost :class:`CodeUnit` lookup for one source file."""

    def __init__(self, file: str, module: str, source: Optional[str] = None) -> None:
        self.file = file
        self.module = module
        self.units: list[CodeUnit] = []
        if source is None:
            try:
                with open(file, "rb") as handle:
                    source = handle.read().decode("utf-8", errors="replace")
            except OSError:
                source = ""
        line_count = source.count("\n") + 1
        self.module_unit = CodeUnit(f"module:{module}", "module", file, 1, line_count, module)
        self._by_line: list[Optional[CodeUnit]] = [None] * (line_count + 2)
        try:
            tree = ast.parse(source, filename=file)
        except (SyntaxError, ValueError):
            return
        self._walk(tree, [module], None)

    def _paint(self, unit: CodeUnit) -> None:
        self.units.append(unit)
        last = min(unit.end, len(self._by_line) - 1)
        for line in range(unit.start, last + 1):
            self._by_line[line] = unit

    def _walk(self, node: ast.AST, prefix: list[str], class_name: Optional[str]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (*_FUNCTION_NODES, ast.ClassDef)):
                qualified = [*prefix, child.name]
                start = min([child.lineno] + [d.lineno for d in child.decorator_list])
                end = getattr(child, "end_lineno", None) or child.lineno
                if isinstance(child, ast.ClassDef):
                    name = ".".join(qualified)
                    self._paint(CodeUnit(name, "class", self.file, start, end, self.module, name))
                    self._walk(child, qualified, name)
                else:
                    self._paint(
                        CodeUnit(
                            ".".join(qualified),
                            "function",
                            self.file,
                            start,
                            end,
                            self.module,
                            class_name,
                        )
                    )
                    self._walk(child, qualified, class_name)
            else:
                self._walk(child, prefix, class_name)

    def unit_for_line(self, line: int) -> CodeUnit:
        """Innermost unit containing ``line``; module-level lines map to the module unit."""
        if 0 < line < len(self._by_line):
            unit = self._by_line[line]
            if unit is not None:
                return unit
        return self.module_unit
