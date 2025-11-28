import pytest
from pathlib import Path
from typing import List, Set, Dict
from unittest.mock import MagicMock

from ctx import context, config, utils
from ctx.config import AppConfig

# --- Fixtures ---

@pytest.fixture
def hybrid_app_config(tmp_path) -> AppConfig:
    project_root = tmp_path / "proj"
    project_root.mkdir()
    ctx_dir = project_root / config.CTX_SUBDIR_NAME
    ctx_dir.mkdir()
    
    # Create some sample files
    (project_root / "src").mkdir()
    (project_root / "src/main.py").write_text("main")
    (project_root / "src/utils.py").write_text("utils")
    (project_root / "tests").mkdir()
    (project_root / "tests/test_main.py").write_text("test")
    (project_root / "README.md").write_text("readme")
    (project_root / "ignore.me").write_text("ignore")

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

# --- Tests ---

def test_resolve_hybrid_inputs_explicit_files(hybrid_app_config):
    """Test resolving explicit file paths."""
    root = hybrid_app_config.project_root
    inputs = [str(root / "src/main.py"), "README.md"] # Mix absolute and relative
    
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, inputs)
    
    expected = [
        (root / "README.md").resolve(),
        (root / "src/main.py").resolve(),
    ]
    assert sorted(resolved) == sorted(expected)

def test_resolve_hybrid_inputs_globs(hybrid_app_config):
    """Test resolving glob patterns."""
    root = hybrid_app_config.project_root
    inputs = ["src/*.py"]
    
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, inputs)
    
    expected = [
        (root / "src/main.py").resolve(),
        (root / "src/utils.py").resolve(),
    ]
    assert sorted(resolved) == sorted(expected)

def test_resolve_hybrid_inputs_recursive_glob(hybrid_app_config):
    """Test resolving recursive glob patterns."""
    root = hybrid_app_config.project_root
    inputs = ["**/*.py"]
    
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, inputs)
    
    expected = [
        (root / "src/main.py").resolve(),
        (root / "src/utils.py").resolve(),
        (root / "tests/test_main.py").resolve(),
    ]
    assert sorted(resolved) == sorted(expected)

def test_resolve_hybrid_inputs_query(hybrid_app_config, mock_manifest_data, monkeypatch):
    """Test resolving scope queries."""
    # Mock manifest reading
    monkeypatch.setattr(context.manifest, "_read_manifest", lambda p, r=None: mock_manifest_data)
    # Mock set reading (empty)
    monkeypatch.setattr(context.sets, "_read_sets_config", lambda p: {})
    
    inputs = ["tag:app"]
    
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, inputs)
    
    expected = [
        (hybrid_app_config.project_root / "src/main.py").resolve(),
    ]
    assert resolved == expected

def test_resolve_hybrid_inputs_mixed(hybrid_app_config, mock_manifest_data, monkeypatch):
    """Test mixing files, globs, and queries."""
    monkeypatch.setattr(context.manifest, "_read_manifest", lambda p, r=None: mock_manifest_data)
    monkeypatch.setattr(context.sets, "_read_sets_config", lambda p: {})
    
    root = hybrid_app_config.project_root
    # src/main.py (via file), tests/test_main.py (via glob), README.md (via tag)
    inputs = [
        str(root / "src/main.py"),
        "tests/*.py",
        "tag:docs"
    ]
    
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, inputs)
    
    expected = [
        (root / "README.md").resolve(),
        (root / "src/main.py").resolve(),
        (root / "tests/test_main.py").resolve(),
    ]
    assert sorted(resolved) == sorted(expected)

def test_resolve_hybrid_inputs_excludes(hybrid_app_config):
    """Test global exclude patterns."""
    root = hybrid_app_config.project_root
    inputs = ["**/*.py"]
    excludes = ["tests/*"]
    
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, inputs, exclude_patterns=excludes)
    
    expected = [
        (root / "src/main.py").resolve(),
        (root / "src/utils.py").resolve(),
    ]
    # tests/test_main.py should be excluded
    assert sorted(resolved) == sorted(expected)

def test_resolve_hybrid_inputs_non_existent(hybrid_app_config, capsys):
    """Test handling of non-existent files."""
    inputs = ["ghost.py"]
    
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, inputs)
    
    assert resolved == []
    # Should print a warning (if not handled silently by glob check falling through to query)
    # Actually, if it's not a file and not a glob match, it's treated as a query.
    # "ghost.py" as a query looks for tag "ghost.py" which doesn't exist.
    # So it returns empty list.

def test_resolve_hybrid_inputs_directory(hybrid_app_config):
    """Test resolving a directory path recursively."""
    root = hybrid_app_config.project_root
    # Create a subdirectory with files
    subdir = root / "subdir"
    subdir.mkdir()
    (subdir / "sub1.py").write_text("sub1")
    (subdir / "sub2.txt").write_text("sub2")
    
    inputs = ["subdir"]
    
    resolved = context.resolve_hybrid_inputs(hybrid_app_config, inputs)
    
    expected = [
        (subdir / "sub1.py").resolve(),
        (subdir / "sub2.txt").resolve(),
    ]
    assert sorted(resolved) == sorted(expected)
