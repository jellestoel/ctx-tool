# src/ctx/sets.py
import sys
import shutil
from pathlib import Path
from typing import List, Set, Optional, Dict, Tuple
import argparse

# Relative imports
from . import utils
from . import config
from . import main as main_module
from .config import AppConfig



def _parse_set_spec(spec_string: Optional[str]) -> str: # Return canonical string
    """
    Parses an include or exclude spec string (e.g., '+tag1 tag2', '-*', '*', '+')
    into its canonical string representation (e.g., '+ bar foo', '-*', '+*', '+').
    Assumes specs refer to tags or '*' wildcard only.
    Handles wildcard overrides: '+*' or '-*' ignore any trailing text.
    Returns the canonical spec string, or "" if input is None or empty.
    """
    if spec_string is None: return ""
    spec = spec_string.strip().strip("'\"")
    # utils.debug_print(f"Parsing spec string (stripped): '{spec}'")
    if not spec: return ""

    # --- Prioritize Wildcard Override ---
    # If it starts with +* or -*, ignore anything after it.
    if spec.startswith("+*"):
        # utils.debug_print(f"Detected '+*' prefix, returning '+*'")
        return "+*"
    if spec.startswith("-*"):
        # utils.debug_print(f"Detected '-*' prefix, returning '-*'")
        return "-*"
    # Handle standalone '*' as alias for '+*'
    if spec == "*":
        # utils.debug_print(f"Detected standalone '*', returning '+*'")
        return "+*"
    # --- End Wildcard Handling ---

    # --- Handle Standalone Prefixes ---
    if spec == "+":
        # utils.debug_print(f"Detected standalone '+', returning '+'")
        return "+"
    if spec == "-":
        # utils.debug_print(f"Detected standalone '-', returning '-'")
        return "-"
    # --- End Standalone Prefixes ---

    # --- Determine Prefix and Content for Tag-Based Specs ---
    prefix = ""
    content_str = ""

    if spec.startswith('+'):
        prefix = '+'
        content_str = spec[1:].strip()
    elif spec.startswith('-'):
        prefix = '-'
        content_str = spec[1:].strip()
    else:
        # Default prefix is '+' if none is specified
        prefix = '+'
        content_str = spec # The whole stripped spec is content

    # utils.debug_print(f"Determined prefix='{prefix}', content_str='{content_str}'")

    # --- Parse and Canonicalize Content (if any) ---
    if content_str:
        parsed_tags = utils.parse_tags(content_str)
        if parsed_tags:
            sorted_content = " ".join(sorted(list(parsed_tags)))
            canonical_spec = f"{prefix} {sorted_content}"
            # utils.debug_print(f"Parsed tags: {parsed_tags}, sorted='{sorted_content}', result='{canonical_spec}'")
            return canonical_spec
        else:
            # Content was present but parsed to nothing (e.g., "+   ", "foo , ,, bar")
            # In this case, the canonical form is just the prefix.
            # utils.debug_print(f"Content '{content_str}' parsed to empty set, returning prefix '{prefix}'")
            return prefix
    else:
        # No content string after stripping (e.g., input was "+ ", "- ", or just tags handled by default)
        # This case should technically be covered by the standalone checks earlier,
        # but as a fallback, return just the determined prefix.
        # utils.debug_print(f"No content string, returning prefix '{prefix}'")
        return prefix


def _read_sets_config(sets_config_path: Path) -> Dict[str, Tuple[str, str]]:
    """Reads the sets config file. Returns dict mapping name -> (inc_spec, exc_spec)."""
    definitions: Dict[str, Tuple[str, str]] = {}
    if not sets_config_path.is_file():
        return definitions

    try:
        lines = sets_config_path.read_text(encoding='utf-8').splitlines()
        for i, line in enumerate(lines):
            line = line.strip()
            if not line or config.SETS_DELIMITER not in line:
                continue # Skip empty or non-conforming lines

            parts = line.split(config.SETS_DELIMITER)
            if len(parts) < 1 or not parts[0].strip():
                print(f"Warning: Skipping malformed line {i+1} in sets config '{sets_config_path}': '{line}'", file=sys.stderr)
                continue

            name = parts[0].strip()
            # Use canonical spec parsing to store consistent values
            inc_spec = _parse_set_spec(parts[1].strip()) if len(parts) > 1 else ""
            exc_spec = _parse_set_spec(parts[2].strip()) if len(parts) > 2 else ""

            if name in definitions:
                 print(f"Warning: Duplicate set name '{name}' found on line {i+1} in sets config '{sets_config_path}'. Using last definition.", file=sys.stderr)

            definitions[name] = (inc_spec, exc_spec)

    except IOError as e:
        print(f"Warning: Could not read sets config file {sets_config_path}: {e}", file=sys.stderr)
    except Exception as e:
        print(f"Warning: Error processing sets config file {sets_config_path}: {e}", file=sys.stderr)

    return definitions

def _write_sets_config(sets_config_path: Path, definitions: Dict[str, Tuple[str, str]]):
    """Writes the set definitions to the file atomically, sorted by name."""
    temp_sets_path = sets_config_path.with_suffix(sets_config_path.suffix + ".tmp")
    lines_to_write: List[str] = []

    # Add default sets if they are missing, ensuring canonical format
    # This logic might be better placed elsewhere (e.g., ensure_defaults) but let's keep it simple for now
    all_spec = _parse_set_spec('+*')
    none_spec = _parse_set_spec('-*')
    if config.DEFAULT_SET_NAME not in definitions:
        definitions[config.DEFAULT_SET_NAME] = (all_spec, "")
    if config.NONE_SET_NAME not in definitions:
        definitions[config.NONE_SET_NAME] = ("", none_spec)


    for name, (inc_spec, exc_spec) in sorted(definitions.items()):
        # Format consistently using the parsed/canonical specs
        lines_to_write.append(f"{name}{config.SETS_DELIMITER}{inc_spec}{config.SETS_DELIMITER}{exc_spec}\n")

    try:
        with open(temp_sets_path, 'w', encoding='utf-8') as outfile:
            outfile.writelines(lines_to_write)

        shutil.move(str(temp_sets_path), str(sets_config_path))
        utils.debug_print(f"Sets config written successfully to {sets_config_path} with {len(lines_to_write)} entries.")

    except IOError as e:
        print(f"Error writing sets config file {sets_config_path}: {e}", file=sys.stderr)
        if temp_sets_path.exists():
            try: temp_sets_path.unlink()
            except OSError: pass
    except Exception as e:
        print(f"Unexpected error writing sets config: {e}", file=sys.stderr)
        if temp_sets_path.exists():
            try: temp_sets_path.unlink()
            except OSError: pass


def ensure_default_sets(sets_config_path: Path):
    """Ensures the default _all_ and _none_ sets exist in the config file."""
    # Read existing, let _write_sets_config handle adding defaults if missing
    definitions = _read_sets_config(sets_config_path)
    # Check if writing is necessary (only if defaults were actually missing)
    needs_write = (
        config.DEFAULT_SET_NAME not in definitions or
        config.NONE_SET_NAME not in definitions
    )
    if needs_write:
        utils.debug_print("Ensuring default sets...")
        _write_sets_config(sets_config_path, definitions) # Write back adds defaults


# --- Command Implementations ---

def cmd_set_define(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'set define' command."""
    utils.debug_print(f"Running cmd_set_define with args: {args}")
    main_module.ensure_ctx_dir(app_config)

    set_name = args.name
    if not set_name or set_name.isspace() or set_name == config.TEMP_TAG_SET_NAME:
         print(f"Error: Invalid or reserved set name '{set_name}'.", file=sys.stderr)
         sys.exit(1)

    # Parse the provided specs into their canonical string form
    # If a spec is not provided (is None), _parse_set_spec returns ""
    inc_spec_parsed = _parse_set_spec(args.include)
    exc_spec_parsed = _parse_set_spec(args.exclude)

    utils.debug_print(f"Defining set '{set_name}': Include='{inc_spec_parsed}', Exclude='{exc_spec_parsed}'")

    # Read current definitions
    definitions = _read_sets_config(app_config.sets_config_path)

    # Check if definition actually changes
    existing_def = definitions.get(set_name)
    new_def = (inc_spec_parsed, exc_spec_parsed)

    if existing_def == new_def:
        print(f"Set '{set_name}' definition unchanged.")
        # Ensure defaults still exist, just in case
        ensure_default_sets(app_config.sets_config_path)
        return

    # Update definition
    definitions[set_name] = new_def
    action = "Updating" if existing_def else "Adding new"
    print(f"{action} set '{set_name}': Include='{inc_spec_parsed}', Exclude='{exc_spec_parsed}'")

    # Write back all definitions (handles sorting and adding defaults)
    _write_sets_config(app_config.sets_config_path, definitions)


def cmd_set_list(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'set list' command."""
    utils.debug_print("Running cmd_set_list")
    main_module.ensure_ctx_dir(app_config)

    definitions = _read_sets_config(app_config.sets_config_path)

    if not definitions:
        print(f"(No sets defined in {app_config.sets_config_path})")
        # Optional: could still ensure defaults here if desired, but initialize_app should handle it.
        # ensure_default_sets(app_config.sets_config_path) # Re-read after ensuring
        # definitions = _read_sets_config(app_config.sets_config_path)
        # if not definitions: # Still no definitions means file couldn't be written perhaps
        #    return
        return # Exit if truly empty

    print(f"--- Defined Context Sets ({app_config.sets_config_path.name}) ---") # Use .name for filename only

    # Print sorted by name
    for name, (inc_spec, exc_spec) in sorted(definitions.items()):
        # Use the canonical specs directly as read/stored
        print(f"{name}{config.SETS_DELIMITER}{inc_spec}{config.SETS_DELIMITER}{exc_spec}")

    print("-----------------------------------------")


def cmd_set_remove(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'set remove' command."""
    utils.debug_print(f"Running cmd_set_remove with args: {args}")
    main_module.ensure_ctx_dir(app_config)

    set_name_to_remove = args.name

    # Prevent removing default sets
    if set_name_to_remove in [config.DEFAULT_SET_NAME, config.NONE_SET_NAME]:
        print(f"Error: Cannot remove default set '{set_name_to_remove}'.", file=sys.stderr)
        sys.exit(1)

    # Read current definitions
    definitions = _read_sets_config(app_config.sets_config_path)

    # Check if the set exists
    if set_name_to_remove not in definitions:
        print(f"Set '{set_name_to_remove}' not found, nothing to remove.")
        # Ensure defaults still exist, just in case file was empty/corrupt
        ensure_default_sets(app_config.sets_config_path)
        return

    # Remove the definition
    del definitions[set_name_to_remove]
    print(f"Removing set '{set_name_to_remove}'...")

    # Write back the modified definitions (also ensures defaults exist)
    _write_sets_config(app_config.sets_config_path, definitions)

    print(f"Set '{set_name_to_remove}' removed successfully.")


def cmd_clear(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'clear' command."""
    utils.debug_print("Running cmd_clear")

    manifest_p = app_config.manifest_path
    sets_p = app_config.sets_config_path
    temp_p = app_config.temp_buffer_path # Although we don't explicitly clear it, mention it

    warning_msg = (
        f"\nWARNING: This will permanently delete the content of:\n"
        f"  Manifest: {manifest_p}\n"
        f"  Sets Config: {sets_p}\n"
        # f"It will also clear the temp buffer: {temp_p}\n\n" # Clearing temp isn't essential
        f"\nThis action cannot be undone.\n"
        f"Continue? [y/N] "
    )

    try:
        # Flush stdout/stderr to ensure message appears before input prompt
        sys.stdout.flush()
        sys.stderr.flush()
        confirm = input(warning_msg)
    except EOFError: # Handle non-interactive environments (e.g., piping)
        print("\nNon-interactive mode detected or input closed. Aborting clear.", file=sys.stderr)
        sys.exit(1) # Exit with error code
    except KeyboardInterrupt:
         print("\nOperation cancelled by user.", file=sys.stderr)
         sys.exit(1) # Exit with error code


    if confirm.lower() not in ['y', 'yes']:
        print("Aborted.")
        return # Exit normally

    print("Clearing manifest and context set definitions...")
    cleared_manifest = False
    cleared_sets = False
    errors_occurred = False

    try:
        # Write empty strings to clear files
        # Check existence first to avoid unnecessary writes? Or just write? Write is simpler.
        manifest_p.write_text("", encoding='utf-8')
        utils.debug_print(f"Cleared {manifest_p}")
        cleared_manifest = True
    except IOError as e:
        print(f"Error clearing manifest file {manifest_p}: {e}", file=sys.stderr)
        errors_occurred = True
    except Exception as e:
        print(f"Unexpected error clearing manifest file {manifest_p}: {e}", file=sys.stderr)
        errors_occurred = True

    try:
        sets_p.write_text("", encoding='utf-8')
        utils.debug_print(f"Cleared {sets_p}")
        cleared_sets = True
    except IOError as e:
        print(f"Error clearing sets config file {sets_p}: {e}", file=sys.stderr)
        errors_occurred = True
    except Exception as e:
        print(f"Unexpected error clearing sets config file {sets_p}: {e}", file=sys.stderr)
        errors_occurred = True

    # Optionally clear temp buffer - less critical as it's rebuilt on demand
    # try:
    #     if temp_p.exists():
    #         temp_p.write_text("", encoding='utf-8')
    #         utils.debug_print(f"Cleared {temp_p}")
    # except Exception as e:
    #      print(f"Warning: Could not clear temp buffer {temp_p}: {e}", file=sys.stderr)
    #      # Don't treat failure to clear temp buffer as a critical error

    # Re-ensure default sets exist in the now-empty config file
    if cleared_sets: # Only try if we successfully cleared the file
        try:
            print("Recreating default sets (_all_, _none_)...")
            ensure_default_sets(sets_p) # This reads and writes back
        except Exception as e:
            print(f"Error recreating default sets in {sets_p}: {e}", file=sys.stderr)
            errors_occurred = True

    # Final status message
    if cleared_manifest and cleared_sets and not errors_occurred:
        print("Manifest and sets config cleared successfully.")
    else:
        print("Clear operation finished with errors.")
        sys.exit(1) # Exit with error status

