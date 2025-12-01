# src/ctx/manifest.py
import glob as glob_lib # Use alias
import shutil
from pathlib import Path
from typing import List, Set, Optional, Dict, Tuple
import sys
import argparse

# Relative imports from within the ctx package
from . import utils
from . import config
from . import main as main_module
from .config import AppConfig # Import the config holder


def cmd_list_tags(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'list tags' command."""
    utils.debug_print("Running cmd_list_tags")

    # Read all entries to collect tags
    all_entries = _read_manifest(app_config.manifest_path)
    if not all_entries:
        print("(Manifest is empty or could not be read, no tags to list)")
        return

    all_tags: Set[str] = set()
    for tags in all_entries.values():
        all_tags.update(tags)

    print(f"--- Unique Tags in Manifest ({app_config.manifest_path.name}) ---")

    if not all_tags:
        print("(No tags found in manifest entries)")
    else:
        # Print sorted tags, one per line
        for tag in sorted(list(all_tags)):
            print(tag)

    print("---------------------------------------------")


def _read_manifest(manifest_path: Path, project_root_override: Optional[Path] = None) -> Dict[Path, Set[str]]:
    """Reads the manifest file and returns a dict mapping absolute paths to tag sets."""
    entries: Dict[Path, Set[str]] = {}
    if not manifest_path.is_file():
        return entries # Return empty if no manifest exists

    try:
        lines = manifest_path.read_text(encoding='utf-8').splitlines()
        project_root = project_root_override if project_root_override is not None else utils.find_project_root()

        for i, line in enumerate(lines):
            line = line.strip()
            if not line:
                continue

            path_str: str
            tags_str: str = ""
            if config.MANIFEST_DELIMITER in line:
                parts = line.split(config.MANIFEST_DELIMITER, 1)
                path_str = parts[0].strip()
                tags_str = parts[1].strip() if len(parts) > 1 else ""
            else:
                # Line contains only path, treat as untagged
                path_str = line

            if not path_str:
                utils.debug_print(f"Skipping empty path string on manifest line {i+1}")
                continue

            try:
                # Resolve the path found in the manifest relative to project root (if found) or CWD
                abs_path = utils.resolve_manifest_path(path_str, project_root)
                tags = utils.parse_tags(tags_str)
                entries[abs_path] = tags
            except Exception as e:
                print(f"Warning: Skipping malformed or unresolvable line {i+1} in manifest '{manifest_path}': '{line}'. Error: {e}", file=sys.stderr)

    except IOError as e:
        print(f"Warning: Could not read manifest file {manifest_path}: {e}", file=sys.stderr)
    except Exception as e: # Catch other potential errors
        print(f"Warning: Error processing manifest file {manifest_path}: {e}", file=sys.stderr)

    return entries

def _write_manifest(manifest_path: Path, entries: Dict[Path, Set[str]], project_root: Optional[Path]):
    """Writes the manifest entries to the file atomically, sorted by relative path."""
    temp_manifest_path = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    lines_to_write: List[str] = []

    # Sort entries based on the path we will store (relative if possible)
    def get_sort_key(item: Tuple[Path, Set[str]]) -> str:
        abs_path, _ = item
        path_to_store = utils.get_relative_path_for_storage(abs_path, project_root)
        return str(path_to_store)

    sorted_items = sorted(entries.items(), key=get_sort_key)

    for abs_path, tags in sorted_items:
        path_to_store = utils.get_relative_path_for_storage(abs_path, project_root)
        tags_str = " ".join(sorted(list(tags)))
        # Use delimiter only if tags exist
        if tags:
            lines_to_write.append(f"{path_to_store}{config.MANIFEST_DELIMITER}{tags_str}\n")
        else:
            lines_to_write.append(f"{path_to_store}\n")

    try:
        with open(temp_manifest_path, 'w', encoding='utf-8') as outfile:
            outfile.writelines(lines_to_write)

        # Atomic replace (on most OSes)
        shutil.move(str(temp_manifest_path), str(manifest_path))
        utils.debug_print(f"Manifest written successfully to {manifest_path} with {len(lines_to_write)} entries.")

    except IOError as e:
        print(f"Error writing manifest file {manifest_path}: {e}", file=sys.stderr)
        # Clean up temp file if it exists
        if temp_manifest_path.exists():
            try:
                temp_manifest_path.unlink()
            except OSError:
                pass
    except Exception as e:
        print(f"Unexpected error writing manifest: {e}", file=sys.stderr)
        if temp_manifest_path.exists():
            try:
                temp_manifest_path.unlink()
            except OSError:
                pass


def _update_manifest(manifest_path: Path, project_root: Optional[Path], updates: Dict[Path, Optional[Set[str]]]):
    """
    Safely updates the manifest file with new entries or tag updates.
    Reads existing entries, applies updates, and writes back atomically.
    `updates`: Dict mapping absolute paths to:
        - A set of tags: Add or update the file with these tags.
        - None: Remove the file entry.
    Returns: Tuple (added_count, updated_count, removed_count)
    """
    # Use file locking? For a CLI tool usually run by one user, atomic write is often sufficient.
    # If concurrent access becomes a concern, locking could be added.

    added_count = 0
    updated_count = 0
    removed_count = 0

    # 1. Read current state
    current_entries = _read_manifest(manifest_path, project_root) # Use passed root
    # original_keys = set(current_entries.keys()) # Not needed currently

    # 2. Apply updates
    changed = False # Track if any actual change occurred
    for abs_path, new_tags_or_none in updates.items():
        path_exists_in_manifest = abs_path in current_entries

        if new_tags_or_none is None: # Request to remove
            if path_exists_in_manifest:
                del current_entries[abs_path]
                removed_count += 1
                changed = True # Mark change
                utils.debug_print(f"Manifest: Marking for removal: {abs_path}")
            else:
                 utils.debug_print(f"Manifest: Request to remove non-existent file: {abs_path}")
        else: # Request to add or update tags
            new_tags = new_tags_or_none
            if path_exists_in_manifest:
                # Check if tags actually changed
                if current_entries[abs_path] != new_tags:
                    current_entries[abs_path] = new_tags
                    updated_count += 1
                    changed = True # Mark change
                    utils.debug_print(f"Manifest: Marking for update: {abs_path} -> {new_tags}")
                else:
                    utils.debug_print(f"Manifest: No tag change needed for: {abs_path}")
            else:
                current_entries[abs_path] = new_tags
                added_count += 1
                changed = True # Mark change
                utils.debug_print(f"Manifest: Marking for addition: {abs_path} -> {new_tags}")

    # 3. Write back if changes were made
    if changed: # Use the 'changed' flag now
        utils.debug_print(f"Manifest changes detected (A:{added_count}, U:{updated_count}, R:{removed_count}). Writing updates.")
        _write_manifest(manifest_path, current_entries, project_root)
    else:
        utils.debug_print("No manifest changes detected.")

    return added_count, updated_count, removed_count


# --- Command Implementation ---
def cmd_manifest_add(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'manifest add' command, including directory recursion."""
    utils.debug_print(f"Running cmd_manifest_add with args: {args}")
    main_module.ensure_ctx_dir(app_config)

    tags_to_apply: Set[str] = set()
    if args.tags:
        tags_to_apply.update(args.tags)
        utils.debug_print(f"Applying tags: {tags_to_apply}")

    # --- Stage 1: Collect Initial Potential Items (Files, Dirs, Patterns) ---
    items_to_process_input: List[str] = []
    source_description = "Unified input list"

    # Handle unified 'files' argument which can be files, dirs, or globs
    if args.files:
        for item in args.files:
            if any(char in item for char in ['*', '?', '[']):
                # Treat as glob
                utils.debug_print(f"Expanding glob pattern: '{item}'")
                try:
                    glob_results = glob_lib.glob(str(Path.cwd() / item), recursive=True)
                    if not glob_results:
                         print(f"Warning: Glob pattern '{item}' matched no files.", file=sys.stderr)
                    items_to_process_input.extend(glob_results)
                except Exception as e:
                    print(f"Error processing glob pattern '{item}': {e}", file=sys.stderr)
            else:
                # Treat as explicit file/dir path
                items_to_process_input.append(item)
    
    # Fallback for legacy args if any (though cli.py removed them)
    if getattr(args, 'pattern', None):
         try:
            glob_results = glob_lib.glob(str(Path.cwd() / args.pattern), recursive=True)
            items_to_process_input.extend(glob_results)
         except Exception: pass

    if not items_to_process_input:
        print("Error: No files, directories, or patterns found to process.", file=sys.stderr)
        return

    # --- Stage 2: Resolve Inputs and Expand Directories ---
    # This set will hold the absolute paths of all potential *files* to consider
    final_file_paths_to_consider: Set[Path] = set()
    processed_input_count = 0
    directories_scanned = 0
    skipped_explicit_non_files = 0
    items_found_in_dirs = 0

    unique_initial_paths: Set[Path] = set()
    for item_str in items_to_process_input:
        # Resolve relative to CWD first, as glob/user input usually is
        abs_path = utils.get_absolute_path(item_str)
        unique_initial_paths.add(abs_path)

    print(f"Resolving {len(unique_initial_paths)} unique initial path(s)...")

    for abs_path in sorted(list(unique_initial_paths)):
        processed_input_count += 1
        display_path_initial = utils.get_relative_path_for_display(abs_path, app_config.project_root)

        if abs_path.is_dir():
            directories_scanned += 1
            print(f"Scanning directory: {display_path_initial}...")
            found_count_this_dir = 0
            try:
                for sub_item_path in abs_path.rglob('*'):
                     # Important: Only add if the sub-item is actually a file
                     if sub_item_path.is_file():
                         # Resolve again to ensure absolute path consistency
                         final_file_paths_to_consider.add(sub_item_path.resolve(strict=False))
                         found_count_this_dir += 1
                     # else: # Optionally log skipping sub-directories found by rglob
                     #    utils.debug_print(f"  Skipping non-file item in directory scan: {sub_item_path}")
                utils.debug_print(f"  Found {found_count_this_dir} potential file(s) in {display_path_initial}")
                items_found_in_dirs += found_count_this_dir
            except Exception as e:
                 print(f"Warning: Error scanning directory {display_path_initial}: {e}", file=sys.stderr)

        elif abs_path.is_file():
            # It's an explicitly provided file, add it directly
             final_file_paths_to_consider.add(abs_path)
             utils.debug_print(f"Adding explicit file: {display_path_initial}")

        else:
            # It's not a file, not a directory.
            # Could be a broken symlink, non-existent path, etc.
            if abs_path.exists(): # Exists but isn't file/dir we handle
                 print(f"Skipping non-file/non-directory path: {display_path_initial}", file=sys.stderr)
                 skipped_explicit_non_files += 1
            else: # Doesn't exist - add it to manifest anyway as requested by user
                 print(f"Warning: Explicit path '{display_path_initial}' not found. Adding to manifest anyway.", file=sys.stderr)
                 final_file_paths_to_consider.add(abs_path) # Keep abs path

    if not final_file_paths_to_consider:
         print("No files found to add after resolving inputs and scanning directories.")
         return

    # --- Stage 3: Filter Files and Prepare Manifest Updates ---
    manifest_updates: Dict[Path, Optional[Set[str]]] = {}
    skipped_ignored = 0
    files_processed_count = 0

    print(f"Processing {len(final_file_paths_to_consider)} potential file path(s) for manifest addition...")

    # Check git availability once before the loop
    utils._check_git_availability(app_config.project_root)

    for abs_filepath in sorted(list(final_file_paths_to_consider)):
        files_processed_count += 1
        display_path = utils.get_relative_path_for_display(abs_filepath, app_config.project_root)

        # Check gitignore status
        # We check existence implicitly via is_file() earlier for dirs/found files.
        # Need to handle the non-existent explicit path case - don't check gitignore for it.
        if not args.no_ignore and abs_filepath.exists(): # Only check ignore if file exists
            if utils.is_file_gitignored(abs_filepath, app_config.project_root):
                utils.debug_print(f"Skipping gitignored file: {display_path}")
                skipped_ignored += 1
                continue # Skip to the next file

        # If we reached here, the file should be added/updated
        manifest_updates[abs_filepath] = tags_to_apply
        # Debug print moved to _update_manifest for add/update distinction

    # --- Stage 4: Apply Updates and Summarize ---
    if not manifest_updates:
        print("No files eligible for adding to manifest after filtering (e.g., gitignore).")
        # Add more details from counts?
        if skipped_ignored > 0: print(f" - Skipped (gitignored): {skipped_ignored}")
        return

    added, updated, _ = _update_manifest(app_config.manifest_path, app_config.project_root, manifest_updates)

    # Print Summary
    print(f"\nManifest Add Summary:")
    print(f"- Source: {source_description}")
    print(f"- Initial unique paths resolved: {len(unique_initial_paths)}")
    if directories_scanned > 0: print(f"- Directories scanned: {directories_scanned} (found {items_found_in_dirs} potential files)")
    if skipped_explicit_non_files > 0: print(f"- Skipped explicit non-file/non-dir paths: {skipped_explicit_non_files}")
    print(f"- Total potential files considered: {len(final_file_paths_to_consider)}")
    if skipped_ignored > 0: print(f"- Skipped final files (gitignored): {skipped_ignored}")
    print(f"- Added new entries to manifest: {added}")
    print(f"- Updated existing entries (tags changed): {updated}")
    no_change = len(manifest_updates) - added - updated
    if no_change > 0:
        print(f"- No change (already present with same tags): {no_change}")


def cmd_manifest_list(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'manifest list' command."""
    utils.debug_print(f"Running cmd_manifest_list with args: {args}")
    main_module.ensure_ctx_dir(app_config)

    # Read all entries first
    all_entries = _read_manifest(app_config.manifest_path, app_config.project_root)
    if not all_entries:
        print("(Manifest is empty or could not be read)")
        return

    # --- Apply Filters ---
    filtered_entries: Dict[Path, Set[str]] = {}
    filter_tags: Optional[Set[str]] = None
    if args.tags:
        # args.tags might be a single string or list depending on nargs in cli.py
        # Let's assume cli.py uses nargs='+' for consistency
        if isinstance(args.tags, list):
            filter_tags = set(args.tags)
        elif isinstance(args.tags, str): # Fallback if nargs wasn't used (should be)
             filter_tags = utils.parse_tags(args.tags)
        else:
            print("Warning: Unexpected type for --tags argument.", file=sys.stderr)
            filter_tags = set() # Default to empty set on error
        utils.debug_print(f"Filtering manifest list for files matching ALL tags: {filter_tags}")

    if args.untagged and filter_tags:
        print("Error: Cannot use --tags and --untagged flags simultaneously.", file=sys.stderr)
        sys.exit(1)


    for abs_path, tags in all_entries.items():
        keep = True
        # Apply --tags filter (must match ALL specified tags)
        if filter_tags:
            if not filter_tags.issubset(tags):
                keep = False

        # Apply --untagged filter
        if args.untagged:
            if tags: # Keep only if the tag set is empty
                keep = False

        if keep:
            filtered_entries[abs_path] = tags

    if not filtered_entries:
        if filter_tags:
             print(f"(No manifest entries match ALL tags: {', '.join(sorted(filter_tags))})")
        elif args.untagged:
             print("(No untagged files found in manifest)")
        else:
             # This case shouldn't happen if all_entries was not empty
             print("(No entries matched filters - unexpected)")
        return

    # --- Prepare Output ---
    output_lines: List[str] = []
    # Sort by relative path for display
    def get_display_sort_key(item: Tuple[Path, Set[str]]) -> str:
        abs_path, _ = item
        path_to_display = utils.get_relative_path_for_display(abs_path, app_config.project_root)
        return str(path_to_display)

    sorted_items = sorted(filtered_entries.items(), key=get_display_sort_key)

    # Determine header based on filtering
    header = "--- All Files Tracked in Manifest ---"
    if filter_tags:
        header = f"--- Files Matching ALL Tags: {', '.join(sorted(filter_tags))} ---"
    elif args.untagged:
        header = "--- Untagged Files in Manifest ---"

    print(header)

    for abs_path, tags in sorted_items:
        path_to_display = utils.get_relative_path_for_display(abs_path, app_config.project_root)
        tags_str = " ".join(sorted(list(tags)))
        # Use delimiter only if tags exist
        if tags:
            output_lines.append(f"{path_to_display}{config.MANIFEST_DELIMITER}{tags_str}")
        else:
            output_lines.append(str(path_to_display))

    print("\n".join(output_lines))
    print("------------------------------------")


def cmd_manifest_remove(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'manifest remove' command."""
    utils.debug_print(f"Running cmd_manifest_remove with args: {args}")
    main_module.ensure_ctx_dir(app_config)

    files_or_patterns_to_remove = args.files_or_patterns # This is a list
    if not files_or_patterns_to_remove:
        print("No file paths or patterns specified for removal.", file=sys.stderr)
        return

    # 1. Read the current manifest
    current_entries = _read_manifest(app_config.manifest_path, app_config.project_root)
    if not current_entries:
        print("(Manifest is empty or could not be read, nothing to remove)")
        return

    # 2. Identify absolute paths to mark for removal
    paths_to_remove: Set[Path] = set()
    patterns_used: List[str] = []
    paths_from_input: List[str] = []

    # Separate patterns from direct paths
    for item in files_or_patterns_to_remove:
        if "*" in item or "?" in item or "[" in item: # Basic glob pattern check
             patterns_used.append(item)
        else:
             paths_from_input.append(item)

    # Resolve direct paths provided
    for path_str in paths_from_input:
        abs_path = utils.get_absolute_path(path_str)
        paths_to_remove.add(abs_path)
        utils.debug_print(f"Marking direct path for removal check: {abs_path}")

    # Expand patterns against the *manifest entries*, not the filesystem directly
    # This ensures we only try to remove things actually tracked.
    if patterns_used:
        manifest_abs_paths = set(current_entries.keys())
        matched_by_pattern = 0
        for pattern in patterns_used:
             utils.debug_print(f"Checking pattern '{pattern}' against manifest paths...")
             # Note: fnmatch might be better than glob here if we only match filenames?
             # But glob handles directory structures better if patterns include `/`.
             # We need to be careful how patterns match relative vs absolute stored paths.
             # Let's match against the absolute paths from the manifest.
             pattern_matched_this_run = 0
             # Use pathlib's match - requires path object, matches from right by default
             # We need to check if the absolute path matches the pattern relative to CWD or root
             # This is tricky. Let's try matching the pattern against the *stored* relative path first
             # If stored path is absolute, match against that.

             temp_matched_paths : Set[Path] = set()
             for abs_path in manifest_abs_paths:
                 # Get the path representation that would be stored or compared
                 path_representation = utils.get_relative_path_for_storage(abs_path, app_config.project_root)
                 try:
                     # Use Path.glob matching relative to project root if possible, else CWD
                     match_root = app_config.project_root if app_config.project_root else Path.cwd()
                     # Need to construct the path relative to the match_root for glob to work correctly?
                     # Or maybe just use fnmatch directly on the string representation?
                     # Let's try Path.match first on the relative representation
                     if Path(str(path_representation)).match(pattern):
                         temp_matched_paths.add(abs_path)
                         utils.debug_print(f"  Pattern '{pattern}' matched manifest path: {path_representation} ({abs_path})")

                 except Exception as e:
                      utils.debug_print(f"Error matching pattern '{pattern}' against path '{path_representation}': {e}")

             if not temp_matched_paths:
                 print(f"Warning: Pattern '{pattern}' did not match any paths currently in the manifest.", file=sys.stderr)
             else:
                  matched_by_pattern += len(temp_matched_paths)
                  paths_to_remove.update(temp_matched_paths)

        if matched_by_pattern > 0:
             print(f"Identified {matched_by_pattern} manifest entries via pattern(s).")


    if not paths_to_remove:
        print("No specified files or matching patterns found in the manifest for removal.")
        return

    # 3. Prepare updates for _update_manifest
    manifest_updates: Dict[Path, Optional[Set[str]]] = {}
    actual_removals_count = 0
    not_found_count = 0

    for abs_path in paths_to_remove:
        # Check if the path (resolved from input/pattern) is actually in the current manifest keys
        if abs_path in current_entries:
            manifest_updates[abs_path] = None # Signal removal to _update_manifest
            actual_removals_count +=1
        else:
            # This could happen if a direct path was given that wasn't tracked
            # or if pattern matching logic has quirks.
            display_path = utils.get_relative_path_for_display(abs_path, app_config.project_root)
            if str(abs_path) not in files_or_patterns_to_remove: # Only warn if not explicitly listed
                 utils.debug_print(f"Path identified for removal '{display_path}' not found in manifest (perhaps already removed or pattern mismatch?).")
            else:
                 print(f"Warning: Path '{display_path}' specified for removal was not found in the manifest.", file=sys.stderr)
            not_found_count +=1

    if not manifest_updates:
         print("No matching files found in the manifest to remove.")
         return # Nothing to actually remove

    # 4. Apply updates
    print(f"Attempting to remove {len(manifest_updates)} entries from manifest...")
    _, _, removed_count = _update_manifest(
        app_config.manifest_path,
        app_config.project_root,
        manifest_updates
    )

    # 5. Print summary
    print("\nManifest Remove Summary:")
    print(f"- Items specified: {len(files_or_patterns_to_remove)}")
    if patterns_used: print(f"- Patterns used: {len(patterns_used)}")
    if paths_from_input: print(f"- Direct paths specified: {len(paths_from_input)}")
    print(f"- Entries removed: {removed_count}")
    if not_found_count > 0 : print(f"- Specified/Matched items not found in manifest: {not_found_count}")

    if removed_count != actual_removals_count:
         utils.debug_print(f"Mismatch: planned removals ({actual_removals_count}) vs actual ({removed_count})")



def _find_manifest_files_by_spec(
    files_or_patterns: List[str],
    current_entries: Dict[Path, Set[str]],
    app_config: AppConfig
) -> Set[Path]:
    """Helper to find absolute paths in the manifest matching given paths/patterns."""
    matched_abs_paths: Set[Path] = set()
    patterns_used: List[str] = []
    paths_from_input: List[str] = []

    # Separate patterns from direct paths
    for item in files_or_patterns:
        if "*" in item or "?" in item or "[" in item: # Basic glob pattern check
            patterns_used.append(item)
        else:
            paths_from_input.append(item)

    # Resolve direct paths provided and check if they are in the manifest
    for path_str in paths_from_input:
        abs_path = utils.get_absolute_path(path_str)
        if abs_path in current_entries:
            matched_abs_paths.add(abs_path)
            utils.debug_print(f"Found direct path in manifest: {abs_path}")
        else:
             display_path = utils.get_relative_path_for_display(abs_path, app_config.project_root)
             print(f"Warning: Specified file '{display_path}' not found in manifest.", file=sys.stderr)


    # Expand patterns against the manifest entries
    if patterns_used:
        manifest_abs_paths = set(current_entries.keys())
        matched_by_pattern_total = 0
        for pattern in patterns_used:
            utils.debug_print(f"Checking pattern '{pattern}' against manifest paths...")
            pattern_matched_this_run = 0
            temp_matched_paths : Set[Path] = set()
            for abs_path in manifest_abs_paths:
                path_representation = utils.get_relative_path_for_storage(abs_path, app_config.project_root)
                try:
                    if Path(str(path_representation)).match(pattern):
                        temp_matched_paths.add(abs_path)
                        pattern_matched_this_run += 1
                except Exception as e:
                     utils.debug_print(f"Error matching pattern '{pattern}' against path '{path_representation}': {e}")

            if pattern_matched_this_run == 0:
                print(f"Warning: Pattern '{pattern}' did not match any paths currently in the manifest.", file=sys.stderr)
            else:
                 matched_by_pattern_total += pattern_matched_this_run
                 matched_abs_paths.update(temp_matched_paths)
                 utils.debug_print(f"  Pattern '{pattern}' matched {pattern_matched_this_run} manifest path(s).")

        if matched_by_pattern_total > 0:
             print(f"Identified {matched_by_pattern_total} manifest entries via pattern(s).")

    return matched_abs_paths


def cmd_manifest_tag(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'manifest tag' command."""
    utils.debug_print(f"Running cmd_manifest_tag with args: {args}")
    main_module.ensure_ctx_dir(app_config)

    tags_to_add_list = args.tags_to_add # This is a list from nargs='+'
    if not tags_to_add_list:
        print("Error: No tags specified to add.", file=sys.stderr)
        return
    tags_to_add_set = set(tags_to_add_list)
    utils.debug_print(f"Tags to add: {tags_to_add_set}")

    files_or_patterns = args.files_or_patterns
    if not files_or_patterns:
         print("Error: No file paths or patterns specified to tag.", file=sys.stderr)
         return

    # 1. Read the current manifest
    current_entries = _read_manifest(app_config.manifest_path, app_config.project_root)
    if not current_entries:
        print("(Manifest is empty or could not be read, cannot tag anything)")
        return

    # 2. Find which manifest entries match the spec
    target_abs_paths = _find_manifest_files_by_spec(files_or_patterns, current_entries, app_config)

    if not target_abs_paths:
         print("No existing manifest entries match the specified paths/patterns.")
         return

    # 3. Filter by gitignore status if needed (applied *after* finding in manifest)
    final_paths_to_tag: Set[Path] = set()
    skipped_ignored = 0
    if not args.no_ignore:
        utils.debug_print("Checking gitignore status for matched manifest files...")
        for abs_path in target_abs_paths:
            if utils.is_file_gitignored(abs_path, app_config.project_root):
                display_path = utils.get_relative_path_for_display(abs_path, app_config.project_root)
                print(f"Skipping gitignored file found in manifest: {display_path}")
                skipped_ignored += 1
            else:
                final_paths_to_tag.add(abs_path)
        print(f"Selected {len(final_paths_to_tag)} files after gitignore check (skipped {skipped_ignored}).")
    else:
        final_paths_to_tag = target_abs_paths
        print(f"Selected {len(final_paths_to_tag)} files (gitignore check skipped).")


    if not final_paths_to_tag:
         print("No files selected for tagging after filtering.")
         return

    # 4. Prepare updates for _update_manifest
    manifest_updates: Dict[Path, Optional[Set[str]]] = {}
    actually_updated_count = 0

    print(f"Applying tags {sorted(list(tags_to_add_set))} to {len(final_paths_to_tag)} files...")
    for abs_path in final_paths_to_tag:
        # Ensure path is still in current_entries (should be, but safe check)
        if abs_path in current_entries:
            existing_tags = current_entries[abs_path]
            new_tags = existing_tags.union(tags_to_add_set)
            # Only stage update if tags actually changed
            if new_tags != existing_tags:
                manifest_updates[abs_path] = new_tags
                actually_updated_count += 1
            else:
                utils.debug_print(f"Tags already present on {abs_path}, no update needed.")
        else:
             utils.debug_print(f"Path {abs_path} disappeared before update? Skipping.")


    if not manifest_updates:
        print("No files required tag updates (tags likely already present).")
        return

    # 5. Apply updates
    _, updated_count, _ = _update_manifest(
        app_config.manifest_path,
        app_config.project_root,
        manifest_updates
    )

    # 6. Print summary
    print("\nManifest Tag Summary:")
    print(f"- Specified files/patterns: {len(files_or_patterns)}")
    print(f"- Manifest entries matched: {len(target_abs_paths)}")
    if skipped_ignored > 0: print(f"- Skipped (gitignored): {skipped_ignored}")
    print(f"- Files requiring tag update: {actually_updated_count}")
    print(f"- Entries updated in manifest file: {updated_count}") # Should match above



def cmd_manifest_untag(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'manifest untag' command."""
    utils.debug_print(f"Running cmd_manifest_untag with args: {args}")
    main_module.ensure_ctx_dir(app_config)

    tags_to_remove_list = args.tags_to_remove # This is a list from nargs='+'
    if not tags_to_remove_list:
        print("Error: No tags specified to remove.", file=sys.stderr)
        return
    tags_to_remove_set = set(tags_to_remove_list)
    utils.debug_print(f"Tags to remove: {tags_to_remove_set}")

    files_or_patterns = args.files_or_patterns
    if not files_or_patterns:
         print("Error: No file paths or patterns specified to untag.", file=sys.stderr)
         return

    # 1. Read the current manifest
    current_entries = _read_manifest(app_config.manifest_path, app_config.project_root)
    if not current_entries:
        print("(Manifest is empty or could not be read, cannot untag anything)")
        return

    # 2. Find which manifest entries match the spec
    # We don't need to check gitignore for untagging
    target_abs_paths = _find_manifest_files_by_spec(files_or_patterns, current_entries, app_config)

    if not target_abs_paths:
         print("No existing manifest entries match the specified paths/patterns.")
         return

    # 3. Prepare updates for _update_manifest
    manifest_updates: Dict[Path, Optional[Set[str]]] = {}
    actually_updated_count = 0

    print(f"Removing tags {sorted(list(tags_to_remove_set))} from {len(target_abs_paths)} matched files...")
    for abs_path in target_abs_paths:
        # Ensure path is still in current_entries (should be, but safe check)
        if abs_path in current_entries:
            existing_tags = current_entries[abs_path]
            # Use set difference to remove tags
            new_tags = existing_tags.difference(tags_to_remove_set)
            # Only stage update if tags actually changed
            if new_tags != existing_tags:
                manifest_updates[abs_path] = new_tags
                actually_updated_count += 1
            else:
                utils.debug_print(f"Tags to remove not present on {abs_path}, no update needed.")
        else:
             utils.debug_print(f"Path {abs_path} disappeared before update? Skipping.")

    if not manifest_updates:
        print("No files required tag updates (tags likely not present).")
        return

    # 4. Apply updates
    _, updated_count, _ = _update_manifest(
        app_config.manifest_path,
        app_config.project_root,
        manifest_updates
    )

    # 5. Print summary
    print("\nManifest Untag Summary:")
    print(f"- Specified files/patterns: {len(files_or_patterns)}")
    print(f"- Manifest entries matched: {len(target_abs_paths)}")
    print(f"- Files requiring tag update: {actually_updated_count}")
    print(f"- Entries updated in manifest file: {updated_count}") # Should match above
