"""Tests for the set CLI subcommands (define/list/remove)."""
import argparse

import pytest

from ctx import config, sets


@pytest.fixture
def app_config(tmp_path):
    project_root = tmp_path / "proj"
    project_root.mkdir()
    ctx_dir = project_root / config.CTX_SUBDIR_NAME
    ctx_dir.mkdir()
    return config.AppConfig(
        project_root=project_root,
        ctx_dir=ctx_dir,
        manifest_path=ctx_dir / config.MANIFEST_FILENAME,
        sets_config_path=ctx_dir / config.CONTEXT_SETS_FILENAME,
        temp_buffer_path=ctx_dir / config.TEMP_BUFFER_FILENAME,
        debug_enabled=False,
    )


def test_define_stores_query(app_config):
    args = argparse.Namespace(name="backend", query="tag:python AND NOT tag:tests")
    sets.cmd_set_define(args, app_config)

    defs = sets._read_sets_config(app_config.sets_config_path)
    assert defs["backend"] == "tag:python AND NOT tag:tests"


def test_define_rejects_invalid_query(app_config, capsys):
    args = argparse.Namespace(name="broken", query="(((foo")
    with pytest.raises(SystemExit):
        sets.cmd_set_define(args, app_config)
    assert "invalid query" in capsys.readouterr().err.lower()


def test_define_rejects_reserved_name(app_config, capsys):
    args = argparse.Namespace(name="_all_", query="*")
    with pytest.raises(SystemExit):
        sets.cmd_set_define(args, app_config)
    assert "reserved" in capsys.readouterr().err


def test_list_shows_defined_and_defaults(app_config, capsys):
    sets._write_sets_config(app_config.sets_config_path, {"foo": "tag:x"})
    sets.cmd_set_list(argparse.Namespace(), app_config)
    out = capsys.readouterr().out
    assert "foo\ttag:x" in out
    assert config.DEFAULT_SET_NAME in out


def test_remove(app_config):
    sets._write_sets_config(app_config.sets_config_path, {"doomed": "tag:x"})
    sets.cmd_set_remove(argparse.Namespace(name="doomed"), app_config)
    defs = sets._read_sets_config(app_config.sets_config_path)
    assert "doomed" not in defs


def test_remove_default_is_rejected(app_config):
    with pytest.raises(SystemExit):
        sets.cmd_set_remove(argparse.Namespace(name="_all_"), app_config)
