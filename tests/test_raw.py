import argparse
from pathlib import Path

from ctx import raw


def test_expand_patterns_to_files_exclude(tmp_path: Path):
    # Create a small tree:
    #   include_a.txt
    #   ignore.log
    #   sub/keep.py
    #   sub/ignore.tmp
    (tmp_path / "include_a.txt").write_text("a\n", encoding="utf-8")
    (tmp_path / "ignore.log").write_text("x\n", encoding="utf-8")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "keep.py").write_text("print('ok')\n", encoding="utf-8")
    (sub / "ignore.tmp").write_text("tmp\n", encoding="utf-8")

    pattern = str(tmp_path / "**" / "*")
    files = raw.expand_patterns_to_files(
        [pattern],
        exclude_patterns=[
            str(tmp_path / "*.log"),
            str(tmp_path / "sub" / "*.tmp"),
        ],
    )

    # Only the non-excluded files should remain
    expected = {
        str(tmp_path / "include_a.txt"),
        str(tmp_path / "sub" / "keep.py"),
    }
    assert set(files) == expected


def test_cmd_raw_show_uses_exclude(monkeypatch, tmp_path: Path, capsys):
    # Use a tiny fake project root with two files; one should be excluded.
    f_keep = tmp_path / "keep.txt"
    f_drop = tmp_path / "drop.md"
    f_keep.write_text("keep\n", encoding="utf-8")
    f_drop.write_text("drop\n", encoding="utf-8")

    # Patch expand_patterns_to_files to see it receives exclude patterns,
    # and to control which files are returned.
    called = {}

    def fake_expand(patterns, exclude_patterns=None):
        called["patterns"] = list(patterns)
        called["exclude_patterns"] = list(exclude_patterns or [])
        # Respect the exclude semantics: only keep the non-excluded file
        return [str(f_keep)]

    monkeypatch.setattr(raw, "expand_patterns_to_files", fake_expand)

    # Patch build_context_buffer so we don't depend on other modules.
    def fake_build_context_buffer(files):
        # Return the joined file list so we can assert easily.
        return "\n".join(files) + "\n"

    monkeypatch.setattr("ctx.buffer.build_context_buffer", fake_build_context_buffer)

    args = argparse.Namespace(
        files_or_patterns=["**/*"],
        exclude_patterns=["*.md"],
        prefix_prompt=None,
    )

    # AppConfig is not used by cmd_raw_show directly, so None is fine here.
    raw.cmd_raw_show(args, app_config=None)  # type: ignore[arg-type]
    out = capsys.readouterr().out

    # Ensure exclude patterns were passed through to the helper
    assert called["exclude_patterns"] == ["*.md"]
    # Ensure only the kept file appears in the rendered buffer content
    assert str(f_keep) in out
    assert str(f_drop) not in out
