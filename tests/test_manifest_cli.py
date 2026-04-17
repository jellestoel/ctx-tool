"""Tests for manifest CLI subcommands (add/list/tag/untag/remove)."""
import argparse
from unittest.mock import patch

import pytest

from ctx import config, manifest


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


def test_add_files(app_config):
    root = app_config.project_root
    (root / "f1.py").touch()
    (root / "f2.py").touch()

    args = argparse.Namespace(
        files=[str(root / "f1.py"), str(root / "f2.py")],
        tags=["tag1"],
        no_ignore=True,
    )
    manifest.cmd_manifest_add(args, app_config)

    entries = manifest._read_manifest(app_config.manifest_path, root)
    assert len(entries) == 2
    assert entries[(root / "f1.py").resolve()] == {"tag1"}


def test_add_directory_recursive(app_config):
    root = app_config.project_root
    src = root / "src"
    src.mkdir()
    (src / "main.py").touch()
    (src / "utils.py").touch()

    args = argparse.Namespace(files=[str(src)], tags=["src"], no_ignore=True)
    manifest.cmd_manifest_add(args, app_config)

    entries = manifest._read_manifest(app_config.manifest_path, root)
    assert (src / "main.py").resolve() in entries
    assert (src / "utils.py").resolve() in entries


def test_add_glob_resolves_from_project_root(app_config):
    root = app_config.project_root
    (root / "t1.py").touch()
    (root / "t2.py").touch()
    (root / "other.txt").touch()

    args = argparse.Namespace(files=["*.py"], tags=None, no_ignore=True)
    manifest.cmd_manifest_add(args, app_config)

    entries = manifest._read_manifest(app_config.manifest_path, root)
    assert (root / "t1.py").resolve() in entries
    assert (root / "other.txt").resolve() not in entries


def test_tag_matches_by_glob(app_config):
    root = app_config.project_root
    p1 = (root / "f1.py").resolve()
    p2 = (root / "f2.txt").resolve()
    p1.touch()
    p2.touch()
    manifest._write_manifest(
        app_config.manifest_path, {p1: {"init"}, p2: {"init"}}, root
    )

    args = argparse.Namespace(files=["*.py"], tags=["python"], no_ignore=True)
    manifest.cmd_manifest_tag(args, app_config)

    entries = manifest._read_manifest(app_config.manifest_path, root)
    assert "python" in entries[p1]
    assert "python" not in entries[p2]


def test_untag_removes_matching_tags(app_config):
    root = app_config.project_root
    p1 = (root / "f.py").resolve()
    p1.touch()
    manifest._write_manifest(app_config.manifest_path, {p1: {"a", "b"}}, root)

    args = argparse.Namespace(files=[str(p1)], tags=["a"], no_ignore=True)
    manifest.cmd_manifest_untag(args, app_config)

    entries = manifest._read_manifest(app_config.manifest_path, root)
    assert entries[p1] == {"b"}


def test_remove_by_pattern(app_config):
    root = app_config.project_root
    p1 = (root / "a.py").resolve()
    p2 = (root / "b.txt").resolve()
    p1.touch()
    p2.touch()
    manifest._write_manifest(app_config.manifest_path, {p1: set(), p2: set()}, root)

    args = argparse.Namespace(files=["*.py"])
    manifest.cmd_manifest_remove(args, app_config)

    entries = manifest._read_manifest(app_config.manifest_path, root)
    assert p1 not in entries
    assert p2 in entries


def test_list_filters_by_tag(app_config, capsys):
    root = app_config.project_root
    p1 = (root / "a.py").resolve()
    p2 = (root / "b.py").resolve()
    p1.touch()
    p2.touch()
    manifest._write_manifest(
        app_config.manifest_path, {p1: {"keep"}, p2: {"other"}}, root
    )

    args = argparse.Namespace(tags=["keep"], untagged=False)
    manifest.cmd_manifest_list(args, app_config)
    out = capsys.readouterr().out
    assert "a.py" in out
    assert "b.py" not in out
