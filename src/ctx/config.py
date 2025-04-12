# src/ctx/config.py
import os
from pathlib import Path
from typing import NamedTuple, Optional 


# --- Core File/Directory Names ---
CTX_SUBDIR_NAME = ".ctx"
MANIFEST_FILENAME = "manifest.tsv"
CONTEXT_SETS_FILENAME = "context_sets.cfg"
# CURRENT_SET_FILENAME = "current_set.txt" # No longer needed
TEMP_BUFFER_FILENAME = "temp_buffer.txt"
PROJECT_ROOT_MARKER = ".ctx-root" # Added for clarity

# --- Default Set Names ---
DEFAULT_SET_NAME = "_all_"
NONE_SET_NAME = "_none_"

# --- Internal Delimiters ---
MANIFEST_DELIMITER = "@@@MANIFEST@@@"
SETS_DELIMITER = "@@@SETS@@@"

# --- Internal Name for Ad-hoc Sets ---
TEMP_TAG_SET_NAME = "_direct_tags_"

# --- Debugging ---
DEBUG_ENABLED = os.environ.get('CTX_DEBUG') == '1'


# Note: We removed CURRENT_SET_FILENAME and related logic.


# --- Application Configuration Structure ---
class AppConfig(NamedTuple):
    """Holds configuration paths and settings determined at runtime."""
    project_root: Optional[Path] # None if CWD was used as fallback
    ctx_dir: Path
    manifest_path: Path
    sets_config_path: Path
    temp_buffer_path: Path
    debug_enabled: bool # Can add other settings here
