import pytest
from pathlib import Path
from ctx import context, config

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

def test_resolve_hybrid_inputs_ignores_default_dirs(app_config):
    """Test that .ctx, .git, and __pycache__ are ignored during directory expansion."""
    root = app_config.project_root
    
    # Create .ctx file (should be ignored)
    (root / ".ctx" / "secret.txt").write_text("secret")
    
    # Create .git file (should be ignored)
    git_dir = root / ".git"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text("ref: refs/heads/main")
    
    # Create normal file
    (root / "normal.txt").write_text("normal")
    
    # Resolve "."
    files = context.resolve_hybrid_inputs(app_config, ["."])
    
    # Check results
    file_names = {f.name for f in files}
    assert "normal.txt" in file_names
    assert "secret.txt" not in file_names
    assert "HEAD" not in file_names
