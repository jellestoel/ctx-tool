"""Tests for buffer.build_buffer_content."""
from pathlib import Path

import pytest

from ctx import buffer, config
from ctx.config import AppConfig


@pytest.fixture
def app_config(tmp_path) -> AppConfig:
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


def test_build_buffer_content_basic(app_config):
    root = app_config.project_root
    f1 = root / "file1.txt"
    f2 = root / "subdir" / "file2.log"
    f2.parent.mkdir()
    f1.write_bytes(b"Content of file 1.")
    f2.write_bytes(b"Log line 1\nLog line 2")

    text, included, skipped = buffer.build_buffer_content(
        [f1.resolve(), f2.resolve()], app_config
    )
    assert included == 2
    assert skipped == 0
    assert "--- START: file1.txt [18 bytes] ---" in text
    assert "--- END: file1.txt ---" in text
    assert "--- START: subdir/file2.log [21 bytes] ---" in text


def test_missing_file_is_skipped(app_config, capsys):
    root = app_config.project_root
    f1 = root / "file1.txt"
    missing = root / "subdir" / "gone.py"
    f1.write_bytes(b"present")

    text, included, skipped = buffer.build_buffer_content(
        [f1.resolve(), missing.resolve()], app_config
    )
    assert included == 1
    assert skipped == 1
    assert "gone.py" not in text
    assert "Warning: skipping missing file" in capsys.readouterr().err


def test_unreadable_file_is_skipped(app_config, monkeypatch, capsys):
    root = app_config.project_root
    f1 = root / "file1.txt"
    locked = root / "locked.bin"
    f1.write_bytes(b"ok")
    locked.touch()

    orig_read_bytes = Path.read_bytes

    def fake_read_bytes(self):
        if self == locked.resolve():
            raise IOError("permission denied (mocked)")
        return orig_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", fake_read_bytes)

    text, included, skipped = buffer.build_buffer_content(
        [f1.resolve(), locked.resolve()], app_config
    )
    assert included == 1
    assert skipped == 1
    assert "locked.bin" not in text
    assert "Warning: error reading" in capsys.readouterr().err


def test_empty_list(app_config):
    text, included, skipped = buffer.build_buffer_content([], app_config)
    assert text == ""
    assert included == 0
    assert skipped == 0
