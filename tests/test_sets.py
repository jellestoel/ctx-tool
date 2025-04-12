# tests/test_sets.py
import pytest
from ctx import config, sets, utils # Need utils for debug print stubbing if desired

# --- Tests for _parse_set_spec ---

@pytest.mark.parametrize(
    "input_spec, expected_canonical",
    [
        # Basic includes
        ("+foo", "+ foo"),
        ("+foo bar", "+ bar foo"), # Tags should be sorted
        ("foo", "+ foo"), # Default to include
        ("foo bar", "+ bar foo"), # Default to include, sort tags
        # Basic excludes
        ("-foo", "- foo"),
        ("-foo bar", "- bar foo"),
        # Wildcards
        ("*", "+*"),
        ("+*", "+*"),
        ("-*", "-*"),
        # Untagged specifiers
        ("+", "+"),
        ("-", "-"),
        # Edge cases
        ("+ foo  bar ", "+ bar foo"), # Extra internal/trailing space in tags
        (" +foo ", "+ foo"),         # Extra space around prefix
        ("   ", ""),                # Whitespace only
        ("", ""),                  # Empty string
        (None, ""),                # None input
        # Quoted input (should be stripped by the function)
        ("'+foo'", "+ foo"),
        ('"-bar tag"', "- bar tag"),
        # Specs that become empty after parsing tags
        ("+ ", "+"), # Explicit untagged
        ("- ", "-"), # Explicit untagged exclude
        # Specs where content normalization removes invalid tags (if any)
        # (Assuming parse_tags handles this - current parse_tags is simple)
        # Specs with mixed delimiters (handled by parse_tags)
        ("+tag1,tag2", "+ tag1 tag2"),
        # Interaction with '*' - should be handled by prefix check primarily
        ("+* tag", "+*"), # Wildcard should override tags on same spec
        ("-* tag", "-*"),
    ],
    ids=[
        "inc_one", "inc_multi", "inc_default_one", "inc_default_multi",
        "exc_one", "exc_multi",
        "wild_star", "wild_plus_star", "wild_minus_star",
        "untagged_plus", "untagged_minus",
        "extra_space_tags", "extra_space_prefix",
        "whitespace_only", "empty_string", "none_input",
        "quoted_inc", "quoted_exc",
        "inc_empty_tags", "exc_empty_tags",
        "inc_mixed_delim",
        "inc_star_override", "exc_star_override",
    ]
)
def test_parse_set_spec(input_spec, expected_canonical, monkeypatch):
    """Tests _parse_set_spec canonicalization."""
    # Prevent debug prints during tests unless CTX_DEBUG is explicitly set for testing
    # monkeypatch.setattr(utils, 'DEBUG_ENABLED', False) # Optional: Mute debug prints
    assert sets._parse_set_spec(input_spec) == expected_canonical

@pytest.fixture
def sets_config_file(tmp_path):
    """Fixture to provide a temporary path for the sets config file."""
    return tmp_path / "test_context_sets.cfg"

def test_read_sets_config_empty_or_missing(sets_config_file):
    """Test reading when file is missing or empty."""
    assert sets._read_sets_config(sets_config_file) == {}
    sets_config_file.touch()
    assert sets._read_sets_config(sets_config_file) == {}

def test_write_and_read_sets_config(sets_config_file):
    """Test writing definitions and reading them back."""
    definitions_to_write = {
        "backend": ("+ api", "- tests"),
        "frontend": ("+ ui js", ""),
        "empty": ("", "-*"),
        # Add defaults manually here to test if write adds/overwrites them correctly
        config.DEFAULT_SET_NAME: ("+*", ""),
        config.NONE_SET_NAME: ("", "-*"),
    }
    # Write includes adding/ensuring defaults based on current logic
    sets._write_sets_config(sets_config_file, definitions_to_write)

    # Read back
    read_definitions = sets._read_sets_config(sets_config_file)

    # Check content (ensure defaults are present and others are correct)
    assert config.DEFAULT_SET_NAME in read_definitions
    assert config.NONE_SET_NAME in read_definitions
    assert read_definitions["backend"] == ("+ api", "- tests") # Check canonicalization
    assert read_definitions["frontend"] == ("+ js ui", "") # Check sorting
    assert read_definitions["empty"] == ("", "-*")
    assert len(read_definitions) == 5 # backend, frontend, empty, _all_, _none_

    # Check file content for sorting and format
    content = sets_config_file.read_text().strip().splitlines()
    assert len(content) == 5
    assert config.DEFAULT_SET_NAME in content[0] # _all_ should sort first
    assert config.NONE_SET_NAME in content[1]  # _none_ second
    assert "backend" in content[2]
    assert "empty" in content[3]
    assert "frontend" in content[4]
    assert content[2] == f"backend{config.SETS_DELIMITER}+ api{config.SETS_DELIMITER}- tests"

def test_ensure_default_sets(sets_config_file):
    """Test that ensure_default_sets adds defaults only if missing."""
    # 1. Start empty
    assert not sets_config_file.exists()
    sets.ensure_default_sets(sets_config_file)
    assert sets_config_file.exists()
    defs1 = sets._read_sets_config(sets_config_file)
    assert config.DEFAULT_SET_NAME in defs1
    assert config.NONE_SET_NAME in defs1
    assert len(defs1) == 2

    # 2. Add a custom set WITHOUT defaults
    custom_set_line = f"custom{config.SETS_DELIMITER}+ tag{config.SETS_DELIMITER}"
    sets_config_file.write_text(custom_set_line + "\n")
    defs2 = sets._read_sets_config(sets_config_file)
    assert "custom" in defs2
    assert config.DEFAULT_SET_NAME not in defs2 # Defaults aren't there yet

    # 3. Ensure defaults again - should add them
    sets.ensure_default_sets(sets_config_file)
    defs3 = sets._read_sets_config(sets_config_file)
    assert "custom" in defs3
    assert config.DEFAULT_SET_NAME in defs3
    assert config.NONE_SET_NAME in defs3
    assert len(defs3) == 3

    # 4. Ensure defaults again - should do nothing
    # Get mtime before
    mtime_before = sets_config_file.stat().st_mtime
    sets.ensure_default_sets(sets_config_file)
    mtime_after = sets_config_file.stat().st_mtime
    defs4 = sets._read_sets_config(sets_config_file)
    assert len(defs4) == 3
    assert mtime_before == mtime_after # File shouldn't have been rewritten
