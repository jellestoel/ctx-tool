"""Tests for manifest read/write/update using real TSV storage."""
import pytest

from ctx import manifest, config


@pytest.fixture
def manifest_file(tmp_path):
    return tmp_path / "manifest.tsv"


@pytest.fixture
def project_root(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    return root


def test_read_missing_or_empty(manifest_file):
    assert manifest._read_manifest(manifest_file) == {}
    manifest_file.touch()
    assert manifest._read_manifest(manifest_file) == {}


def test_write_uses_real_tab_delimiter(manifest_file, project_root):
    p1 = (project_root / "src/file1.py").resolve()
    p2 = (project_root / "data.csv").resolve()
    entries = {p1: {"tag1", "tag2"}, p2: set()}
    manifest._write_manifest(manifest_file, entries, project_root)

    text = manifest_file.read_text()
    assert "src/file1.py\ttag1 tag2\n" in text
    # Untagged entry has no tab column.
    assert "data.csv\n" in text
    assert "@@@MANIFEST@@@" not in text


def test_roundtrip_preserves_tags(manifest_file, project_root, tmp_path):
    p1 = (project_root / "src/file1.py").resolve()
    p2 = (project_root / "data.csv").resolve()
    p3 = (tmp_path / "other" / "file3.txt").resolve()
    p3.parent.mkdir()

    entries = {p1: {"tag1", "tag2"}, p2: set(), p3: {"external", "tag1"}}
    manifest._write_manifest(manifest_file, entries, project_root)

    read_back = manifest._read_manifest(manifest_file, project_root)
    assert read_back[p1] == {"tag1", "tag2"}
    assert read_back[p2] == set()
    assert read_back[p3] == {"external", "tag1"}


def test_update_manifest_add_update_remove(manifest_file, project_root):
    p1 = (project_root / "file1.py").resolve()
    p2 = (project_root / "file2.txt").resolve()
    p3 = (project_root / "sub/data.bin").resolve()
    p3.parent.mkdir(exist_ok=True)

    a, u, r = manifest._update_manifest(
        manifest_file, project_root, {p1: {"init", "tagA"}, p2: set()}
    )
    assert (a, u, r) == (2, 0, 0)

    a, u, r = manifest._update_manifest(
        manifest_file, project_root,
        {p1: {"tagA", "tagB"}, p3: {"new"}, (project_root / "gone.log").resolve(): None},
    )
    assert (a, u, r) == (1, 1, 0)

    a, u, r = manifest._update_manifest(
        manifest_file, project_root, {p1: None, p2: set()}
    )
    assert (a, u, r) == (0, 0, 1)


def test_path_with_tab_is_rejected(manifest_file, project_root, capsys):
    bad_path = (project_root / "weird\ttab.py").resolve()
    manifest._write_manifest(manifest_file, {bad_path: {"tag"}}, project_root)
    # Entry must be dropped, not written with a literal tab that would corrupt parsing.
    assert manifest._read_manifest(manifest_file, project_root) == {}
    assert "tab/newline" in capsys.readouterr().err
