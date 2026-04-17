"""Tests for AST evaluation and hybrid query resolution."""
from pathlib import Path
from typing import Dict, List, NamedTuple, Set, Tuple

import pytest

from ctx import config, context, manifest, sets, utils
from ctx import query_parser
from ctx.config import AppConfig
from ctx.query_parser import All, And, Not, Or, PathTerm, Set as SetNode, Tag, Untagged


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_manifest_data(tmp_path) -> Dict[Path, Set[str]]:
    p = tmp_path / "project"
    return {
        (p / "src/app.py").resolve(): {"backend", "core", "python"},
        (p / "src/db.py").resolve(): {"backend", "db", "python"},
        (p / "static/style.css").resolve(): {"frontend", "css"},
        (p / "static/app.js").resolve(): {"frontend", "js"},
        (p / "README.md").resolve(): set(),
        (p / "tests/test_db.py").resolve(): {"tests", "db", "python"},
        (p / "docs/api.md").resolve(): {"docs"},
        (p / "a b/c.txt").resolve(): {"space"},
    }


# Sets are now defined as single query strings.
@pytest.fixture
def mock_set_definitions() -> Dict[str, str]:
    return {
        "backend": "tag:backend AND NOT tag:db",
        "frontend": "tag:frontend",
        "python_code": "tag:python",
        "all_but_tests": "* AND NOT tag:tests",
        "only_untagged": "untagged",
        "core_and_docs": "tag:core OR tag:docs",
        "tests_only": "tag:tests",
        "all_via_star": "*",
        "include_all_exc_py": "* AND NOT tag:python",
        "empty_inc_exc_star": "NOT *",
        "inc_js_exc_fe": "tag:js AND NOT tag:frontend",
        "spaced_files": "tag:space",
        config.DEFAULT_SET_NAME: config.DEFAULT_SET_QUERY,
        config.NONE_SET_NAME: config.NONE_SET_QUERY,
    }


@pytest.fixture
def mock_app_config(tmp_path, mock_manifest_data) -> AppConfig:
    project_root = tmp_path / "project"
    project_root.mkdir(exist_ok=True)
    ctx_dir = project_root / config.CTX_SUBDIR_NAME
    ctx_dir.mkdir()
    for pth in mock_manifest_data.keys():
        pth.parent.mkdir(parents=True, exist_ok=True)
        pth.touch()
    return AppConfig(
        project_root=project_root,
        ctx_dir=ctx_dir,
        manifest_path=ctx_dir / config.MANIFEST_FILENAME,
        sets_config_path=ctx_dir / config.CONTEXT_SETS_FILENAME,
        temp_buffer_path=ctx_dir / config.TEMP_BUFFER_FILENAME,
        debug_enabled=False,
    )


# ---------------------------------------------------------------------------
# Query parser
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "query_string, expected_ast",
    [
        ("tag:foo", Tag("foo")),
        ("foo", Tag("foo")),
        ("path:src/**/*.py", PathTerm("src/**/*.py")),
        ('path:"a b/c.txt"', PathTerm("a b/c.txt")),
        ("set:my_set", SetNode("my_set")),
        ("untagged", Untagged()),
        ("all", All()),
        ("*", All()),
        ("NOT foo", Not(Tag("foo"))),
        ("foo AND bar", And([Tag("bar"), Tag("foo")])),
        ("foo OR bar", Or([Tag("bar"), Tag("foo")])),
    ],
)
def test_parse_query_valid(query_string, expected_ast):
    assert query_parser.parse_query(query_string) == expected_ast


# ---------------------------------------------------------------------------
# AST evaluation
# ---------------------------------------------------------------------------

class FileEvalData(NamedTuple):
    abs_path: Path
    tags: Set[str]


@pytest.fixture
def sample_files(mock_app_config) -> Dict[str, FileEvalData]:
    root = mock_app_config.project_root
    return {
        "py_backend": FileEvalData((root / "src/app.py").resolve(),
                                    {"backend", "core", "python"}),
        "py_test": FileEvalData((root / "tests/test_db.py").resolve(),
                                 {"tests", "db", "python"}),
        "css_frontend": FileEvalData((root / "static/style.css").resolve(),
                                      {"frontend", "css"}),
        "readme": FileEvalData((root / "README.md").resolve(), set()),
        "spaced": FileEvalData((root / "a b/c.txt").resolve(), {"space"}),
    }


@pytest.fixture
def sample_memberships(mock_app_config) -> Dict[str, Set[Path]]:
    root = mock_app_config.project_root
    return {
        "backend": {(root / "src/app.py").resolve()},
        "frontend": {(root / "static/app.js").resolve(),
                      (root / "static/style.css").resolve()},
    }


@pytest.mark.parametrize(
    "ast_node, file_key, expected",
    [
        (Tag("python"), "py_backend", True),
        (Tag("python"), "css_frontend", False),
        (PathTerm("src/*.py"), "py_backend", True),
        (PathTerm("*.css"), "py_backend", False),
        (PathTerm("a b/c.txt"), "spaced", True),
        (SetNode("backend"), "py_backend", True),
        (SetNode("backend"), "py_test", False),
        (Untagged(), "readme", True),
        (All(), "py_backend", True),
        (Not(Tag("python")), "py_backend", False),
        (And([Tag("python"), Tag("backend")]), "py_backend", True),
        (Or([Tag("python"), Tag("css")]), "css_frontend", True),
    ],
)
def test_evaluate_query_ast(ast_node, file_key, expected,
                             sample_files, sample_memberships, mock_app_config):
    data = sample_files[file_key]
    assert (
        context.evaluate_query_ast(
            ast_node, data.abs_path, data.tags,
            sample_memberships, mock_app_config,
        )
        is expected
    )


# ---------------------------------------------------------------------------
# resolve_files_by_query (query string → paths)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "query_string, expected_relative_files",
    [
        ("python", ["src/app.py", "src/db.py", "tests/test_db.py"]),
        ("backend", ["src/app.py", "src/db.py"]),
        ("frontend", ["static/app.js", "static/style.css"]),
        ("tag_doesnt_exist", []),
        ("path:src/*.py", ["src/app.py", "src/db.py"]),
        # `*` does NOT cross `/`; use `**` for recursion.
        ("path:*.css", []),
        ("path:**/*.css", ["static/style.css"]),
        ('path:"a b/c.txt"', ["a b/c.txt"]),
        ("set:backend", ["src/app.py"]),
        ("set:frontend", ["static/app.js", "static/style.css"]),
        ("set:only_untagged", ["README.md"]),
        ("set:empty_inc_exc_star", []),
        ("set:spaced_files", ["a b/c.txt"]),
        ("set:_all_", [
            "a b/c.txt", "docs/api.md", "README.md",
            "src/app.py", "src/db.py",
            "static/app.js", "static/style.css", "tests/test_db.py",
        ]),
        ("all", [
            "a b/c.txt", "docs/api.md", "README.md",
            "src/app.py", "src/db.py",
            "static/app.js", "static/style.css", "tests/test_db.py",
        ]),
        ("untagged", ["README.md"]),
        ("NOT python", [
            "a b/c.txt", "docs/api.md", "README.md",
            "static/app.js", "static/style.css",
        ]),
        ("python AND backend", ["src/app.py", "src/db.py"]),
        ("python OR css", [
            "src/app.py", "src/db.py", "static/style.css", "tests/test_db.py",
        ]),
        # Multiple set references in one query.
        ("set:backend OR set:frontend", [
            "src/app.py", "static/app.js", "static/style.css",
        ]),
        ("set:_all_ AND NOT python", [
            "a b/c.txt", "docs/api.md", "README.md",
            "static/app.js", "static/style.css",
        ]),
    ],
)
def test_resolve_files_by_query(
    query_string, expected_relative_files,
    mock_app_config, mock_manifest_data, mock_set_definitions, monkeypatch,
):
    monkeypatch.setattr(manifest, "_read_manifest",
                        lambda p, r=None: mock_manifest_data)
    monkeypatch.setattr(sets, "_read_sets_config", lambda p: mock_set_definitions)

    resolved = context.resolve_files_by_query(mock_app_config, query_string)

    resolved_rel = sorted(
        utils.get_relative_path_for_display(p, mock_app_config.project_root)
        for p in resolved
    )
    expected = sorted(Path(f) for f in expected_relative_files)
    assert resolved_rel == expected


def test_resolve_query_undefined_set_is_reported(
    mock_app_config, mock_manifest_data, monkeypatch, capsys,
):
    monkeypatch.setattr(manifest, "_read_manifest",
                        lambda p, r=None: mock_manifest_data)
    monkeypatch.setattr(sets, "_read_sets_config", lambda p: {})
    resolved = context.resolve_files_by_query(mock_app_config,
                                               "set:does_not_exist")
    assert resolved == []
    assert "not defined" in capsys.readouterr().err


def test_resolve_query_invalid_syntax(mock_app_config, monkeypatch, capsys):
    monkeypatch.setattr(manifest, "_read_manifest", lambda p, r=None: {})
    monkeypatch.setattr(sets, "_read_sets_config", lambda p: {})
    resolved = context.resolve_files_by_query(mock_app_config,
                                               "tag:foo AND (unterminated")
    assert resolved == []
    assert "not a valid query" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# extract_set_names
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "query_string, expected",
    [
        ("tag:foo", set()),
        ("set:s1", {"s1"}),
        ("set:s1 OR tag:foo", {"s1"}),
        ("set:s1 AND set:s2", {"s1", "s2"}),
        ("(set:s1 OR set:s2) AND NOT set:s3", {"s1", "s2", "s3"}),
        ("path:foo", set()),
        ("all", set()),
        ("untagged", set()),
    ],
)
def test_extract_set_names(query_string, expected):
    ast = query_parser.parse_query(query_string)
    assert context.extract_set_names(ast) == expected
