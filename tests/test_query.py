# tests/test_query.py
import pytest
from pathlib import Path
from typing import Dict, Set, List, Tuple

# Import modules under test and helpers
from ctx import context, manifest, sets, config, query_parser
from ctx.config import AppConfig

# --- Reuse Fixtures and Mock Data from test_context ---
# (Alternatively, move these fixtures to a common conftest.py)

@pytest.fixture
def mock_manifest_data(tmp_path) -> Dict[Path, Set[str]]:
    """Mock manifest data (abs_path -> tags)."""
    p = tmp_path / "project"
    # Ensure base dir exists if tests need it, though mocks might bypass file reads
    p.mkdir(parents=True, exist_ok=True)
    return {
        (p / "src/app.py").resolve(): {"backend", "core", "python"},
        (p / "src/db.py").resolve(): {"backend", "db", "python"},
        (p / "static/style.css").resolve(): {"frontend", "css"},
        (p / "static/app.js").resolve(): {"frontend", "js"},
        (p / "README.md").resolve(): set(), # Untagged
        (p / "tests/test_db.py").resolve(): {"tests", "db", "python"},
        (p / "docs/api.md").resolve(): {"docs"},
    }

# Mock set definitions (name -> (inc_spec, exc_spec)) - Canonicalized!
MOCK_SET_DEFINITIONS = {
    "backend": ("+ backend", "- db"),        # src/app.py
    "frontend": ("+ frontend", ""),          # static/style.css, static/app.js
    "python_code": ("+ python", ""),         # src/app.py, src/db.py, tests/test_db.py
    "all_but_tests": ("+*", "- tests"),      # All except tests/test_db.py
    "only_untagged": ("+", ""),              # README.md
    "core_and_docs": ("+ core docs", ""),    # src/app.py, docs/api.md
    "tests_only": ("+ tests", ""),           # tests/test_db.py
    "all_via_star": ("+*", ""),              # Everything
    "include_all_exc_py": ("+*", "- python"), # css, js, README, api.md
    "empty_inc_exc_star": ("", "-*"),        # Nothing
    "inc_js_exc_fe": ("+ js", "- frontend"), # Nothing
    config.DEFAULT_SET_NAME: ("+*", ""),
    config.NONE_SET_NAME: ("", "-*"),
}


@pytest.fixture
def mock_app_config(tmp_path, mock_manifest_data: Dict[Path, Set[str]]) -> AppConfig:
    """Fixture providing mock AppConfig and ensuring mock files exist."""
    project_root = tmp_path / "project"
    project_root.mkdir(exist_ok=True)
    ctx_dir = project_root / config.CTX_SUBDIR_NAME
    ctx_dir.mkdir()

    # Ensure mock files exist physically for path operations if needed
    for pth in mock_manifest_data.keys():
        pth.parent.mkdir(parents=True, exist_ok=True)
        pth.touch()

    return AppConfig(
        project_root=project_root,
        ctx_dir=ctx_dir,
        manifest_path=ctx_dir / config.MANIFEST_FILENAME,
        sets_config_path=ctx_dir / config.CONTEXT_SETS_FILENAME,
        temp_buffer_path=ctx_dir / config.TEMP_BUFFER_FILENAME,
        debug_enabled=False, # Keep false for less noise, set True for debugging tests
    )

# --- Test Cases for resolve_files_by_query ---

@pytest.mark.parametrize(
    "query_string, expected_files",
    [
        # --- Basic Terminals ---
        ("tag:python", ["src/app.py", "src/db.py", "tests/test_db.py"]),
        ("t:python", ["src/app.py", "src/db.py", "tests/test_db.py"]), # Alias
        ("python", ["src/app.py", "src/db.py", "tests/test_db.py"]),   # Implicit tag
        ("frontend", ["static/app.js", "static/style.css"]),
        ("tag:db", ["src/db.py", "tests/test_db.py"]),
        ("path:src/app.py", ["src/app.py"]),
        ("p:src/app.py", ["src/app.py"]), # Alias
        ("path:src/*.py", ["src/app.py", "src/db.py"]),
        ("p:**/*.py", ["src/app.py", "src/db.py", "tests/test_db.py"]), # Recursive glob
        ("p:*.md", ["README.md", "docs/api.md"]), # Glob at top level
        ("set:backend", ["src/app.py"]), # Uses definition: +backend -db
        ("s:backend", ["src/app.py"]),   # Alias
        ("set:frontend", ["static/app.js", "static/style.css"]),
        ("set:all_but_tests", ["docs/api.md", "README.md", "src/app.py", "src/db.py", "static/app.js", "static/style.css"]),
        ("untagged", ["README.md"]),
        ("is:untagged", ["README.md"]), # Alias
        ("all", ["docs/api.md", "README.md", "src/app.py", "src/db.py", "static/app.js", "static/style.css", "tests/test_db.py"]),
        ("*", ["docs/api.md", "README.md", "src/app.py", "src/db.py", "static/app.js", "static/style.css", "tests/test_db.py"]), # Alias

        # --- Logical Operators ---
        ("tag:python AND tag:backend", ["src/app.py", "src/db.py"]),
        ("python and backend", ["src/app.py", "src/db.py"]), # Implicit tags, case-insensitive operator
        ("python AND NOT tag:db", ["src/app.py"]),
        ("python and not db", ["src/app.py"]), # Implicit tags
        ("tag:python OR tag:css", ["src/app.py", "src/db.py", "static/style.css", "tests/test_db.py"]),
        ("python or css", ["src/app.py", "src/db.py", "static/style.css", "tests/test_db.py"]), # Implicit tags
        ("NOT tag:python", ["docs/api.md", "README.md", "static/app.js", "static/style.css"]), # All non-python
        ("not python", ["docs/api.md", "README.md", "static/app.js", "static/style.css"]),

        # --- Parentheses and Precedence ---
        ("tag:python AND (tag:core OR tag:db)", ["src/app.py", "src/db.py", "tests/test_db.py"]), # Python files that are core OR db
        ("tag:python AND (tag:core OR tag:db)", ["src/app.py", "src/db.py", "tests/test_db.py"]), # Python files that are core OR db
        ("(tag:python AND tag:core) OR tag:db", ["src/app.py", "src/db.py", "tests/test_db.py"]), # (Python+Core) OR (Any DB)
        ("NOT (tag:python OR tag:css)", ["docs/api.md", "README.md", "static/app.js"]), # Neither python nor css
        ("not (python or css)", ["docs/api.md", "README.md", "static/app.js"]),

        # --- Complex Combinations ---
        ("(set:backend OR path:**/*.css) AND NOT untagged", ["src/app.py", "static/style.css"]), # (backend set OR css files) but not the untagged readme
        ("tag:python AND path:src/* AND NOT tag:core", ["src/db.py"]), # python in src/ but not core tagged
        ("set:all_via_star AND NOT (set:frontend OR set:tests_only OR untagged)", ["docs/api.md", "src/app.py", "src/db.py"]), # All except frontend, tests, and untagged

        # --- Non-matching / Empty Results ---
        ("tag:nonexistent", []),
        ("python AND css", []),
        ("set:empty_inc_exc_star", []),
        ("set:inc_js_exc_fe", []), # js files are always frontend in this data

        # --- Case Sensitivity ---
        ("tag:Python", []), # Tags are case-sensitive
        ("TAG:python", ["src/app.py", "src/db.py", "tests/test_db.py"]), # Keywords case-insensitive
        ("PATH:src/*.py", ["src/app.py", "src/db.py"]), # Keywords case-insensitive
        # Path matching case sensitivity depends on OS/filesystem, pathlib usually reflects this.
        # Assuming case-sensitive for tests:
        ("path:Src/*.py", []),
        ("SET:backend", ["src/app.py"]), # Keywords case-insensitive
        ("set:Backend", []), # Set names are case-sensitive
    ],
    ids=[
        # Basic
        "tag", "tag_alias", "implicit_tag", "implicit_frontend", "tag_db",
        "path_exact", "path_alias", "path_glob", "path_rec_glob", "path_glob_root",
        "set", "set_alias", "set_frontend", "set_all_but_tests",
        "untagged", "untagged_alias",
        "all", "all_alias",
        # Operators
        "and_tags", "and_implicit_tags", "and_not_tag", "and_not_implicit",
        "or_tags", "or_implicit", "not_tag", "not_implicit",
        # Parentheses
        "and_or_group", "and_or_group_implicit", "and_or_mixed_prec", "not_or_group", "not_or_group_implicit",
        # Complex
        "complex_set_path_not", "complex_tag_path_not", "complex_all_not_sets",
        # Empty
        "nonexistent_tag", "no_match_and", "empty_set", "empty_set_logic",
        # Case Sensitivity
        "case_tag_value", "case_tag_keyword", "case_path_keyword",
        "case_path_value", "case_set_keyword", "case_set_value",
    ]
)
def test_resolve_files_by_query(
    query_string: str,
    expected_files: List[str],
    mock_app_config: AppConfig,
    mock_manifest_data: Dict[Path, Set[str]],
    monkeypatch
):
    """Tests context.resolve_files_by_query with various query strings."""

    # --- Setup Mocking ---
    # Mock manifest reading
    monkeypatch.setattr(manifest, "_read_manifest", lambda path, proj_root=None: mock_manifest_data)
    # Mock set definition reading
    monkeypatch.setattr(sets, "_read_sets_config", lambda path: MOCK_SET_DEFINITIONS)
    # Mock the filter logic helper used *internally* by set resolution within resolve_files_by_query
    # This ensures we test the query evaluation logic, not the older filter logic itself again.
    # We patch the *original* location where it's defined and imported from.
    # Note: If _apply_filter_logic moves, this patch target needs updating.
    monkeypatch.setattr(context, "_apply_filter_logic", context._apply_filter_logic, raising=False) # Patch the actual function
    monkeypatch.setattr(sets, "ensure_default_sets", lambda path: None) # Prevent default set writing attempts


    # --- Execute ---
    resolved_paths = context.resolve_files_by_query(
        mock_app_config,
        query_string
    )

    # --- Assert ---
    # Convert expected relative paths to absolute paths based on mock project root
    expected_abs_paths = sorted([
        (mock_app_config.project_root / f).resolve() for f in expected_files
    ])

    # Sort resolved paths for consistent comparison
    resolved_paths_sorted = sorted(resolved_paths)

    # Debug print for easier failure analysis
    print(f"\nQuery: '{query_string}'")
    print(f"Expected Rel: {sorted(expected_files)}")
    print(f"Expected Abs: {[str(p) for p in expected_abs_paths]}")
    print(f"Resolved Abs: {[str(p) for p in resolved_paths_sorted]}")

    assert resolved_paths_sorted == expected_abs_paths

# --- Tests for Error Handling in Query Resolution ---

def test_resolve_files_by_query_invalid_syntax(mock_app_config, monkeypatch, capsys):
    """Test query resolution with invalid syntax."""
    # Mock dependencies even though parsing fails early
    monkeypatch.setattr(manifest, "_read_manifest", lambda path, proj_root=None: {})
    monkeypatch.setattr(sets, "_read_sets_config", lambda path: {})
    monkeypatch.setattr(sets, "ensure_default_sets", lambda path: None)

    query = "tag:foo AND (unterminated group"
    resolved_paths = context.resolve_files_by_query(mock_app_config, query)


    assert resolved_paths == []
    captured = capsys.readouterr()
    assert "Error parsing query" in captured.err
    # assert "Invalid query syntax near" in captured.err

def test_resolve_files_by_query_undefined_set(mock_app_config, mock_manifest_data, monkeypatch, capsys):
    """Test query resolution when referencing an undefined set."""
     # Mock dependencies
    monkeypatch.setattr(manifest, "_read_manifest", lambda path, proj_root=None: mock_manifest_data)
    # Return definitions *without* the undefined set
    monkeypatch.setattr(sets, "_read_sets_config", lambda path: MOCK_SET_DEFINITIONS)
    monkeypatch.setattr(sets, "ensure_default_sets", lambda path: None)

    query = "set:this_set_does_not_exist"
    resolved_paths = context.resolve_files_by_query(mock_app_config, query)

    assert resolved_paths == []
    captured = capsys.readouterr()
    assert "Error: Set 'this_set_does_not_exist' used in query scope is not defined." in captured.err
