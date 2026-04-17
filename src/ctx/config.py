"""Configuration constants and AppConfig for ctx."""
import os
from pathlib import Path
from typing import NamedTuple, Optional


# --- Core File/Directory Names ---
CTX_SUBDIR_NAME = ".ctx"
MANIFEST_FILENAME = "manifest.tsv"
CONTEXT_SETS_FILENAME = "sets.json"
TEMP_BUFFER_FILENAME = "temp_buffer.txt"
PROJECT_ROOT_MARKER = ".ctx-root"

# --- Default Set Names ---
DEFAULT_SET_NAME = "_all_"
NONE_SET_NAME = "_none_"

# Reserved identifiers that cannot be used as user-defined set names.
RESERVED_SET_NAMES = frozenset({DEFAULT_SET_NAME, NONE_SET_NAME})

# --- Default set query strings ---
# Sets are defined by a single query string in the unified query language.
DEFAULT_SET_QUERY = "*"          # matches every manifest entry
NONE_SET_QUERY = "NOT *"          # matches no manifest entries


# --- Safety limits (overridable via env) ---
def _int_env(name: str, default: int) -> int:
    try:
        v = os.environ.get(name)
        return int(v) if v else default
    except ValueError:
        return default

MAX_FILE_SIZE_BYTES = _int_env("CTX_MAX_FILE_BYTES", 10 * 1024 * 1024)   # 10 MiB per file
MAX_TOTAL_SIZE_BYTES = _int_env("CTX_MAX_TOTAL_BYTES", 50 * 1024 * 1024)  # 50 MiB total

# --- Debugging ---
DEBUG_ENABLED = os.environ.get("CTX_DEBUG") == "1"


class AppConfig(NamedTuple):
    """Paths and settings determined at application startup."""
    project_root: Optional[Path]
    ctx_dir: Path
    manifest_path: Path
    sets_config_path: Path
    temp_buffer_path: Path
    debug_enabled: bool
