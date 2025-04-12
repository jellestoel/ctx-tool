# src/ctx/main.py
import sys
import os
from pathlib import Path
from typing import NamedTuple, Optional

# Use relative imports within the package
from . import cli
from . import config
from . import utils
from . import sets
from .config import AppConfig

# Import set functions later when needed for ensure_defaults


def initialize_app() -> Optional[AppConfig]:
    """Finds project root, sets up paths, ensures directories/files exist."""
    project_root = utils.find_project_root()
    effective_root = project_root if project_root else Path.cwd() # Use CWD if no root found

    # Determine where the .ctx directory should be
    if project_root:
        print(f"Project root identified at: {project_root}", file=sys.stderr)
    else:
        print(f"Warning: No project root (.git or {config.PROJECT_ROOT_MARKER}) found. "
              f"Using current directory: {effective_root}", file=sys.stderr)

    # Construct ctx_dir using effective_root
    ctx_dir = effective_root / config.CTX_SUBDIR_NAME
    print(f"Using context directory: {ctx_dir}", file=sys.stderr)

    # Ensure the .ctx directory exists
    try:
        ctx_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"Critical Error: Could not create context directory {ctx_dir}: {e}", file=sys.stderr)
        return None # Cannot proceed

    # Define core file paths using constants from config
    manifest_path = ctx_dir / config.MANIFEST_FILENAME
    sets_config_path = ctx_dir / config.CONTEXT_SETS_FILENAME
    temp_buffer_path = ctx_dir / config.TEMP_BUFFER_FILENAME

    # Ensure core files exist (touch them)
    try:
        manifest_path.touch(exist_ok=True)
        sets_config_path.touch(exist_ok=True)
    except OSError as e:
         print(f"Warning: Could not touch core config file in {ctx_dir}: {e}", file=sys.stderr)


    try:
        sets.ensure_default_sets(sets_config_path)
    except Exception as e:
         # Catch potential errors during ensure_default_sets itself
         print(f"Warning: Failed to ensure default sets in {sets_config_path}: {e}", file=sys.stderr)

    # Return the configuration object
    return AppConfig(
        project_root=project_root, # Store actual root (None if not found)
        ctx_dir=ctx_dir,
        manifest_path=manifest_path,
        sets_config_path=sets_config_path,
        temp_buffer_path=temp_buffer_path,
        debug_enabled=config.DEBUG_ENABLED # Pass debug status
    )

def main_func():
    """Main entry point for the ctx command."""
    if config.DEBUG_ENABLED:
        utils.debug_print(f"Starting ctx-tool with args: {sys.argv}")

    app_config = initialize_app()

    if app_config is None:
        sys.exit(2) # Initialization failed

    try:
        cli.parse_and_run(app_config)
        sys.exit(0) # Success
    except Exception as e:
        # Catch unexpected errors during command execution
        print(f"\nAn unexpected error occurred: {e}", file=sys.stderr)
        if config.DEBUG_ENABLED:
           import traceback
           traceback.print_exc()
        sys.exit(1) # General runtime error

if __name__ == "__main__":
    main_func()
