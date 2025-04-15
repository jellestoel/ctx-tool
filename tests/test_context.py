#mock_manifest_data tests/test_context.py
import pytest
from pathlib import Path
from typing import Dict, Set, Optional, List, NamedTuple

# Import modules under test and helpers
from ctx import context, manifest, sets, config, utils
from ctx.config import AppConfig


# --- Mock Data Setup ---

# Mock manifest data (abs_path -> tags)
# Use tmp_path fixture to create realistic absolute paths
@pytest.fixture
def mock_manifest_data(tmp_path) -> Dict[Path, Set[str]]:
    p = tmp_path / "project"
    #p.mkdir()
    return {
        (p / "src/app.py").resolve(): {"backend", "core", "python"},
        (p / "src/db.py").resolve(): {"backend", "db", "python"},
        (p / "static/style.css").resolve(): {"frontend", "css"},
        (p / "static/app.js").resolve(): {"frontend", "js"},
        (p / "README.md").resolve(): set(), # Untagged
        (p / "tests/test_db.py").resolve(): {"tests", "db", "python"},
        (p / "docs/api.md").resolve(): {"docs"},
    }

# Mock set definitions (name -> (inc_spec, exc_spec))
MOCK_SET_DEFINITIONS = {
    "backend": ("+ backend", "- db"),        # backend code except db.py
    "frontend": ("+ frontend", ""),          # all frontend
    "python_code": ("+ python", ""),         # all python
    "all_but_tests": ("+*", "- tests"),      # everything except tests
    "only_untagged": ("+", ""),              # only README.md
    "core_and_docs": ("+ core docs", ""),    # app.py and api.md
    "tests_only": ("+ tests", ""),           # test_db.py
    "all_via_star": ("+*", ""),              # Everything
    "include_all_exc_py": ("+*", "- python"), # css, js, README, api.md
    "empty_inc_exc_star": ("", "-*"),        # Nothing
    "inc_js_exc_fe": ("+ js", "- frontend"), # Nothing (js is always frontend here)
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
    # CHANGE: Use the mock_manifest_data parameter directly (it's already the dictionary)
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

# --- Test resolve_context_files ---

@pytest.mark.parametrize(
    "set_name, include_spec_param, exclude_spec_param, expected_files",
    [
        # --- Named Set Tests ---
        # We can re-enable some set tests now
        ("backend", None, None, ["src/app.py"]), # backend tag, but exclude db tag
        ("frontend", None, None, ["static/app.js", "static/style.css"]),
        ("python_code", None, None, ["src/app.py", "src/db.py", "tests/test_db.py"]), # All python
        ("all_but_tests", None, None, ["docs/api.md", "README.md", "src/app.py", "src/db.py", "static/app.js", "static/style.css"]), # Only tests/test_db.py excluded by '- tests'
        ("only_untagged", None, None, ["README.md"]),
        ("non_existent_set", None, None, []),

        # --- Ad-hoc Filter Tests (Now use include_spec_param) ---
        (None, "+ python", None, ["src/app.py", "src/db.py", "tests/test_db.py"]),
        (None, "+ python db", None, ["src/app.py", "src/db.py", "tests/test_db.py"]), # Python OR db tagged files
        (None, "+ python", "- db", ["src/app.py"]), # Python files WITHOUT db tag
        (None, "+ frontend", "- css", ["static/app.js"]),
        (None, "+*", "- python", ["docs/api.md", "README.md", "static/app.js", "static/style.css"]), # All non-python
        (None, "+*", "-*", []),
        (None, "+", None, ["README.md"]),
        (None, "+", "- docs", ["README.md"]),
        (None, "+ tag_doesnt_exist", None, []),
        (None, "+*", "- tag_doesnt_exist", ["docs/api.md", "README.md", "src/app.py", "src/db.py", "static/app.js", "static/style.css", "tests/test_db.py"]),
    ],
    ids=[ # Update IDs if needed
        "set_backend", "set_frontend", "set_python", "set_all_but_tests",
        "set_untagged", "set_non_existent",
        "filter_python", "filter_py_or_db", "filter_py_not_db", "filter_fe_not_css",
        "filter_all_not_py", "filter_inc_all_exc_all", "filter_untagged",
        "filter_untagged_exc_docs", "filter_inc_bad_tag", "filter_all_exc_bad_tag",
    ]
)
def test_resolve_context_files_parametrized(
    set_name: Optional[str],
    include_spec_param: Optional[str], # Renamed for clarity
    exclude_spec_param: Optional[str], # Renamed for clarity
    expected_files: List[str],
    mock_app_config: AppConfig,
    mock_manifest_data: Dict[Path, Set[str]], # Fixture name is correct
    monkeypatch
):
    """Tests the main file resolution logic with various set names and filters."""

    # --- Setup Mocking ---
    # Use the fixture directly now that mock_app_config ensures files exist
    monkeypatch.setattr(manifest, "_read_manifest", lambda path, proj_root=None: mock_manifest_data)
    monkeypatch.setattr(sets, "_read_sets_config", lambda path: MOCK_SET_DEFINITIONS)
    monkeypatch.setattr(sets, "ensure_default_sets", lambda path: None)

    # --- Prepare Arguments for the Function Call ---
    # CHANGE: Prepare the include_specs list based on include_spec_param
    call_include_specs: Optional[List[str]] = None
    if set_name is None and include_spec_param is not None:
        call_include_specs = [include_spec_param] # Wrap the single spec in a list

    # --- Execute ---
    # CHANGE: Call resolve_context_files with the correct argument names and format
    resolved_paths = context.resolve_context_files(
        mock_app_config,
        set_name=set_name,
        include_specs=call_include_specs, # Pass the list
        exclude_spec=exclude_spec_param   # Pass the exclude spec directly
    )

    # --- Assert ---
    expected_abs_paths = sorted([
        (mock_app_config.project_root / f).resolve() for f in expected_files
    ])

    assert resolved_paths == expected_abs_paths


# --- NEW Test Case for Multiple Includes ---
def test_resolve_context_files_multiple_includes(
    mock_app_config: AppConfig,
    mock_manifest_data: Dict[Path, Set[str]], # Use the fixture directly
    monkeypatch
):
    """Tests resolving files using multiple --include flags (OR logic)."""
    # --- Setup Mocking ---
    monkeypatch.setattr(manifest, "_read_manifest", lambda path, proj_root=None: mock_manifest_data)
    monkeypatch.setattr(sets, "_read_sets_config", lambda path: MOCK_SET_DEFINITIONS)
    monkeypatch.setattr(sets, "ensure_default_sets", lambda path: None)

    # --- Define Test Case ---
    # Include (python files) OR (css files), but exclude anything with 'db' tag
    test_include_specs = ["+ python", "+ css"]
    test_exclude_spec = "- db"
    # Expected:
    # src/app.py (python, no db) - Keep
    # src/db.py (python, db) - Excluded by '- db'
    # static/style.css (css, no db) - Keep
    # static/app.js (no python, no css) - Skip
    # README.md (untagged) - Skip
    # tests/test_db.py (python, db) - Excluded by '- db'
    # docs/api.md (no python, no css) - Skip
    expected_files = ["src/app.py", "static/style.css"]

    # --- Execute ---
    resolved_paths = context.resolve_context_files(
        mock_app_config,
        set_name=None, # Ad-hoc filter mode
        include_specs=test_include_specs,
        exclude_spec=test_exclude_spec
    )

    # --- Assert ---
    expected_abs_paths = sorted([
        (mock_app_config.project_root / f).resolve() for f in expected_files
    ])
    print(f"\nResolved Paths: {[str(p.relative_to(mock_app_config.project_root)) for p in resolved_paths]}") # Debug print
    print(f"Expected Paths: {expected_files}") # Debug print
    assert resolved_paths == expected_abs_paths


# --- NEW Test Case: Multiple Includes with No Exclude ---
def test_resolve_context_files_multi_include_no_exclude(
    mock_app_config: AppConfig,
    mock_manifest_data: Dict[Path, Set[str]], # Use the fixture directly
    monkeypatch
):
    """Tests multiple includes without an exclude rule."""
    # --- Setup Mocking ---
    monkeypatch.setattr(manifest, "_read_manifest", lambda path, proj_root=None: mock_manifest_data)
    monkeypatch.setattr(sets, "_read_sets_config", lambda path: MOCK_SET_DEFINITIONS)
    monkeypatch.setattr(sets, "ensure_default_sets", lambda path: None)

    # --- Define Test Case ---
    # Include (core tagged files) OR (docs tagged files)
    test_include_specs = ["+ core", "+ docs"]
    test_exclude_spec = None
    # Expected: src/app.py (core), docs/api.md (docs)
    expected_files = ["docs/api.md", "src/app.py"]

    # --- Execute ---
    resolved_paths = context.resolve_context_files(
        mock_app_config,
        set_name=None, # Ad-hoc filter mode
        include_specs=test_include_specs,
        exclude_spec=test_exclude_spec
    )

    # --- Assert ---
    expected_abs_paths = sorted([
        (mock_app_config.project_root / f).resolve() for f in expected_files
    ])

    assert resolved_paths == expected_abs_paths
