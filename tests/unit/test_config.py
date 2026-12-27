from __future__ import annotations

from pathlib import Path

from pytest_suspect.config import Settings, load_file_config, resolve_settings


def test_defaults() -> None:
    settings, warnings = resolve_settings({}, {})
    assert settings == Settings()
    assert settings.formula == "ochiai"
    assert settings.top == 5
    assert settings.level == "function"
    assert settings.diff_weight == 1.5
    assert warnings == []


def test_cli_overrides_file() -> None:
    settings, _ = resolve_settings(
        {"formula": "dstar", "top": None}, {"formula": "tarantula", "top": 3, "level": "class"}
    )
    assert settings.formula == "dstar"
    assert settings.top == 3
    assert settings.level == "class"


def test_invalid_values_warn_and_fall_back() -> None:
    settings, warnings = resolve_settings(
        {}, {"top": 0, "formula": "magic", "diff_weight": 0.5, "level": "galaxy", "rerun": True}
    )
    assert settings == Settings()
    assert len(warnings) == 5


def test_unknown_file_key_warns() -> None:
    _, warnings = resolve_settings({}, {"colour": "blue"})
    assert "colour" in warnings[0]


def test_string_or_list_sources() -> None:
    settings, _ = resolve_settings({}, {"source": "lib", "exclude": ["a/*", "b/*"]})
    assert settings.source == ("lib",)
    assert settings.exclude == ("a/*", "b/*")


def test_bool_parsing() -> None:
    settings, _ = resolve_settings({}, {"diff": "no", "per_test": "yes"})
    assert settings.diff is False
    assert settings.per_test is True


def test_load_file_config(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest-suspect]\nformula = "dstar"\ndiff-weight = 2.0\nexclude = ["gen/*"]\n'
    )
    config, warnings = load_file_config(tmp_path)
    assert config == {"formula": "dstar", "diff_weight": 2.0, "exclude": ["gen/*"]}
    assert warnings == []


def test_load_file_config_missing_or_broken(tmp_path: Path) -> None:
    assert load_file_config(tmp_path) == ({}, [])
    (tmp_path / "pyproject.toml").write_text("[tool\n")
    config, warnings = load_file_config(tmp_path)
    assert config == {}
    assert "pyproject.toml" in warnings[0]


def test_load_file_config_without_section(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\n')
    assert load_file_config(tmp_path) == ({}, [])
