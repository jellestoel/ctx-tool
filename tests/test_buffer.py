# tests/test_buffer.py
import pytest
from pathlib import Path
from typing import List

from ctx import buffer, config, utils
from ctx.config import AppConfig

@pytest.fixture
def buffer_app_config(tmp_path) -> AppConfig:
    """Basic AppConfig fixture for buffer tests."""
    project_root = tmp_path / "proj"
    project_root.mkdir()
    ctx_dir = project_root / config.CTX_SUBDIR_NAME
    ctx_dir.mkdir()
    return AppConfig(
        project_root=project_root,
        ctx_dir=ctx_dir,
        manifest_path=ctx_dir / config.MANIFEST_FILENAME,
        sets_config_path=ctx_dir / config.CONTEXT_SETS_FILENAME,
        temp_buffer_path=ctx_dir / config.TEMP_BUFFER_FILENAME,
        debug_enabled=False,
    )

def test_build_buffer_content_basic(buffer_app_config: AppConfig):
    """Test building buffer with a couple of valid files."""
    root = buffer_app_config.project_root
    file1 = root / "file1.txt"
    file2 = root / "subdir" / "file2.log"
    file2.parent.mkdir()

    file1.write_text("Content of file 1.")
    file2.write_text("Log line 1\nLog line 2")

    file_list = [file1.resolve(), file2.resolve()] # Absolute paths

    content, included, skipped = buffer.build_buffer_content(file_list, buffer_app_config)

    assert included == 2
    assert skipped == 0
    expected_content = (
        "--- START: file1.txt ---\n"
        "Content of file 1.\n"
        "--- END: file1.txt ---\n"
        "\n"
        "--- START: subdir/file2.log ---\n"
        "Log line 1\nLog line 2\n"
        "--- END: subdir/file2.log ---\n"
        "" # Trailing newline from join potentially, or empty string from list
    ).strip() # Use strip to ignore exact trailing newline mismatches
    assert content.strip() == expected_content

def test_build_buffer_content_missing_file(buffer_app_config: AppConfig, capsys):
    """Test skipping a file that doesn't exist."""
    root = buffer_app_config.project_root
    file1 = root / "file1.txt"
    missing_file = root / "subdir" / "gone.py" # Does not exist
    file1.write_text("File one exists.")

    file_list = [file1.resolve(), missing_file.resolve()]

    content, included, skipped = buffer.build_buffer_content(file_list, buffer_app_config)

    assert included == 1
    assert skipped == 1
    assert "Content of file 1." not in content # Check content is only from file1
    assert "--- START: file1.txt ---" in content
    assert "--- START: subdir/gone.py ---" not in content # Check missing file header not included

    captured = capsys.readouterr()
    assert "Warning: Skipping missing file" in captured.err
    assert "subdir/gone.py" in captured.err

def test_build_buffer_content_unreadable_file(buffer_app_config: AppConfig, monkeypatch, capsys):
    """Test skipping a file that raises IOError on read."""
    root = buffer_app_config.project_root
    file1 = root / "file1.txt"
    unreadable_file = root / "locked.bin"

    file1.write_text("Readable content.")
    unreadable_file.touch() # File exists

    # Mock Path.read_text to raise an error for the specific file
    original_read_text = Path.read_text
    def mock_read_text(self, encoding='utf-8', errors=None):
        if self == unreadable_file.resolve():
            raise IOError("Permission denied (mocked)")
        # Call original for other files
        # Need to bind original_read_text method correctly
        return original_read_text(self, encoding=encoding, errors=errors)

    monkeypatch.setattr(Path, "read_text", mock_read_text)

    file_list = [file1.resolve(), unreadable_file.resolve()]
    content, included, skipped = buffer.build_buffer_content(file_list, buffer_app_config)

    assert included == 1
    assert skipped == 1
    assert "Readable content." in content
    assert "--- START: file1.txt ---" in content
    assert "--- START: locked.bin ---" not in content # Should not be included

    captured = capsys.readouterr()
    assert "Warning: Error reading file" in captured.err
    assert "locked.bin" in captured.err
    assert "Permission denied (mocked)" in captured.err

def test_build_buffer_empty_list(buffer_app_config: AppConfig):
    """Test building buffer with an empty file list."""
    content, included, skipped = buffer.build_buffer_content([], buffer_app_config)
    assert content == ""
    assert included == 0
    assert skipped == 0
