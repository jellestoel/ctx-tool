# tests/test_context.py
import pytest
from pathlib import Path
from typing import Dict, Set, Optional, List, NamedTuple, Tuple #


# Import modules under test and helpers
from ctx import context, manifest, sets, config, utils
from ctx import query_parser # <-- Import the new parser module
from ctx.config import AppConfig
from ctx.query_parser import Tag, PathTerm, Set as SetNode, Untagged, All, And, Or, Not # <-- Import AST Nodes


# --- Mock Data Setup ---

# Mock manifest data (abs_path -> tags)
# Use tmp_path fixture to create realistic absolute paths
@pytest.fixture
def mock_manifest_data(tmp_path) -> Dict[Path, Set[str]]:
    p = tmp_path / "project"
    #p.mkdir() # Ensure project dir exists if needed elsewhere, mock_app_config handles it
    return {
        (p / "src/app.py").resolve(): {"backend", "core", "python"},
        (p / "src/db.py").resolve(): {"backend", "db", "python"},
        (p / "static/style.css").resolve(): {"frontend", "css"},
        (p / "static/app.js").resolve(): {"frontend", "js"},
        (p / "README.md").resolve(): set(), # Untagged
        (p / "tests/test_db.py").resolve(): {"tests", "db", "python"},
        (p / "docs/api.md").resolve(): {"docs"},
        (p / "a b/c.txt").resolve(): {"space"}, # File with space in path
    }

# Mock set definitions (name -> (inc_spec, exc_spec))
# Using MOCK_SET_DEFINITIONS fixture for consistency
@pytest.fixture
def mock_set_definitions() -> Dict[str, Tuple[str, str]]:
    return {
        "backend": ("+ backend", "- db"),        # backend code except db.py
        "frontend": ("+ frontend", ""),          # all frontend
        "python_code": ("+ python", ""),         # all python
        "all_but_tests": ("+*", "- tests"),      # everything except tests
        "only_untagged": ("+", ""),              # only README.md
        "core_and_docs": ("+ core docs", ""),    # app.py and api.md
        "tests_only": ("+ tests", ""),           # test_db.py
        "all_via_star": ("+*", ""),              # Everything
        "include_all_exc_py": ("+*", "- python"), # css, js, README, api.md, a b/c.txt
        "empty_inc_exc_star": ("", "-*"),        # Nothing
        "inc_js_exc_fe": ("+ js", "- frontend"), # Nothing (js is always frontend here)
        "spaced_files": ("+ space", ""),         # a b/c.txt
        # Add defaults for completeness, though get_set_definition will use _read which ensures defaults
        config.DEFAULT_SET_NAME: ("+*", ""),
        config.NONE_SET_NAME: ("", "-*"),
    }


# Fixture to provide a mock AppConfig pointing to temporary files/dirs
@pytest.fixture
def mock_app_config(tmp_path, mock_manifest_data: Dict[Path, Set[str]]) -> AppConfig:
    project_root = tmp_path / "project" # Same root as mock_manifest_data uses
    project_root.mkdir(exist_ok=True)
    ctx_dir = project_root / config.CTX_SUBDIR_NAME
    ctx_dir.mkdir()

    # Ensure files from mock_manifest_data actually exist for consistency
    for pth in mock_manifest_data.keys():
        pth.parent.mkdir(parents=True, exist_ok=True)
        pth.touch()

    return AppConfig(
        project_root=project_root,
        ctx_dir=ctx_dir,
        manifest_path=ctx_dir / config.MANIFEST_FILENAME,
        sets_config_path=ctx_dir / config.CONTEXT_SETS_FILENAME,
        temp_buffer_path=ctx_dir / config.TEMP_BUFFER_FILENAME,
        debug_enabled=False, # Set to True to see debug prints during test runs
    )

# --- Existing tests for resolve_context_files (OLD LOGIC) ---
# Consider removing these if resolve_context_files is fully deprecated/removed

@pytest.mark.parametrize(
    "set_name, include_spec_param, exclude_spec_param, expected_files",
    [
        # --- Named Set Tests ---
        # We can re-enable some set tests now
        ("backend", None, None, ["src/app.py"]), # backend tag, but exclude db tag
        ("frontend", None, None, ["static/app.js", "static/style.css"]),
        ("python_code", None, None, ["src/app.py", "src/db.py", "tests/test_db.py"]), # All python
        ("all_but_tests", None, None, ["a b/c.txt", "docs/api.md", "README.md", "src/app.py", "src/db.py", "static/app.js", "static/style.css"]), # Only tests/test_db.py excluded by '- tests'
        ("only_untagged", None, None, ["README.md"]),
        ("non_existent_set", None, None, []),

        # --- Ad-hoc Filter Tests (Now use include_spec_param) ---
        (None, ["+ python"], None, ["src/app.py", "src/db.py", "tests/test_db.py"]), # Note: Now takes list
        (None, ["+ python db"], None, ["src/app.py", "src/db.py", "tests/test_db.py"]), # Python OR db tagged files
        (None, ["+ python"], "- db", ["src/app.py"]), # Python files WITHOUT db tag
        (None, ["+ frontend"], "- css", ["static/app.js"]),
        (None, ["+*"], "- python", ["a b/c.txt", "docs/api.md", "README.md", "static/app.js", "static/style.css"]), # All non-python
        (None, ["+*"], "-*", []),
        (None, ["+"], None, ["README.md"]),
        (None, ["+"], "- docs", ["README.md"]),
        (None, ["+ tag_doesnt_exist"], None, []),
        (None, ["+*"], "- tag_doesnt_exist", ["a b/c.txt", "docs/api.md", "README.md", "src/app.py", "src/db.py", "static/app.js", "static/style.css", "tests/test_db.py"]),
    ],
    ids=[ # Update IDs if needed
        "set_backend", "set_frontend", "set_python", "set_all_but_tests",
        "set_untagged", "set_non_existent",
        "filter_python", "filter_py_or_db", "filter_py_not_db", "filter_fe_not_css",
        "filter_all_not_py", "filter_inc_all_exc_all", "filter_untagged",
        "filter_untagged_exc_docs", "filter_inc_bad_tag", "filter_all_exc_bad_tag",
    ]
)
def test_resolve_context_files_parametrized_old( # Renamed to avoid potential conflicts if kept
    set_name: Optional[str],
    include_spec_param: Optional[List[str]], # Updated type to list
    exclude_spec_param: Optional[str],
    expected_files: List[str],
    mock_app_config: AppConfig,
    mock_manifest_data: Dict[Path, Set[str]],
    mock_set_definitions: Dict[str, Tuple[str, str]], # Use fixture
    monkeypatch
):
    """Tests the main file resolution logic with various set names and filters."""

    # --- Setup Mocking ---
    monkeypatch.setattr(manifest, "_read_manifest", lambda path, proj_root=None: mock_manifest_data)
    monkeypatch.setattr(sets, "_read_sets_config", lambda path: mock_set_definitions)
    monkeypatch.setattr(sets, "ensure_default_sets", lambda path: None)

    # --- Execute ---
    resolved_paths = context.resolve_context_files(
        mock_app_config,
        set_name=set_name,
        include_specs=include_spec_param, # Pass the list directly
        exclude_spec=exclude_spec_param
    )

    # --- Assert ---
    expected_abs_paths = sorted([
        (mock_app_config.project_root / f).resolve() for f in expected_files
    ])

    assert resolved_paths == expected_abs_paths

def test_resolve_context_files_multiple_includes_old( # Renamed
    mock_app_config: AppConfig,
    mock_manifest_data: Dict[Path, Set[str]],
    mock_set_definitions: Dict[str, Tuple[str, str]], # Use fixture
    monkeypatch
):
    """Tests resolving files using multiple --include flags (OR logic)."""
    # --- Setup Mocking ---
    monkeypatch.setattr(manifest, "_read_manifest", lambda path, proj_root=None: mock_manifest_data)
    monkeypatch.setattr(sets, "_read_sets_config", lambda path: mock_set_definitions)
    monkeypatch.setattr(sets, "ensure_default_sets", lambda path: None)

    # --- Define Test Case ---
    test_include_specs = ["+ python", "+ css"]
    test_exclude_spec = "- db"
    expected_files = ["src/app.py", "static/style.css"]

    # --- Execute ---
    resolved_paths = context.resolve_context_files(
        mock_app_config,
        set_name=None,
        include_specs=test_include_specs,
        exclude_spec=test_exclude_spec
    )

    # --- Assert ---
    expected_abs_paths = sorted([
        (mock_app_config.project_root / f).resolve() for f in expected_files
    ])
    assert resolved_paths == expected_abs_paths

def test_resolve_context_files_multi_include_no_exclude_old( # Renamed
    mock_app_config: AppConfig,
    mock_manifest_data: Dict[Path, Set[str]],
    mock_set_definitions: Dict[str, Tuple[str, str]], # Use fixture
    monkeypatch
):
    """Tests multiple includes without an exclude rule."""
    # --- Setup Mocking ---
    monkeypatch.setattr(manifest, "_read_manifest", lambda path, proj_root=None: mock_manifest_data)
    monkeypatch.setattr(sets, "_read_sets_config", lambda path: mock_set_definitions)
    monkeypatch.setattr(sets, "ensure_default_sets", lambda path: None)

    # --- Define Test Case ---
    test_include_specs = ["+ core", "+ docs"]
    test_exclude_spec = None
    expected_files = ["docs/api.md", "src/app.py"]

    # --- Execute ---
    resolved_paths = context.resolve_context_files(
        mock_app_config,
        set_name=None,
        include_specs=test_include_specs,
        exclude_spec=test_exclude_spec
    )

    # --- Assert ---
    expected_abs_paths = sorted([
        (mock_app_config.project_root / f).resolve() for f in expected_files
    ])
    assert resolved_paths == expected_abs_paths


# ============================================================================
# === NEW TESTS FOR QUERY PARSING AND EVALUATION (Scope Query Logic) ===
# ============================================================================

# --- Tests for query_parser.parse_query ---

@pytest.mark.parametrize(
    "query_string, expected_ast",
    [
        # Basic terms (CHECKED - path_quoted, untagged, all fixed below)
        ("tag:foo", Tag("foo")),
        ("foo", Tag("foo")),
        ("path:src/**/*.py", PathTerm("src/**/*.py")),
        ('path:"a b/c.txt"', PathTerm("a b/c.txt")), # Should pass now
        ("set:my_set", SetNode("my_set")),
        ("untagged", Untagged()), # FIXED Expected
        ("all", All()),       # FIXED Expected
        ("*", All()),         # FIXED Expected (already passing)
        # Operators (CHECKED - binary ops fixed below)
        ("NOT foo", Not(Tag("foo"))),
        ("foo AND bar", And([Tag("bar"), Tag("foo")])), # FIXED Expected (sorted operands)
        ("foo OR bar", Or([Tag("bar"), Tag("foo")])),   # FIXED Expected (sorted operands)
        ("foo and bar", And([Tag("bar"), Tag("foo")])), # FIXED Expected (sorted operands)

        # --- REMOVED Implicit AND tests ---
        # ("foo bar", And([Tag("bar"), Tag("foo")])),
        # ("foo set:my_set", And([SetNode("my_set"), Tag("foo")])),

        # Precedence & Parentheses (CHECKED - fixed below)
        ("NOT foo OR bar", Or([Tag("bar"), Not(Tag("foo"))])), # FIXED Expected (sorted)
        ("foo AND bar OR baz", Or([Tag("baz"), And([Tag("bar"), Tag("foo")])])), # FIXED Expected (sorted)
        ("foo OR bar AND baz", Or([Tag("foo"), And([Tag("baz"), Tag("bar")])])), # FIXED Expected (sorted)
        ("(foo OR bar) AND baz", And([Tag("baz"), Or([Tag("bar"), Tag("foo")])])), # FIXED Expected (sorted)
        ("NOT (foo OR bar)", Not(Or([Tag("bar"), Tag("foo")]))), # FIXED Expected (sorted)

        # Complex mix (CHECKED - fixed below)
        ("(tag:py OR path:*.js) AND NOT set:legacy OR untagged",
         Or([             # Operands of top-level OR sorted
             Untagged(),
             And([         # Operands of AND sorted
                 Not(SetNode("legacy")),
                 Or([PathTerm("*.js"), Tag("py")]) # Operands of inner OR sorted
             ])
         ])),
         # Explicit AND with NOT (CHECKED - fixed below)
         ("python AND NOT tests", And([Tag("python"), Not(Tag("tests"))])), # Sorted
         ("NOT tests AND python", And([Tag("python"), Not(Tag("tests"))])), # Sorted

    ],
    ids=[ # Update IDs reflect changes
        "tag", "bare", "path", "path_quoted", "set", "untagged", "all", "star",
        "not", "and", "or", "and_lower",
        # Removed implicit_and IDs
        "prec_not_or", "prec_and_or", "prec_or_and", "parens_or_and", "parens_not",
        "complex",
        "explicit_and_not", "not_explicit_and" # Renamed
    ]
)
def test_parse_query_valid(query_string, expected_ast):
    """Tests parsing valid query strings into ASTs."""
    # Note: AST node equality relies on their __eq__ implementation
    # Add __repr__ to AST nodes for better failure messages if not present
    parsed_ast = query_parser.parse_query(query_string)
    assert parsed_ast == expected_ast
    # Optional: Check string representation if defined
    # assert str(parsed_ast) == str(expected_ast)

@pytest.mark.parametrize(
    "invalid_query",
    [
        "", " ", "(foo", "foo)", "foo AND", "OR foo", "foo OR AND bar", "NOT", "AND", "OR",
        "path:", "tag:", "set:", ":foo", "()", "foo NOT bar",
        "foo bar", # Now invalid
        "tag1 tag2", # Now invalid
    ],
    ids=[
        "empty", "whitespace", "unbalanced_open", "unbalanced_close",
        "trailing_op", "leading_or", "adjacent_ops",
        "not_alone", "and_alone", "or_alone",
        "path_no_val", "tag_no_val", "set_no_val",
        "missing_type", "empty_parens", "misplaced_not",
        "implicit_and", # Added
        "implicit_and_tags", # Added
    ]
)
def test_parse_query_invalid(invalid_query):
    """Tests that parsing invalid query strings raises ValueError."""
    with pytest.raises(ValueError):
        query_parser.parse_query(invalid_query)

# --- Helper Fixture for AST Evaluation Tests ---

class FileEvalData(NamedTuple):
    """Structure to hold data for evaluating a file against an AST."""
    abs_path: Path
    tags: Set[str]
    # Add other relevant file attributes if needed later

@pytest.fixture
def sample_file_data(mock_app_config: AppConfig) -> Dict[str, FileEvalData]:
    """Provides sample file data for evaluation tests."""
    root = mock_app_config.project_root
    return {
        "py_backend": FileEvalData(
            abs_path=(root / "src/app.py").resolve(),
            tags={"backend", "core", "python"}
        ),
        "py_test": FileEvalData(
            abs_path=(root / "tests/test_db.py").resolve(),
            tags={"tests", "db", "python"}
        ),
        "css_frontend": FileEvalData(
            abs_path=(root / "static/style.css").resolve(),
            tags={"frontend", "css"}
        ),
        "readme_untagged": FileEvalData(
            abs_path=(root / "README.md").resolve(),
            tags=set()
        ),
         "space_path": FileEvalData(
            abs_path=(root / "a b/c.txt").resolve(),
            tags={"space"}
        ),
    }

@pytest.fixture
def sample_set_memberships(mock_app_config: AppConfig) -> Dict[str, Set[Path]]:
    """Provides mock precalculated set memberships."""
    root = mock_app_config.project_root
    # These memberships should reflect the MOCK_SET_DEFINITIONS logic applied to MOCK_MANIFEST_DATA
    return {
        "backend": {(root / "src/app.py").resolve()}, # Excludes db.py based on definition "- db"
        "frontend": {(root / "static/app.js").resolve(), (root / "static/style.css").resolve()},
        "python_code": {
            (root / "src/app.py").resolve(),
            (root / "src/db.py").resolve(),
            (root / "tests/test_db.py").resolve()
        },
        "all_but_tests": {
             (root / "src/app.py").resolve(), (root / "src/db.py").resolve(),
             (root / "static/style.css").resolve(), (root / "static/app.js").resolve(),
             (root / "README.md").resolve(), (root / "docs/api.md").resolve(),
             (root / "a b/c.txt").resolve()
        },
        "only_untagged": {(root / "README.md").resolve()},
        "spaced_files": {(root / "a b/c.txt").resolve()},
         # Add _all_ for completeness in evaluation tests
        "_all_": {
            (root / "src/app.py").resolve(), (root / "src/db.py").resolve(),
            (root / "static/style.css").resolve(), (root / "static/app.js").resolve(),
            (root / "README.md").resolve(), (root / "tests/test_db.py").resolve(),
            (root / "docs/api.md").resolve(), (root / "a b/c.txt").resolve()
         }
    }

# --- Tests for context.evaluate_query_ast ---

@pytest.mark.parametrize(
    "ast_node, file_key, expected_result",
    [
        # Tag nodes
        (Tag("python"), "py_backend", True),
        (Tag("python"), "css_frontend", False),
        (Tag("backend"), "py_backend", True),
        (Tag("db"), "py_backend", False),
        (Tag("db"), "py_test", True),
        # PathTerm nodes (matching against relative path)
        (PathTerm("src/app.py"), "py_backend", True),
        (PathTerm("src/*.py"), "py_backend", True),
        (PathTerm("*.css"), "py_backend", False),
        (PathTerm("*.css"), "css_frontend", True),
        (PathTerm("tests/**/*.py"), "py_test", True), # Assuming tests/test_db.py is matched
        (PathTerm("README.md"), "readme_untagged", True),
        (PathTerm("a b/c.txt"), "space_path", True), # Test path with space
        (PathTerm("a*c.txt"), "space_path", True),
        # Set nodes
        (SetNode("backend"), "py_backend", True),
        (SetNode("backend"), "py_test", False), # Not in the 'backend' set membership
        (SetNode("python_code"), "py_backend", True),
        (SetNode("python_code"), "py_test", True),
        (SetNode("python_code"), "css_frontend", False),
        (SetNode("only_untagged"), "readme_untagged", True),
        (SetNode("only_untagged"), "py_backend", False),
        (SetNode("spaced_files"), "space_path", True),
        (SetNode("_all_"), "py_backend", True), # Check against default set
        # Untagged node
        (Untagged(), "readme_untagged", True),
        (Untagged(), "py_backend", False),
        # All node
        (All(), "py_backend", True),
        (All(), "readme_untagged", True),
        # Not node
        (Not(Tag("python")), "py_backend", False),
        (Not(Tag("python")), "css_frontend", True),
        (Not(Untagged()), "readme_untagged", False),
        (Not(SetNode("backend")), "py_backend", False),
        (Not(SetNode("backend")), "py_test", True),
        # And node
        (And([Tag("python"), Tag("backend")]), "py_backend", True),
        (And([Tag("python"), Tag("frontend")]), "py_backend", False),
        (And([Tag("python"), Tag("tests")]), "py_test", True),
        (And([Tag("python"), Untagged()]), "py_backend", False),
        (And([Tag("python"), SetNode("backend")]), "py_backend", True), # Mix types
        # Or node
        (Or([Tag("python"), Tag("css")]), "py_backend", True),
        (Or([Tag("python"), Tag("css")]), "css_frontend", True),
        (Or([Tag("backend"), Tag("frontend")]), "py_backend", True),
        (Or([Tag("db"), Tag("core")]), "py_backend", True),
        (Or([Tag("tests"), Tag("frontend")]), "css_frontend", True),
        (Or([Tag("tests"), Tag("frontend")]), "py_backend", False),
        (Or([SetNode("backend"), Untagged()]), "py_backend", True),
        (Or([SetNode("backend"), Untagged()]), "readme_untagged", True),
        # Complex / Precedence
        (Or([And([Tag("python"), Tag("backend")]), Tag("css")]), "py_backend", True), # (T and T) or F -> T
        (Or([And([Tag("python"), Tag("backend")]), Tag("css")]), "css_frontend", True), # (F and F) or T -> T
        (And([Or([Tag("python"), Tag("css")]), Tag("backend")]), "py_backend", True), # (T or F) and T -> T
        (And([Or([Tag("python"), Tag("css")]), Tag("backend")]), "css_frontend", False), # (F or T) and F -> F
        (Not(Or([Tag("tests"), Tag("css")])), "py_backend", True), # not (F or F) -> T
        (Not(Or([Tag("tests"), Tag("css")])), "py_test", False), # not (T or F) -> F
    ],
    # Generate IDs based on AST node repr and file key for clarity
    ids=lambda param: f"{param!r}" if isinstance(param, (query_parser.AstNode, str, bool)) else None
)
def test_evaluate_query_ast(
    ast_node: query_parser.AstNode,
    file_key: str,
    expected_result: bool,
    sample_file_data: Dict[str, FileEvalData],
    sample_set_memberships: Dict[str, Set[Path]],
    mock_app_config: AppConfig
):
    """Tests the evaluation logic for different AST nodes against specific files."""
    file_data = sample_file_data[file_key]
    result = context.evaluate_query_ast(
        ast_node,
        file_data.abs_path,
        file_data.tags,
        sample_set_memberships,
        mock_app_config
    )
    assert result == expected_result


# --- Tests for context.resolve_files_by_query (End-to-End Query Resolution) ---

@pytest.mark.parametrize(
    "query_string, expected_relative_files",
    [
        # Basic tags
        ("python", ["src/app.py", "src/db.py", "tests/test_db.py"]),
        ("backend", ["src/app.py", "src/db.py"]),
        ("frontend", ["static/app.js", "static/style.css"]),
        ("tag_doesnt_exist", []),
        # Basic paths
        ("path:src/*.py", ["src/app.py", "src/db.py"]),
        ("path:*.css", ["static/style.css"]),
        ("path:tests/**/*", ["tests/test_db.py"]), # Keep expecting this to work
        ('path:"a b/c.txt"', ["a b/c.txt"]),
        ("path:*.txt", ["a b/c.txt"]),
        ("path:nonexistent/*", []),
        # Basic sets (EXPECT THESE TO WORK NOW after parser fixes impact SetNode evaluation?)
        ("set:backend", ["src/app.py"]),
        ("set:frontend", ["static/app.js", "static/style.css"]),
        ("set:python_code", ["src/app.py", "src/db.py", "tests/test_db.py"]),
        ("set:all_but_tests", ["a b/c.txt", "docs/api.md", "README.md", "src/app.py", "src/db.py", "static/app.js", "static/style.css"]),
        ("set:only_untagged", ["README.md"]),
        ("set:spaced_files", ["a b/c.txt"]),
        # all / untagged (CHECKED - should pass now with parser fix)
        ("all", ["a b/c.txt", "docs/api.md", "README.md", "src/app.py", "src/db.py", "static/app.js", "static/style.css", "tests/test_db.py"]),
        ("*", ["a b/c.txt", "docs/api.md", "README.md", "src/app.py", "src/db.py", "static/app.js", "static/style.css", "tests/test_db.py"]),
        ("untagged", ["README.md"]),
        # NOT operator (CHECKED - should pass now)
        ("NOT python", ["a b/c.txt", "docs/api.md", "README.md", "static/app.js", "static/style.css"]),
        ("NOT untagged", ["a b/c.txt", "docs/api.md", "src/app.py", "src/db.py", "static/app.js", "static/style.css", "tests/test_db.py"]),
        ("NOT set:backend", ["a b/c.txt", "docs/api.md", "README.md", "src/db.py", "static/app.js", "static/style.css", "tests/test_db.py"]),
        # AND operator (FIXED - use explicit AND, check results)
        ("python AND backend", ["src/app.py", "src/db.py"]),
        # Removed "python backend"
        ("python AND db", ["src/db.py", "tests/test_db.py"]), # This seems potentially wrong logic? python AND (db tag)? Yes.
        ("frontend AND path:*.js", ["static/app.js"]),
        ("python AND untagged", []),
        # OR operator (CHECKED - should pass now)
        ("python OR css", ["src/app.py", "src/db.py", "static/style.css", "tests/test_db.py"]),
        ("backend OR frontend", ["src/app.py", "src/db.py", "static/app.js", "static/style.css"]),
        ("untagged OR docs", ["README.md", "docs/api.md"]),
        # Combinations & Precedence (FIXED - use explicit AND, check results)
        ("python AND backend AND NOT db", ["src/app.py"]),
        ("python AND (backend OR tests)", ["src/app.py", "src/db.py", "tests/test_db.py"]),
        ("(python OR css) AND NOT tests", ["src/app.py", "src/db.py", "static/style.css"]),
        ("set:backend OR set:frontend", ["src/app.py", "static/app.js", "static/style.css"]),
        ("tag:python AND set:all_but_tests", ["src/app.py", "src/db.py"]),
        ("tag:python AND set:backend", ["src/app.py"]),
        ("tag:css OR set:backend", ["src/app.py", "static/style.css"]),
        ("path:src/* AND set:backend", ["src/app.py"]),
        # Interaction with default _all_ set (CHECKED - should pass)
        ("set:_all_", ["a b/c.txt", "docs/api.md", "README.md", "src/app.py", "src/db.py", "static/app.js", "static/style.css", "tests/test_db.py"]),
        ("set:_all_ AND NOT python", ["a b/c.txt", "docs/api.md", "README.md", "static/app.js", "static/style.css"]),
    ],
    ids=[ # Update IDs
        "tag_py", "tag_back", "tag_front", "tag_nx",
        "path_src", "path_css", "path_tests_glob", "path_space", "path_space_glob", "path_nx",
        "set_back", "set_front", "set_py", "set_all_notest", "set_untagged", "set_space",
        "all", "star", "untagged",
        "not_py", "not_untagged", "not_set_back",
        "and_py_back", # Removed implicit
        "and_py_db", "and_front_path", "and_py_untagged",
        "or_py_css", "or_back_front", "or_untagged_docs",
        "combo_and_not", "combo_and_or_paren", "combo_or_and_not",
        "combo_set_or", "combo_tag_and_set", "combo_tag_and_set_specific", "combo_tag_or_set", "combo_path_and_set",
        "set_all_direct", "set_all_and_not"
    ]
)
def test_resolve_files_by_query(
    query_string: str,
    expected_relative_files: List[str],
    mock_app_config: AppConfig,
    mock_manifest_data: Dict[Path, Set[str]],
    mock_set_definitions: Dict[str, Tuple[str, str]],
    monkeypatch
):
    """Tests end-to-end file resolution using the scope query."""
    # --- Setup Mocking ---
    monkeypatch.setattr(manifest, "_read_manifest", lambda path, proj_root=None: mock_manifest_data)
    # Patch the internal _read_sets_config used by resolve_files_by_query
    monkeypatch.setattr(sets, "_read_sets_config", lambda path: mock_set_definitions)
    # Prevent ensure_defaults from running if it modifies things unexpectedly during test
    monkeypatch.setattr(sets, "ensure_default_sets", lambda path: None)

    # --- Execute ---
    resolved_paths = context.resolve_files_by_query(
        mock_app_config,
        query_string
    )

    # --- Assert ---
    # Convert absolute resolved paths back to relative for comparison
    resolved_relative_paths = sorted([
        utils.get_relative_path_for_display(p, mock_app_config.project_root)
        for p in resolved_paths
    ])
    # Convert expected strings to Paths and sort
    expected_paths = sorted([Path(f) for f in expected_relative_files])

    # Use set comparison for paths to avoid issues with list order if sorting fails subtly
    assert set(resolved_relative_paths) == set(expected_paths)
    # Also check length to catch duplicate issues
    assert len(resolved_relative_paths) == len(expected_paths)


def test_resolve_files_by_query_errors(
    mock_app_config: AppConfig,
    mock_manifest_data: Dict[Path, Set[str]],
    mock_set_definitions: Dict[str, Tuple[str, str]],
    monkeypatch,
    capsys
):
    """Tests error handling in resolve_files_by_query."""
    # --- Setup Mocking ---
    monkeypatch.setattr(manifest, "_read_manifest", lambda path, proj_root=None: mock_manifest_data)
    monkeypatch.setattr(sets, "_read_sets_config", lambda path: mock_set_definitions)
    monkeypatch.setattr(sets, "ensure_default_sets", lambda path: None)

    # 1. Invalid query syntax
    resolved_invalid = context.resolve_files_by_query(mock_app_config, "foo bar") # Implicit AND
    assert resolved_invalid == []
    captured_invalid = capsys.readouterr()
    assert "Error parsing query" in captured_invalid.err
    assert "Expected end of text" in captured_invalid.err # Pyparsing error detail

    # 2. Query references undefined set
    resolved_bad_set = context.resolve_files_by_query(mock_app_config, "set:undefined_set")
    assert resolved_bad_set == []
    captured_bad_set = capsys.readouterr()
    assert "Error: Set 'undefined_set' used in query scope is not defined." in captured_bad_set.err.strip()

    # 3. Empty manifest
    monkeypatch.setattr(manifest, "_read_manifest", lambda path, proj_root=None: {})
    resolved_empty_manifest = context.resolve_files_by_query(mock_app_config, "python")
    assert resolved_empty_manifest == []
    captured_empty = capsys.readouterr()
    # Should just resolve to nothing, maybe a debug message if enabled
    # Check stderr for debug message (if enabled) or lack of errors otherwise
    if mock_app_config.debug_enabled:
        assert "Manifest is empty" in captured_empty.err
    else:
        assert captured_empty.err == ""


# --- Tests for context.extract_set_names ---

@pytest.mark.parametrize(
    "query_string, expected_names",
    [
        ("tag:foo", set()),
        ("set:s1", {"s1"}),
        ("set:s1 OR tag:foo", {"s1"}),
        ("set:s1 AND set:s2", {"s1", "s2"}),
        ("(set:s1 OR set:s2) AND NOT set:s3", {"s1", "s2", "s3"}),
        ("path:foo", set()),
        ("all", set()),
        ("untagged", set()),
    ]
)
def test_extract_set_names(query_string, expected_names):
    """Tests extracting set names referenced in a query AST."""
    try:
        ast = query_parser.parse_query(query_string)
        extracted_names = context.extract_set_names(ast)
        assert extracted_names == expected_names
    except ValueError:
        # If parsing fails for a valid query in the test, the parser is broken
        pytest.fail(f"Parser failed unexpectedly for valid query: {query_string}")

# ============================================================================
# === END: NEW TESTS FOR QUERY PARSING AND EVALUATION                      ===
# ============================================================================
