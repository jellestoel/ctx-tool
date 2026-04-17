import io
import sys
import argparse
from pathlib import Path

import pytest

from ctx import raw, config


def make_app_config(tmp_path: Path) -> config.AppConfig:
    ctx_dir = tmp_path / ".ctx"
    ctx_dir.mkdir(exist_ok=True)
    return config.AppConfig(
        project_root=tmp_path,
        ctx_dir=ctx_dir,
        manifest_path=ctx_dir / config.MANIFEST_FILENAME,
        sets_config_path=ctx_dir / config.CONTEXT_SETS_FILENAME,
        temp_buffer_path=ctx_dir / config.TEMP_BUFFER_FILENAME,
        debug_enabled=False,
    )


def test_whole_file_include(tmp_path: Path, capsys):
    app = make_app_config(tmp_path)
    f = tmp_path / "a.txt"
    f.write_text("hello\nworld\n", encoding="utf-8")
    tpl = "@a.txt\n"
    args = argparse.Namespace(allow_outside_root=False, no_include_markers=False)
    out = raw.expand_inline_includes(tpl, args, app)
    assert "--- START: a.txt ---" in out
    assert "hello\nworld\n" in out
    assert "--- END: a.txt ---" in out


def test_slice_include(tmp_path: Path):
    app = make_app_config(tmp_path)
    f = tmp_path / "b.txt"
    f.write_text("1\n2\n3\n4\n5\n", encoding="utf-8")
    tpl = "@b.txt#L2-L4\n"
    args = argparse.Namespace(allow_outside_root=False, no_include_markers=False)
    out = raw.expand_inline_includes(tpl, args, app)
    assert "(L2-4)" in out
    # Only lines 2..4
    assert "2\n3\n4\n" in out
    assert "1\n" not in out and "5\n" not in out


def test_escape_does_not_expand(tmp_path: Path):
    app = make_app_config(tmp_path)
    (tmp_path / "a.txt").write_text("x\n", encoding="utf-8")
    tpl = "@@a.txt\n"
    args = argparse.Namespace(allow_outside_root=False, no_include_markers=False)
    out = raw.expand_inline_includes(tpl, args, app)
    # `@@a.txt` is not a well-formed @@...@@ embedded include (no closing) and
    # is not a valid @include line either — it must be preserved verbatim.
    assert out == "@@a.txt\n"
    assert "--- START:" not in out


def test_outside_root_refused(tmp_path: Path, capsys):
    app = make_app_config(tmp_path)
    other = tmp_path.parent / (tmp_path.name + "_other")
    other.mkdir(exist_ok=True)
    ext = other / "ext.txt"
    ext.write_text("outer\n", encoding="utf-8")
    tpl = f"@{ext}\n"
    args = argparse.Namespace(allow_outside_root=False, no_include_markers=False)
    out = raw.expand_inline_includes(tpl, args, app)
    # Line remains unchanged when outside root
    assert out.strip() == str(tpl).strip()


def test_cmd_raw_expand_stdin(tmp_path: Path, monkeypatch, capsys):
    app = make_app_config(tmp_path)
    f = tmp_path / "a.txt"
    f.write_text("A\nB\n", encoding="utf-8")
    tpl = "@a.txt\n"
    # Simulate stdin content for no-arg expand
    monkeypatch.setattr(sys, "stdin", io.StringIO(tpl))
    args = argparse.Namespace(
        template_file=None,
        allow_outside_root=False,
        no_include_markers=False,
        run_git_diff=False,
        no_command_markers=False,
        output_file=None,
        copy_to_clipboard=False,
    )
    raw.cmd_raw_expand(args, app)
    out = capsys.readouterr().out
    assert "--- START: a.txt ---" in out
    assert "A\nB\n" in out


def test_indentation_preserved(tmp_path: Path):
    app = make_app_config(tmp_path)
    (tmp_path / "c.txt").write_text("x\ny\n", encoding="utf-8")
    tpl = "  @c.txt\n"  # two-space indent
    args = argparse.Namespace(allow_outside_root=False, no_include_markers=False)
    out = raw.expand_inline_includes(tpl, args, app)
    # Each included line should start with two spaces
    lines = [ln for ln in out.splitlines() if ln and not ln.startswith("--- ")]
    assert all(ln.startswith("  ") for ln in lines)
