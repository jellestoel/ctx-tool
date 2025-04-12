# src/ctx/context.py
import sys
from pathlib import Path
from typing import List, Set, Optional, Dict, Tuple
import argparse

# Relative imports
from . import utils
from . import config
from .config import AppConfig
from . import manifest # Need to read the manifest
from . import sets    # Need to read set definitions


def cmd_list_files(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'list files' command."""
    utils.debug_print(f"Running cmd_list_files with args: {args}")

    # Resolve the files using the core logic
    # Get arguments safely using getattr as validation is done in cli.py
    set_name = getattr(args, 'set_name', None)
    include_spec = getattr(args, 'include_spec', None)
    exclude_spec = getattr(args, 'exclude_spec', None)

    resolved_files = resolve_context_files(
        app_config,
        set_name=set_name,
        include_spec=include_spec,
        exclude_spec=exclude_spec
    )

    # Determine header based on target
    target_description = ""
    if set_name:
        target_description = f"Set '{set_name}'"
    elif include_spec:
        target_description = f"Filters (Inc='{include_spec}'"
        if exclude_spec:
            target_description += f", Exc='{exclude_spec}'"
        target_description += ")"
    # This else should not be reached due to CLI validation
    else: target_description = "Unknown Target"

    print(f"--- Files Included by {target_description} ---")

    if not resolved_files:
        print("(No files match the specified criteria)")
    else:
        for abs_path in resolved_files:
            # Use display helper for output
            display_path = utils.get_relative_path_for_display(abs_path, app_config.project_root)
            print(display_path)

    print("------------------------------------------")


def get_set_definition(set_name: str, sets_config_path: Path) -> Optional[Tuple[str, str]]:
    """
    Retrieves the include and exclude specs for a given set name.
    Returns (inc_spec, exc_spec) tuple or None if set not found.
    """
    utils.debug_print(f"Getting definition for set '{set_name}' from {sets_config_path}")
    all_definitions = sets._read_sets_config(sets_config_path) # Use helper from sets module
    definition = all_definitions.get(set_name)
    if definition is None:
        utils.debug_print(f"Set '{set_name}' not found in definitions.")
    else:
        utils.debug_print(f"Found definition for '{set_name}': Inc='{definition[0]}', Exc='{definition[1]}'")
    return definition


def resolve_context_files(
    app_config: AppConfig,
    set_name: Optional[str] = None,
    include_spec: Optional[str] = None,
    exclude_spec: Optional[str] = None
) -> List[Path]:
    """
    Resolves a list of absolute file paths based on a set name or ad-hoc filter specs.

    Args:
        app_config: The application configuration containing paths.
        set_name: The name of the pre-defined set to use.
        include_spec: Ad-hoc include specification (e.g., '+tag1', '+*').
        exclude_spec: Ad-hoc exclude specification (e.g., '-tag2', '-*').

    Returns:
        A sorted list of absolute Path objects matching the criteria.
        Returns an empty list if criteria match nothing or on error.
    """
    utils.debug_print(f"Resolving context files: set='{set_name}', inc='{include_spec}', exc='{exclude_spec}'")

    inc_spec_final: str = ""
    exc_spec_final: str = ""
    target_description = "ad-hoc filters" # For logging

    if set_name:
        # Use definition from named set
        target_description = f"set '{set_name}'"
        definition = get_set_definition(set_name, app_config.sets_config_path)
        if definition is None:
            print(f"Error: Set '{set_name}' not defined in {app_config.sets_config_path.name}.", file=sys.stderr)
            # TODO: List available sets?
            return [] # Return empty list if set not found
        inc_spec_final, exc_spec_final = definition
        utils.debug_print(f"Using definition from {target_description}: Inc='{inc_spec_final}', Exc='{exc_spec_final}'")
    elif include_spec is not None:
        # Use ad-hoc filters provided
        # Parse them into canonical form
        inc_spec_final = sets._parse_set_spec(include_spec) # Use helper from sets
        exc_spec_final = sets._parse_set_spec(exclude_spec) # Will be "" if exclude_spec is None
        utils.debug_print(f"Using {target_description}: Inc='{inc_spec_final}', Exc='{exc_spec_final}'")
    else:
        # This case should be prevented by CLI validation (need either set_name or include_spec)
        print("Error: Cannot resolve files without a set name or include specification.", file=sys.stderr)
        return []

    # Read the manifest entries (absolute paths -> tags)
    manifest_entries = manifest._read_manifest(app_config.manifest_path, app_config.project_root)
    if not manifest_entries:
        utils.debug_print("Manifest is empty, cannot resolve any files.")
        return []

    # --- Apply Include/Exclude Logic ---
    # Based on original CtxManager._get_files_for_set logic

    # 1. Parse the final specs into tags/flags
    inc_prefix = ""
    inc_tags_str = ""
    if inc_spec_final.startswith('+*'): inc_prefix = '+*'
    elif inc_spec_final.startswith('+'): inc_prefix = '+'
    if inc_prefix: inc_tags_str = inc_spec_final[len(inc_prefix):].strip()

    exc_prefix = ""
    exc_tags_str = ""
    if exc_spec_final.startswith('-*'): exc_prefix = '-*'
    elif exc_spec_final.startswith('-'): exc_prefix = '-'
    if exc_prefix: exc_tags_str = exc_spec_final[len(exc_prefix):].strip()

    include_all = (inc_prefix == '+*')
    exclude_all = (exc_prefix == '-*')
    include_untagged_only = (inc_prefix == '+' and not inc_tags_str)
    exclude_untagged_only = (exc_prefix == '-' and not exc_tags_str)

    include_tags = utils.parse_tags(inc_tags_str) if inc_tags_str else set()
    exclude_tags = utils.parse_tags(exc_tags_str) if exc_tags_str else set()

    utils.debug_print(f"Applying filter logic:")
    utils.debug_print(f"  Include: all={include_all}, untagged_only={include_untagged_only}, tags={include_tags}")
    utils.debug_print(f"  Exclude: all={exclude_all}, untagged_only={exclude_untagged_only}, tags={exclude_tags}")


    # 2. Initial Include Pass
    intermediate_files: Dict[Path, Set[str]] = {} # Store path -> tags mapping
    for abs_path, current_tags in manifest_entries.items():
        include_this = False
        if include_all:
            include_this = True
        elif include_untagged_only:
            include_this = not current_tags
        elif include_tags:
            # Include if *any* of the specified include tags match the file's tags
            if include_tags.intersection(current_tags):
                include_this = True
        # If no include spec provided (inc_spec_final == ""), nothing matches by default

        if include_this:
            intermediate_files[abs_path] = current_tags
            utils.debug_print(f"  Included (pre-exclude): {abs_path} (tags: {current_tags})")


    # 3. Exclude Pass
    final_files_paths: List[Path] = []
    if exclude_all:
        utils.debug_print("Exclude all enabled, final list is empty.")
        return [] # Shortcut if excluding all

    for abs_path, current_tags in intermediate_files.items():
        exclude_this = False
        if exclude_untagged_only:
            exclude_this = not current_tags
        elif exclude_tags:
            # Exclude if *any* of the specified exclude tags match the file's tags
            if exclude_tags.intersection(current_tags):
                exclude_this = True

        if not exclude_this:
            final_files_paths.append(abs_path)
            utils.debug_print(f"  Kept (post-exclude): {abs_path}")
        else:
             utils.debug_print(f"  Excluded: {abs_path} (tags: {current_tags})")


    # 4. Sort and Return
    final_files_paths.sort()
    utils.debug_print(f"Resolved {len(final_files_paths)} files for {target_description}.")
    return final_files_paths
