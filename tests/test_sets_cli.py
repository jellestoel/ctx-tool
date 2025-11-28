import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch
import argparse
from ctx import sets, config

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

def test_cmd_set_define(app_config, capsys):
    """Test defining a set."""
    # Setup args matching cli.py structure
    # cli.py: --include (dest=include), --exclude (dest=exclude)
    args = argparse.Namespace(
        name="backend",
        include="+python",
        exclude="-tests"
    )
    
    # This might fail if sets.py expects include_specs/exclude_spec
    try:
        sets.cmd_set_define(args, app_config)
    except AttributeError as e:
        pytest.fail(f"sets.py has wrong arg names: {e}")
    
    # Verify it was written
    definitions = sets._read_sets_config(app_config.sets_config_path)
    assert "backend" in definitions
    inc, exc = definitions["backend"]
    assert "+ python" in inc # Canonical form
    assert "- tests" in exc

def test_cmd_set_list(app_config, capsys):
    """Test listing sets."""
    # Create a set manually
    sets._write_sets_config(app_config.sets_config_path, {
        "frontend": ("+ js", "")
    })
    
    args = argparse.Namespace()
    sets.cmd_set_list(args, app_config)
    
    captured = capsys.readouterr()
    assert "frontend" in captured.out
    assert "+ js" in captured.out
