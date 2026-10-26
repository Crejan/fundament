"""`settings`: environment coercion and the schema'd settings file."""

from __future__ import annotations

import json
import logging

import pytest

from fundament_host.settings import SettingsError, env, load_settings


def test_env_coerces_to_the_default_type(monkeypatch):
    monkeypatch.setenv("T_BOOL", "yes")
    monkeypatch.setenv("T_INT", " 7 ")
    monkeypatch.setenv("T_FLOAT", "1.5")
    monkeypatch.setenv("T_LIST", "a, ,b,")
    monkeypatch.setenv("T_STR", "text")
    assert env("T_BOOL", False) is True
    assert env("T_INT", 0) == 7
    assert env("T_FLOAT", 0.0) == 1.5
    assert env("T_LIST", []) == ["a", "b"]
    assert env("T_STR", "") == "text"
    assert env("T_STR") == "text"


def test_env_unset_or_empty_is_a_copy_of_the_default(monkeypatch):
    monkeypatch.setenv("T_EMPTY", "")
    monkeypatch.delenv("T_UNSET", raising=False)
    default = ["x"]
    assert env("T_EMPTY", default) == default and env("T_EMPTY", default) is not default
    assert env("T_UNSET", 3) == 3


def test_env_errors_are_one_line_and_exit_1(monkeypatch, capsys):
    monkeypatch.delenv("T_UNSET", raising=False)
    monkeypatch.setenv("T_BAD", "maybe")
    with pytest.raises(SystemExit) as info:
        env("T_UNSET")
    assert info.value.code == 1 and capsys.readouterr().err == "T_UNSET: not set\n"
    for default in (False, 0, 0.0):
        with pytest.raises(SystemExit):
            env("T_BAD", default)
        assert capsys.readouterr().err.count("\n") == 1


def _write(tmp_path, data):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(data) if not isinstance(data, str) else data)
    return path


SCHEMA = {"name": str, "limit": (int, 3), "ratio": (float, 0.5), "on": (bool, False),
          "items": (list, []), "map": (dict, {})}


def test_load_settings_overlays_and_copies_defaults(tmp_path):
    path = _write(tmp_path, {"name": "x", "ratio": 2})
    loaded = load_settings(path, SCHEMA)
    assert loaded == {"name": "x", "limit": 3, "ratio": 2, "on": False, "items": [],
                      "map": {}}
    loaded["items"].append(1)
    assert SCHEMA["items"][1] == []


def test_load_settings_reports_every_problem_in_one_error(tmp_path):
    path = _write(tmp_path, {"limit": "5", "on": 1, "extra": True})
    with pytest.raises(SettingsError) as info:
        load_settings(path, SCHEMA)
    lines = str(info.value).splitlines()
    assert len(lines) == 4
    assert any("extra: unknown key" in line for line in lines)
    assert any("limit: expected int, got str" in line for line in lines)
    assert any("on: expected bool, got int" in line for line in lines)
    assert any("name: missing" in line for line in lines)


def test_bool_is_not_int_and_int_is_a_float(tmp_path):
    path = _write(tmp_path, {"name": "n", "limit": True})
    with pytest.raises(SettingsError):
        load_settings(path, SCHEMA)
    path = _write(tmp_path, {"name": "n", "ratio": 1})
    assert load_settings(path, SCHEMA)["ratio"] == 1


def test_missing_or_unreadable_file_warns_and_uses_defaults(tmp_path, caplog):
    schema = {"limit": (int, 3)}
    with caplog.at_level(logging.WARNING):
        assert load_settings(tmp_path / "none.json", schema) == {"limit": 3}
        assert load_settings(_write(tmp_path, "{not json"), schema) == {"limit": 3}
        assert load_settings(_write(tmp_path, [1, 2]), schema) == {"limit": 3}
    assert caplog.text.count("using defaults") == 3


def test_missing_file_with_a_required_key_is_an_error(tmp_path):
    with pytest.raises(SettingsError) as info:
        load_settings(tmp_path / "none.json", SCHEMA)
    assert "name: required" in str(info.value)


def test_bad_schema_is_a_programming_error():
    with pytest.raises(TypeError):
        load_settings("/nonexistent", {"x": object})
    with pytest.raises(TypeError):
        load_settings("/nonexistent", {"x": (int, 1, 2)})
    with pytest.raises(TypeError) as info:
        load_settings("/nonexistent", {"x": (int, "x")})
    assert "default 'x' is not a int" in str(info.value)
    with pytest.raises(TypeError):
        load_settings("/nonexistent", {"x": (int, True)})
