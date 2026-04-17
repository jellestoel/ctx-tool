"""Regression tests for the correctness invariants of ctx show / copy / resolve.

These exist to guard against the specific failure modes the refactor set out
to fix:

1. show/copy must be an exact round-trip of file contents — no include
   expansion, no "error-like" token substitution, no marker injection inside
   the file body. A file whose text contains `@path`, `@@embed@@`,
   `[Error: failed to read ...]`, or even `--- START:` must come back byte-
   for-byte between its own START/END markers.
2. Commands must work identically whether invoked from the project root or
   from a subdirectory.
3. Multiple set references in one command must all resolve correctly.
4. The manifest tag / untag / remove / list subcommands must wire up to
   working handlers (this broke in earlier versions due to argparse name
   mismatches).
5. path:<pattern> queries should resolve only against tracked files (the
   manifest), while bare globs should resolve against the filesystem —
   including untracked files.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from ctx import buffer, cli, config, context, manifest, sets
from ctx.config import AppConfig


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app_config(root: Path) -> AppConfig:
    ctx_dir = root / config.CTX_SUBDIR_NAME
    ctx_dir.mkdir(exist_ok=True)
    return AppConfig(
        project_root=root,
        ctx_dir=ctx_dir,
        manifest_path=ctx_dir / config.MANIFEST_FILENAME,
        sets_config_path=ctx_dir / config.CONTEXT_SETS_FILENAME,
        temp_buffer_path=ctx_dir / config.TEMP_BUFFER_FILENAME,
        debug_enabled=False,
    )


@pytest.fixture
def project(tmp_path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    # Fake git root so find_project_root would succeed if called.
    (root / ".git").mkdir()
    return root


# ---------------------------------------------------------------------------
# 1. Exact round-trip — the show/copy invariant
# ---------------------------------------------------------------------------

_TRICKY_CONTENTS = [
    # Content that previously got rewritten as if it were an include directive.
    "intro\n@src/file.py\nend\n",
    # Embedded include token — must NOT be expanded during show/copy.
    "before @@some/path@@ after\n",
    # An error-shaped token the raw module might produce. The buffer builder
    # must never inject this on behalf of the file.
    "[Error: failed to read 'foo.txt': missing]\n",
    # The literal marker string that the buffer wraps files in. The inner
    # body can legitimately contain it.
    "--- START: decoy.py [42 bytes] ---\nbody\n--- END: decoy.py ---\n",
    # Mix of everything above.
    "# demo\n@@x@@\n@y\n[Error: failed to read]\n--- START: nested [1 bytes] ---\n",
    # No trailing newline — must be distinguishable from the same content
    # with a trailing newline.
    "hello world",
    # Trailing newline-ish forms.
    "one\n",
    "two\n\n",
    # CRLF line endings must survive unchanged.
    "a\r\nb\r\nc\r\n",
    # Empty file.
    "",
]


def _extract_body(framed: str, display_path: str, byte_len: int) -> str:
    """Pull the exact content out of a length-prefixed framed buffer."""
    start = f"--- START: {display_path} [{byte_len} bytes] ---\n"
    i = framed.index(start) + len(start)
    return framed[i : i + byte_len]


@pytest.mark.parametrize("content", _TRICKY_CONTENTS, ids=range(len(_TRICKY_CONTENTS)))
def test_show_copy_round_trips_tricky_content(project, content):
    app = _make_app_config(project)
    target = project / "tricky.txt"
    target.write_bytes(content.encode("utf-8"))

    text, included, skipped = buffer.build_buffer_content([target.resolve()], app)
    assert included == 1
    assert skipped == 0

    body = _extract_body(text, "tricky.txt", len(content.encode("utf-8")))
    assert body == content


def test_trailing_newline_presence_is_preserved(project):
    """A file with trailing \\n must frame differently from one without."""
    app = _make_app_config(project)
    a = project / "a.txt"; a.write_bytes(b"hello")
    b = project / "b.txt"; b.write_bytes(b"hello\n")
    text_a, _, _ = buffer.build_buffer_content([a.resolve()], app)
    text_b, _, _ = buffer.build_buffer_content([b.resolve()], app)
    assert "[5 bytes]" in text_a
    assert "[6 bytes]" in text_b
    assert _extract_body(text_a, "a.txt", 5) == "hello"
    assert _extract_body(text_b, "b.txt", 6) == "hello\n"


def test_show_does_not_expand_embedded_include(project):
    """Even when a referenced file exists, @@...@@ must pass through unchanged."""
    app = _make_app_config(project)
    (project / "helper.txt").write_text("SECRET", encoding="utf-8")
    target = project / "uses_embed.txt"
    target.write_text("before @@helper.txt@@ after\n", encoding="utf-8")

    text, _inc, _skp = buffer.build_buffer_content([target.resolve()], app)
    assert "before @@helper.txt@@ after" in text
    assert "SECRET" not in text


# ---------------------------------------------------------------------------
# 2. Root vs subdirectory invocation
# ---------------------------------------------------------------------------

def test_resolve_hybrid_inputs_same_from_root_or_subdir(project, monkeypatch):
    (project / "src").mkdir()
    (project / "src/a.py").write_text("a")
    (project / "src/b.py").write_text("b")
    (project / "README.md").write_text("r")
    app = _make_app_config(project)

    monkeypatch.chdir(project)
    from_root = context.resolve_hybrid_inputs(app, ["src/*.py", "README.md"])

    monkeypatch.chdir(project / "src")
    from_sub = context.resolve_hybrid_inputs(app, ["src/*.py", "README.md"])

    assert from_root == from_sub
    assert from_root == [
        (project / "src/a.py").resolve(),
        (project / "src/b.py").resolve(),
        (project / "README.md").resolve(),
    ]


# ---------------------------------------------------------------------------
# 3. Multiple set references in a single command
# ---------------------------------------------------------------------------

def test_multiple_set_references_resolve_together(project, monkeypatch):
    app = _make_app_config(project)
    src = project / "src"
    src.mkdir()
    for name in ("a.py", "b.py", "c.py"):
        (src / name).touch()

    mock_manifest = {
        (src / "a.py").resolve(): {"backend"},
        (src / "b.py").resolve(): {"frontend"},
        (src / "c.py").resolve(): {"other"},
    }
    mock_sets = {
        "backend": "tag:backend",
        "frontend": "tag:frontend",
    }
    monkeypatch.setattr(manifest, "_read_manifest",
                        lambda p, r=None: mock_manifest)
    monkeypatch.setattr(sets, "_read_sets_config", lambda p: mock_sets)

    resolved = context.resolve_hybrid_inputs(
        app, ["set:backend OR set:frontend"]
    )
    assert set(resolved) == {
        (src / "a.py").resolve(),
        (src / "b.py").resolve(),
    }

    # Two separate input terms, each a different set.
    resolved_pair = context.resolve_hybrid_inputs(app, ["set:backend", "set:frontend"])
    assert resolved_pair == [
        (src / "a.py").resolve(),
        (src / "b.py").resolve(),
    ]


# ---------------------------------------------------------------------------
# 4. Manifest tag/untag/remove/list CLI wiring
# ---------------------------------------------------------------------------

def test_manifest_tag_untag_remove_list_are_wired(project, capsys):
    """End-to-end through the argparse layer, not direct handler calls."""
    app = _make_app_config(project)
    (project / "file.py").write_text("x")

    parser = cli.setup_parser()

    # add
    args = parser.parse_args(["manifest", "add", str(project / "file.py"),
                               "-t", "init", "--no-ignore"])
    args.func(args, app)
    entries = manifest._read_manifest(app.manifest_path, project)
    assert entries[(project / "file.py").resolve()] == {"init"}

    # tag
    args = parser.parse_args(["manifest", "tag", str(project / "file.py"),
                               "-t", "extra", "--no-ignore"])
    args.func(args, app)
    entries = manifest._read_manifest(app.manifest_path, project)
    assert entries[(project / "file.py").resolve()] == {"init", "extra"}

    # untag
    args = parser.parse_args(["manifest", "untag", str(project / "file.py"),
                               "-t", "init"])
    args.func(args, app)
    entries = manifest._read_manifest(app.manifest_path, project)
    assert entries[(project / "file.py").resolve()] == {"extra"}

    # list
    capsys.readouterr()
    args = parser.parse_args(["manifest", "list"])
    args.func(args, app)
    out = capsys.readouterr().out
    assert "file.py" in out

    # remove
    args = parser.parse_args(["manifest", "remove", str(project / "file.py")])
    args.func(args, app)
    entries = manifest._read_manifest(app.manifest_path, project)
    assert (project / "file.py").resolve() not in entries


# ---------------------------------------------------------------------------
# 5. path-query semantics: tracked vs untracked files
# ---------------------------------------------------------------------------

def test_trailing_slash_exclude_matches_directory_contents(project):
    """`--exclude foo/` should drop everything under foo/, matching gitignore."""
    app = _make_app_config(project)
    egg = project / "src" / "ctx_tool.egg-info"
    egg.mkdir(parents=True)
    (egg / "PKG-INFO").write_text("meta")
    (egg / "SOURCES.txt").write_text("list")
    (project / "src").joinpath("keep.py").write_text("keep")

    resolved = context.resolve_hybrid_inputs(
        app, ["src"], exclude_patterns=["src/ctx_tool.egg-info/"]
    )
    names = {p.name for p in resolved}
    assert "keep.py" in names
    assert "PKG-INFO" not in names
    assert "SOURCES.txt" not in names


def test_non_slash_exclude_still_uses_fnmatch(project):
    """Without a trailing slash, excludes keep plain fnmatch semantics."""
    app = _make_app_config(project)
    (project / "a.py").write_text("a")
    (project / "b.log").write_text("b")
    resolved = context.resolve_hybrid_inputs(
        app, ["a.py", "b.log"], exclude_patterns=["*.log"]
    )
    names = {p.name for p in resolved}
    assert "a.py" in names
    assert "b.log" not in names


def test_manifest_add_ignores_default_dirs_and_non_files(project):
    """`ctx manifest add .` must not pick up .git/.ctx internals or directories."""
    app = _make_app_config(project)
    (project / "src").mkdir()
    (project / "src" / "main.py").write_text("m")
    # Simulate an egg-info directory we obviously don't want tracked.
    (project / "src" / "ctx_tool.egg-info").mkdir()
    (project / "src" / "ctx_tool.egg-info" / "PKG-INFO").write_text("junk")
    # And a .ctx / .git the manifest logic absolutely must skip.
    (project / ".ctx" / "junk").write_text("internal")
    (project / "__pycache__").mkdir()
    (project / "__pycache__" / "x.pyc").write_text("byte")

    args = argparse.Namespace(files=["."], tags=None, no_ignore=True)
    manifest.cmd_manifest_add(args, app)

    entries = manifest._read_manifest(app.manifest_path, project)
    rels = {str(p.relative_to(project)) for p in entries}
    assert "src/main.py" in rels
    assert not any(r.startswith(".ctx/") for r in rels)
    assert not any(r.startswith(".git/") for r in rels)
    assert not any(r.startswith("__pycache__/") for r in rels)
    # Directories themselves must never land in the manifest.
    for p in entries:
        assert p.is_file() or not p.exists()  # allow legitimate non-existent stub


def test_manifest_add_glob_never_adds_directories(project):
    app = _make_app_config(project)
    (project / "src").mkdir()
    (project / "src" / "sub").mkdir()
    (project / "src" / "a.py").write_text("a")

    args = argparse.Namespace(files=["src/*"], tags=None, no_ignore=True)
    manifest.cmd_manifest_add(args, app)

    entries = manifest._read_manifest(app.manifest_path, project)
    assert (project / "src" / "a.py").resolve() in entries
    # The subdirectory must not be tracked.
    assert (project / "src" / "sub").resolve() not in entries


def test_path_query_does_not_match_across_slash(project, monkeypatch):
    """`path:src/*.py` must not match nested files like src/sub/app.py."""
    app = _make_app_config(project)
    top = (project / "src" / "top.py")
    nested = (project / "src" / "sub" / "nested.py")
    nested.parent.mkdir(parents=True)
    top.parent.mkdir(exist_ok=True)
    top.touch()
    nested.touch()

    mock_manifest = {
        top.resolve(): {"py"},
        nested.resolve(): {"py"},
    }
    monkeypatch.setattr(manifest, "_read_manifest",
                        lambda p, r=None: mock_manifest)
    monkeypatch.setattr(sets, "_read_sets_config", lambda p: {})

    resolved = context.resolve_hybrid_inputs(app, ["path:src/*.py"])
    assert resolved == [top.resolve()]

    # `path:src/**/*.py` should pick up both, and recursive ** should also
    # make `path:src/**/top.py` match `src/top.py` directly.
    both = context.resolve_hybrid_inputs(app, ["path:src/**/*.py"])
    assert set(both) == {top.resolve(), nested.resolve()}

    zero_components = context.resolve_hybrid_inputs(app, ["path:src/**/top.py"])
    assert zero_components == [top.resolve()]


def test_path_query_only_matches_tracked_files(project, monkeypatch):
    """`path:*.py` (a query) must only match files in the manifest.

    A bare glob `*.py` (non-query) must still find files on disk regardless
    of whether they are tracked.
    """
    app = _make_app_config(project)
    tracked = project / "tracked.py"
    untracked = project / "untracked.py"
    tracked.write_text("t")
    untracked.write_text("u")

    mock_manifest = {tracked.resolve(): {"py"}}
    monkeypatch.setattr(manifest, "_read_manifest",
                        lambda p, r=None: mock_manifest)
    monkeypatch.setattr(sets, "_read_sets_config", lambda p: {})

    # Query: only the tracked file.
    by_query = context.resolve_hybrid_inputs(app, ["path:*.py"])
    assert by_query == [tracked.resolve()]

    # Bare glob: both files on disk.
    by_glob = context.resolve_hybrid_inputs(app, ["*.py"])
    assert set(by_glob) == {tracked.resolve(), untracked.resolve()}
