"""Tests for resolve_hybrid_inputs."""
from pathlib import Path
from typing import Dict, Set

import pytest

from ctx import context, config
from ctx.config import AppConfig


@pytest.fixture
def hybrid_app_config(tmp_path) -> AppConfig:
    project_root = tmp_path / "proj"
    project_root.mkdir()
    ctx_dir = project_root / config.CTX_SUBDIR_NAME
    ctx_dir.mkdir()

    (project_root / "src").mkdir()
    (project_root / "src/main.py").write_text("main")
    (project_root / "src/utils.py").write_text("utils")
    (project_root / "tests").mkdir()
    (project_root / "tests/test_main.py").write_text("test")
    (project_root / "README.md").write_text("readme")

    return AppConfig(
        project_root=project_root,
        ctx_dir=ctx_dir,
        manifest_path=ctx_dir / config.MANIFEST_FILENAME,
        sets_config_path=ctx_dir / config.CONTEXT_SETS_FILENAME,
        temp_buffer_path=ctx_dir / config.TEMP_BUFFER_FILENAME,
        debug_enabled=False,
    )


@pytest.fixture
def mock_manifest_data(hybrid_app_config) -> Dict[Path, Set[str]]:
    root = hybrid_app_config.project_root
    return {
        (root / "src/main.py").resolve(): {"python", "app"},
        (root / "src/utils.py").resolve(): {"python", "utils"},
        (root / "tests/test_main.py").resolve(): {"python", "tests"},
        (root / "README.md").resolve(): {"docs"},
    }


def test_explicit_files(hybrid_app_config):
    root = hybrid_app_config.project_root
    inputs = [str(root / "src/main.py"), "README.md"]
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, inputs)
    assert resolved == [
        (root / "src/main.py").resolve(),
        (root / "README.md").resolve(),
    ]


def test_input_order_preserved(hybrid_app_config):
    """Files must appear in the order they were listed on the CLI."""
    root = hybrid_app_config.project_root
    inputs = ["README.md", "src/utils.py", "src/main.py"]
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, inputs)
    assert resolved == [
        (root / "README.md").resolve(),
        (root / "src/utils.py").resolve(),
        (root / "src/main.py").resolve(),
    ]


def test_dedupe_keeps_first_occurrence(hybrid_app_config):
    root = hybrid_app_config.project_root
    # src/main.py shows up explicitly and via the glob — must appear once, in
    # the first position.
    inputs = ["src/main.py", "src/*.py"]
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, inputs)
    assert resolved[0] == (root / "src/main.py").resolve()
    assert resolved.count((root / "src/main.py").resolve()) == 1
    assert (root / "src/utils.py").resolve() in resolved


def test_globs_resolve_from_project_root(hybrid_app_config):
    root = hybrid_app_config.project_root
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, ["src/*.py"])
    assert set(resolved) == {
        (root / "src/main.py").resolve(),
        (root / "src/utils.py").resolve(),
    }


def test_recursive_glob(hybrid_app_config):
    root = hybrid_app_config.project_root
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, ["**/*.py"])
    assert set(resolved) == {
        (root / "src/main.py").resolve(),
        (root / "src/utils.py").resolve(),
        (root / "tests/test_main.py").resolve(),
    }


def test_query_input(hybrid_app_config, mock_manifest_data, monkeypatch):
    monkeypatch.setattr(context.manifest, "_read_manifest",
                        lambda p, r=None: mock_manifest_data)
    monkeypatch.setattr(context.sets, "_read_sets_config", lambda p: {})
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, ["tag:app"])
    assert resolved == [(hybrid_app_config.project_root / "src/main.py").resolve()]


def test_mixed_inputs(hybrid_app_config, mock_manifest_data, monkeypatch):
    monkeypatch.setattr(context.manifest, "_read_manifest",
                        lambda p, r=None: mock_manifest_data)
    monkeypatch.setattr(context.sets, "_read_sets_config", lambda p: {})

    root = hybrid_app_config.project_root
    inputs = [str(root / "src/main.py"), "tests/*.py", "tag:docs"]
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, inputs)
    assert resolved == [
        (root / "src/main.py").resolve(),
        (root / "tests/test_main.py").resolve(),
        (root / "README.md").resolve(),
    ]


def test_excludes(hybrid_app_config):
    root = hybrid_app_config.project_root
    resolved = context.resolve_hybrid_inputs(
        hybrid_app_config, ["**/*.py"], exclude_patterns=["tests/*"]
    )
    assert set(resolved) == {
        (root / "src/main.py").resolve(),
        (root / "src/utils.py").resolve(),
    }


def test_non_existent_treated_as_empty_query(hybrid_app_config):
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, ["ghost.py"])
    assert resolved == []
