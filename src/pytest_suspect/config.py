"""Settings: defaults < ``[tool.pytest-suspect]`` in pyproject.toml < command line."""

from __future__ import annotations

import dataclasses
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from .formulas import DEFAULT_FORMULA, FORMULAS

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python < 3.11
    import tomli as tomllib

LEVELS = ("function", "class", "line", "file")
AGGREGATES = ("max", "mean")
CONFIG_TABLES = ("pytest-suspect", "pytest_suspect")


@dataclass(frozen=True)
class Settings:
    """Every user-facing option, already validated."""

    formula: str = DEFAULT_FORMULA
    top: int = 5
    level: str = "function"
    aggregate: str = "max"
    source: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    diff: bool = True
    base: Optional[str] = None
    diff_weight: float = 1.5
    per_test: bool = False
    rerun: int = 0
    json: Optional[str] = None
    md: Optional[str] = None
    sarif: Optional[str] = None
    cache: bool = True

    def replace(self, **changes: Any) -> Settings:
        return dataclasses.replace(self, **changes)


def _choice(choices: tuple[str, ...]) -> Callable[[Any], str]:
    def convert(value: Any) -> str:
        text = str(value).lower()
        if text not in choices:
            raise ValueError(f"must be one of {', '.join(choices)}")
        return text

    return convert


def _formula(value: Any) -> str:
    text = str(value).lower()
    if text not in FORMULAS:
        raise ValueError(f"must be one of {', '.join(sorted(FORMULAS))}")
    return text


def _positive_int(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("must be an integer")
    number = int(value)
    if number < 1:
        raise ValueError("must be at least 1")
    return number


def _non_negative_int(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("must be an integer")
    number = int(value)
    if number < 0:
        raise ValueError("must be 0 or more")
    return number


def _weight(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError("must be a number")
    number = float(value)
    if number < 1.0:
        raise ValueError("must be 1.0 or more")
    return number


def _bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in ("true", "yes", "1", "on"):
        return True
    if isinstance(value, str) and value.lower() in ("false", "no", "0", "off"):
        return False
    raise ValueError("must be true or false")


def _str_tuple(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value):
        return tuple(value)
    raise ValueError("must be a string or a list of strings")


def _opt_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("must be a string")
    return value or None


_CONVERTERS: dict[str, Callable[[Any], Any]] = {
    "formula": _formula,
    "top": _positive_int,
    "level": _choice(LEVELS),
    "aggregate": _choice(AGGREGATES),
    "source": _str_tuple,
    "exclude": _str_tuple,
    "diff": _bool,
    "base": _opt_str,
    "diff_weight": _weight,
    "per_test": _bool,
    "rerun": _non_negative_int,
    "json": _opt_str,
    "md": _opt_str,
    "sarif": _opt_str,
    "cache": _bool,
}


def load_file_config(rootdir: Path) -> tuple[dict[str, Any], list[str]]:
    """Read ``[tool.pytest-suspect]`` from ``rootdir/pyproject.toml``."""
    path = rootdir / "pyproject.toml"
    if not path.is_file():
        return {}, []
    try:
        with path.open("rb") as handle:
            document = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return {}, [f"could not read {path.name}: {exc}"]
    tool = document.get("tool", {})
    for table in CONFIG_TABLES:
        section = tool.get(table)
        if isinstance(section, dict):
            return {k.replace("-", "_"): v for k, v in section.items()}, []
    return {}, []


def resolve_settings(
    cli: Mapping[str, Any], file_config: Mapping[str, Any]
) -> tuple[Settings, list[str]]:
    """Merge config sources. Invalid values are dropped with a warning, never raised."""
    warnings: list[str] = []
    values: dict[str, Any] = {}
    for origin, source in (("pyproject.toml", file_config), ("command line", cli)):
        for key, value in source.items():
            if value is None:
                continue
            converter = _CONVERTERS.get(key)
            if converter is None:
                if origin == "pyproject.toml":
                    warnings.append(f"ignoring unknown option {key!r} in [tool.pytest-suspect]")
                continue
            try:
                values[key] = converter(value)
            except (TypeError, ValueError) as exc:
                warnings.append(f"ignoring {key}={value!r} from {origin}: {exc}")
    return Settings(**values), warnings
