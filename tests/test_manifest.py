# tests/test_manifest.py
import pytest
from pathlib import Path
from ctx import manifest, config, utils # Import necessary modules

@pytest.fixture
def manifest_file(tmp_path):
    """Fixture for a temporary manifest file path."""
    return tmp_path / "test_manifest.tsv"

@pytest.fixture
def project_root(tmp_path):
    """Fixture for a temporary project root directory."""
    root = tmp_path / "project"
    root.mkdir()
    return root

def test_read_manifest_empty_or_missing(manifest_file):
    """Test reading missing or empty manifest."""
    assert manifest._read_manifest(manifest_file) == {}
    manifest_file.touch()
    assert manifest._read_manifest(manifest_file) == {}

def test_write_and_read_manifest(manifest_file, project_root, tmp_path):
    """Test writing and reading manifest entries with relative/absolute paths."""
    abs_path1 = (project_root / "src" / "file1.py").resolve()
    abs_path2 = (project_root / "data.csv").resolve()
    abs_path3 = (tmp_path / "other" / "file3.txt").resolve() # Outside project root
    abs_path3.parent.mkdir()

    entries_to_write = {
        abs_path1: {"tag1", "tag2"},
        abs_path2: set(), # Untagged
        abs_path3: {"tag1", "external"},
    }

    manifest._write_manifest(manifest_file, entries_to_write, project_root)

    # Check file content
    lines = manifest_file.read_text().splitlines()
    assert len(lines) == 3
    # Check sorting (relative paths first, then absolute, alphabetical)
    # path3 is absolute, path2 relative, path1 relative
    assert str(abs_path3) in lines[0] # Absolute sorts differently depending on OS/path
    assert f"data.csv" == lines[1] # Relative path, untagged
    assert f"src/file1.py{config.MANIFEST_DELIMITER}tag1 tag2" in lines[2] # Relative path with tags
    assert f"external tag1" in lines[0] # Tags on absolute path

    # Read back and verify data structure
    read_entries = manifest._read_manifest(manifest_file, project_root)
    assert len(read_entries) == 3
    assert read_entries[abs_path1] == {"tag1", "tag2"}
    assert read_entries[abs_path2] == set()
    assert read_entries[abs_path3] == {"tag1", "external"}

def test_update_manifest(manifest_file, project_root):
    """Test adding, updating, and removing entries via _update_manifest."""
    p1 = (project_root / "file1.py").resolve()
    p2 = (project_root / "file2.txt").resolve()
    p3 = (project_root / "sub/data.bin").resolve()
    p3.parent.mkdir(exist_ok=True)

    # 1. Initial add
    updates1 = {p1: {"init", "tagA"}, p2: set()}
    added1, updated1, removed1 = manifest._update_manifest(manifest_file, project_root, updates1)
    assert (added1, updated1, removed1) == (2, 0, 0)
    state1 = manifest._read_manifest(manifest_file, project_root)
    assert state1 == {p1: {"init", "tagA"}, p2: set()}

    # 2. Update p1 tags, add p3, try removing non-existent p4
    p4_non_existent = (project_root / "gone.log").resolve()
    updates2 = {
        p1: {"tagA", "tagB"}, # Change tags
        p3: {"new", "data"}, # Add new file
        p4_non_existent: None # Try removing non-existent
    }
    added2, updated2, removed2 = manifest._update_manifest(manifest_file, project_root, updates2)
    assert (added2, updated2, removed2) == (1, 1, 0) # p3 added, p1 updated, p4 ignored
    state2 = manifest._read_manifest(manifest_file, project_root)
    assert state2 == {
        p1: {"tagA", "tagB"},
        p2: set(),
        p3: {"new", "data"}
    }

    # 3. Remove p1, no change to p2 (already untagged)
    updates3 = {p1: None, p2: set()}
    added3, updated3, removed3 = manifest._update_manifest(manifest_file, project_root, updates3)
    assert (added3, updated3, removed3) == (0, 0, 1) # p1 removed, p2 no change
    state3 = manifest._read_manifest(manifest_file, project_root)
    assert state3 == {
        # p1 removed
        p2: set(),
        p3: {"new", "data"}
    }

    # 4. No changes
    updates4 = {p2: set(), p3: {"new", "data"}}
    added4, updated4, removed4 = manifest._update_manifest(manifest_file, project_root, updates4)
    assert (added4, updated4, removed4) == (0, 0, 0)
    state4 = manifest._read_manifest(manifest_file, project_root)
    assert state4 == state3 # Ensure state unchanged
