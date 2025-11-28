import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch
import argparse
from ctx import manifest, config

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

def test_cmd_manifest_add_files(app_config, capsys):
    """Test adding explicit files to manifest."""
    root = app_config.project_root
    (root / "file1.py").touch()
    (root / "file2.py").touch()
    
    args = argparse.Namespace(
        files=[str(root / "file1.py"), str(root / "file2.py")],
        tags=["tag1"],
        no_ignore=False,
        pattern=None # Legacy arg
    )
    
    manifest.cmd_manifest_add(args, app_config)
    
    entries = manifest._read_manifest(app_config.manifest_path, root)
    assert len(entries) == 2
    assert (root / "file1.py").resolve() in entries
    assert entries[(root / "file1.py").resolve()] == {"tag1"}

def test_cmd_manifest_add_directory(app_config, capsys):
    """Test adding directory recursively."""
    root = app_config.project_root
    src = root / "src"
    src.mkdir()
    (src / "main.py").touch()
    (src / "utils.py").touch()
    
    args = argparse.Namespace(
        files=[str(src)],
        tags=["src"],
        no_ignore=False,
        pattern=None
    )
    
    manifest.cmd_manifest_add(args, app_config)
    
    entries = manifest._read_manifest(app_config.manifest_path, root)
    assert len(entries) == 2
    assert (src / "main.py").resolve() in entries
    assert (src / "utils.py").resolve() in entries

def test_cmd_manifest_add_glob(app_config, capsys):
    """Test adding files via glob pattern."""
    root = app_config.project_root
    (root / "test1.py").touch()
    (root / "test2.py").touch()
    (root / "other.txt").touch()
    
    # Glob must be relative to CWD for glob.glob to work as expected in the test env
    # We need to change CWD or use absolute path glob if supported?
    # cmd_manifest_add uses glob.glob(item, recursive=True, root_dir=Path.cwd())
    # So we should patch Path.cwd or run from root.
    
    with patch("pathlib.Path.cwd", return_value=root):
        args = argparse.Namespace(
            files=["*.py"],
            tags=["tests"],
            no_ignore=False,
            pattern=None
        )
        
        manifest.cmd_manifest_add(args, app_config)
    
    entries = manifest._read_manifest(app_config.manifest_path, root)
    assert len(entries) == 2
    assert (root / "test1.py").resolve() in entries
    assert (root / "other.txt").resolve() not in entries

def test_cmd_manifest_tag_glob(app_config, capsys):
    """Test tagging existing files via glob."""
    root = app_config.project_root
    p1 = (root / "f1.py").resolve()
    p2 = (root / "f2.txt").resolve()
    p1.touch()
    p2.touch()
    
    # Setup initial manifest
    manifest._write_manifest(app_config.manifest_path, {
        p1: {"init"},
        p2: {"init"}
    }, root)
    
    with patch("pathlib.Path.cwd", return_value=root):
        args = argparse.Namespace(
            files_or_patterns=["*.py"],
            tags_to_add=["python"],
            no_ignore=False
        )
        
        manifest.cmd_manifest_tag(args, app_config)
        
    entries = manifest._read_manifest(app_config.manifest_path, root)
    assert "python" in entries[p1]
    assert "python" not in entries[p2]
