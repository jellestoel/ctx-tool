"""Tests for the new query-based sets module."""
import json

import pytest

from ctx import config, sets


@pytest.fixture
def sets_file(tmp_path):
    return tmp_path / "sets.json"


def test_read_empty_or_missing(sets_file):
    assert sets._read_sets_config(sets_file) == {}
    sets_file.touch()
    assert sets._read_sets_config(sets_file) == {}


def test_write_and_read_roundtrip(sets_file):
    definitions = {
        "backend": "tag:python AND NOT tag:tests",
        "frontend": "tag:js OR tag:css",
    }
    sets._write_sets_config(sets_file, definitions)

    read_back = sets._read_sets_config(sets_file)
    assert read_back["backend"] == "tag:python AND NOT tag:tests"
    assert read_back["frontend"] == "tag:js OR tag:css"
    # Defaults are always persisted.
    assert read_back[config.DEFAULT_SET_NAME] == config.DEFAULT_SET_QUERY
    assert read_back[config.NONE_SET_NAME] == config.NONE_SET_QUERY


def test_write_persists_json(sets_file):
    sets._write_sets_config(sets_file, {"x": "tag:foo"})
    data = json.loads(sets_file.read_text())
    assert data["x"] == {"query": "tag:foo"}
    assert data[config.DEFAULT_SET_NAME] == {"query": config.DEFAULT_SET_QUERY}


def test_ensure_defaults_idempotent(sets_file):
    sets.ensure_default_sets(sets_file)
    sets.ensure_default_sets(sets_file)
    defs = sets._read_sets_config(sets_file)
    assert defs[config.DEFAULT_SET_NAME] == config.DEFAULT_SET_QUERY
    assert defs[config.NONE_SET_NAME] == config.NONE_SET_QUERY


def test_tolerates_bare_string_values(sets_file):
    # Humans may hand-edit to `"name": "query"` instead of `{"query": "..."}`.
    sets_file.write_text(json.dumps({"shortcut": "tag:py"}), encoding="utf-8")
    assert sets._read_sets_config(sets_file) == {"shortcut": "tag:py"}


def test_invalid_json_is_reported(sets_file, capsys):
    sets_file.write_text("not valid json", encoding="utf-8")
    assert sets._read_sets_config(sets_file) == {}
    assert "could not parse" in capsys.readouterr().err
