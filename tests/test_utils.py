# tests/test_utils.py

import pytest # Import pytest
from pathlib import Path

# Import the module we are testing (adjust path if necessary,
# but with the src layout and editable install, this should work)
from ctx import utils

# --- Tests for parse_tags ---

@pytest.mark.parametrize(
    "input_string, expected_set",
    [
        # Test case 1: Basic space separation
        ("tag1 tag2 tag3", {"tag1", "tag2", "tag3"}),
        # Test case 2: Extra whitespace
        ("  tag1   tag2 ", {"tag1", "tag2"}),
        # Test case 3: Comma separation
        ("tag1,tag2,tag3", {"tag1", "tag2", "tag3"}),
        # Test case 4: Mixed separation
        ("tag1, tag2 tag3 ,tag4", {"tag1", "tag2", "tag3", "tag4"}),
        # Test case 5: Duplicates
        ("tag1 tag2 tag1", {"tag1", "tag2"}),
        # Test case 6: Empty string
        ("", set()),
        # Test case 7: None input
        (None, set()),
        # Test case 8: Whitespace only
        ("   ", set()),
        # Test case 9: Single tag
        ("single", {"single"}),
        # Test case 10: Tags with hyphens/symbols (should be allowed)
        ("feature:auth needs-review group_1", {"feature:auth", "needs-review", "group_1"}),
    ],
    ids=[ # Optional: Give names to test cases for better reporting
        "basic_space",
        "extra_whitespace",
        "comma_separated",
        "mixed_separated",
        "duplicates",
        "empty_string",
        "none_input",
        "whitespace_only",
        "single_tag",
        "tags_with_symbols",
    ]
)
def test_parse_tags(input_string, expected_set):
    """Tests the parse_tags function with various inputs."""
    assert utils.parse_tags(input_string) == expected_set

@pytest.fixture
def change_cwd(tmp_path, monkeypatch):
    """Fixture to change CWD for the duration of a test."""
    original_cwd = Path.cwd()
    new_cwd = tmp_path / "test_run_dir"
    new_cwd.mkdir()
    monkeypatch.chdir(new_cwd) # Use monkeypatch to safely change directory
    yield new_cwd # Provide the new CWD path to the test
    # Teardown happens automatically after yield (monkeypatch handles restoring CWD)


def test_get_absolute_path_relative(change_cwd):
    """Test resolving a relative path."""
    current_dir = Path.cwd() # Should be the temp dir from fixture
    relative_path = "subdir/file.txt"
    expected_abs = (current_dir / relative_path).resolve()
    assert utils.get_absolute_path(relative_path) == expected_abs

def test_get_absolute_path_absolute():
    """Test resolving an already absolute path (should resolve . / ..)."""
    # Use Path.cwd() as a base for creating a realistic absolute path string
    # Note: resolve() canonicalizes the path (removes redundant . or ..)
    abs_path_str = str(Path.cwd() / ".." / Path.cwd().name / "file.txt")
    expected_abs = (Path.cwd() / "file.txt").resolve()
    assert utils.get_absolute_path(abs_path_str) == expected_abs

def test_get_absolute_path_current_dir():
    """Test resolving '.'."""
    expected_abs = Path.cwd().resolve()
    assert utils.get_absolute_path(".") == expected_abs

# --- Tests for get_relative_path_for_storage ---

def test_storage_path_inside_root(tmp_path):
    """Test getting storage path when file is inside project root."""
    project_root = tmp_path / "project"
    project_root.mkdir()
    abs_file_path = project_root / "src" / "file.py"
    expected_relative = Path("src/file.py")
    assert utils.get_relative_path_for_storage(abs_file_path, project_root) == expected_relative

def test_storage_path_outside_root(tmp_path):
    """Test getting storage path when file is outside project root."""
    project_root = tmp_path / "project"
    project_root.mkdir()
    # Create a file path outside the project root
    abs_file_path = tmp_path / "other_dir" / "file.py"
    # Should return the absolute path if outside
    assert utils.get_relative_path_for_storage(abs_file_path, project_root) == abs_file_path.resolve()

def test_storage_path_no_root(tmp_path):
    """Test getting storage path when project root is None."""
    abs_file_path = tmp_path / "some_dir" / "file.py"
    # Should return the absolute path if no root provided
    assert utils.get_relative_path_for_storage(abs_file_path, None) == abs_file_path.resolve()


# --- Tests for get_relative_path_for_display ---

def test_display_path_inside_root(tmp_path):
    """Test display path when file is inside project root."""
    project_root = tmp_path / "project"
    project_root.mkdir()
    abs_file_path = project_root / "src" / "display.py"
    expected_relative = Path("src/display.py")
    assert utils.get_relative_path_for_display(abs_file_path, project_root) == expected_relative

def test_display_path_outside_root_inside_cwd(tmp_path, change_cwd):
    """Test display path when file is outside project root but inside CWD (relative to CWD)."""
    # CWD is change_cwd fixture temp dir (e.g., /tmp/pytest.../test_run_dir)
    # Project root is somewhere else
    project_root = tmp_path / "real_project"
    project_root.mkdir()
    # File is inside CWD but outside project_root
    abs_file_path = Path.cwd() / "local_file.txt"
    expected_relative_to_cwd = Path("local_file.txt")
    assert utils.get_relative_path_for_display(abs_file_path, project_root) == expected_relative_to_cwd

def test_display_path_outside_root_outside_cwd(tmp_path, change_cwd):
    """Test display path when file is outside project root and outside CWD (absolute)."""
    # CWD is change_cwd fixture temp dir
    project_root = tmp_path / "real_project"
    project_root.mkdir()
    # File is somewhere completely different
    abs_file_path = tmp_path / "another_temp_dir" / "far_away.log"
    abs_file_path.parent.mkdir(exist_ok=True) # Ensure parent exists if needed
    # Should return the absolute path
    assert utils.get_relative_path_for_display(abs_file_path, project_root) == abs_file_path.resolve()

def test_display_path_no_root_inside_cwd(change_cwd):
    """Test display path when no project root, file inside CWD (relative to CWD)."""
    # CWD is change_cwd fixture temp dir
    project_root = None
    abs_file_path = Path.cwd() / "local_data.csv"
    expected_relative_to_cwd = Path("local_data.csv")
    assert utils.get_relative_path_for_display(abs_file_path, project_root) == expected_relative_to_cwd

def test_display_path_no_root_outside_cwd(tmp_path, change_cwd):
    """Test display path when no project root, file outside CWD (absolute)."""
     # CWD is change_cwd fixture temp dir
    project_root = None
    abs_file_path = tmp_path / "some_other_place" / "config.ini"
    abs_file_path.parent.mkdir(exist_ok=True)
    # Should return the absolute path
    assert utils.get_relative_path_for_display(abs_file_path, project_root) == abs_file_path.resolve()


# --- TODO: Add tests for other utils functions ---
# e.g., test_find_project_root (needs mocking FS or clever use of tmp_path)
# e.g., test_resolve_manifest_path
# e.g., test_is_file_gitignored (needs mocking git subprocess or FS)
# e.g., test_copy_to_clipboard (needs mocking subprocess)

