# src/ctx/buffer.py
import sys
from pathlib import Path
from typing import List, Tuple, Optional
import argparse

# Relative imports
from . import utils
from . import config
from .config import AppConfig
from . import context


# --- Command Implementations ---

def cmd_show(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'show' command."""
    utils.debug_print(f"Running cmd_show with args: {args}")

    # 1. Resolve the files based on set or filters
    set_name = getattr(args, 'set_name', None)
    include_spec = getattr(args, 'include_spec', None)
    exclude_spec = getattr(args, 'exclude_spec', None)

    resolved_files = context.resolve_context_files(
        app_config,
        set_name=set_name,
        include_spec=include_spec,
        exclude_spec=exclude_spec
    )

    # Determine target description for header
    target_description = ""
    if set_name:
        target_description = f"Set '{set_name}'"
    elif include_spec:
        target_description = f"Filters (Inc='{include_spec}'"
        if exclude_spec:
            target_description += f", Exc='{exclude_spec}'"
        target_description += ")"
    else: # Should not be reached
        target_description = "Invalid Target"

    if not resolved_files:
        print(f"--- Context from {target_description} ---", file=sys.stdout) # Use stdout
        print("(No files match the specified criteria)", file=sys.stdout)
        print("-----------------------------------------", file=sys.stdout)
        return

    # 2. Build the buffer content
    print(f"Generating context from {len(resolved_files)} files for {target_description}...", file=sys.stderr)
    buffer_content, included_count, skipped_count = build_buffer_content(resolved_files, app_config)

    # 3. Print the output
    print(f"--- Context from {target_description} ---", file=sys.stdout)
    if skipped_count > 0:
         print(f"({included_count} files included, {skipped_count} skipped due to errors)", file=sys.stderr)

    if not buffer_content.strip() and included_count > 0:
         print("(Resulting buffer is empty, likely due to empty files)", file=sys.stdout)
    elif not buffer_content.strip():
        print("(No content generated)", file=sys.stdout) # Should be caught earlier?
    else:
        # Print buffer content directly to stdout
        print(buffer_content, end='', file=sys.stdout) # Use end='' to avoid extra newline

    print("-----------------------------------------", file=sys.stdout)


def cmd_copy(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'copy' command."""
    utils.debug_print(f"Running cmd_copy with args: {args}")

    # 1. Resolve the files based on set or filters
    set_name = getattr(args, 'set_name', None)
    include_spec = getattr(args, 'include_spec', None)
    exclude_spec = getattr(args, 'exclude_spec', None)

    resolved_files = context.resolve_context_files(
        app_config,
        set_name=set_name,
        include_spec=include_spec,
        exclude_spec=exclude_spec
    )

    # Determine target description for messages
    target_description = ""
    if set_name:
        target_description = f"set '{set_name}'"
    elif include_spec:
        target_description = f"filters (Inc='{include_spec}'"
        if exclude_spec:
            target_description += f", Exc='{exclude_spec}'"
        target_description += ")"
    else: # Should not be reached
        target_description = "Invalid Target"


    if not resolved_files:
        print(f"No files match criteria for {target_description}. Nothing copied.", file=sys.stderr)
        return

    # 2. Build the buffer content
    print(f"Generating context from {len(resolved_files)} files for {target_description}...", file=sys.stderr)
    buffer_content, included_count, skipped_count = build_buffer_content(resolved_files, app_config)

    if skipped_count > 0:
         print(f"Warning: {skipped_count} file(s) were skipped due to errors.", file=sys.stderr)

    if included_count == 0:
        print(f"No files could be included in the buffer. Nothing copied.", file=sys.stderr)
        return

    if not buffer_content.strip():
        print(f"Generated buffer content is empty (likely empty files). Nothing copied.", file=sys.stderr)
        return

    # 3. Copy to clipboard
    success, message = utils.copy_to_clipboard(buffer_content)

    if success:
        line_count = buffer_content.count('\n') + 1 # Approx lines
        char_count = len(buffer_content)
        # Print success message to stderr so stdout isn't polluted if piping
        print(f"Context buffer for {target_description} ({line_count} lines, {char_count} chars) copied successfully.", file=sys.stderr)
        utils.debug_print(f"Clipboard message: {message}") # Debug detail from copy utility
    else:
        # Print error message from copy utility to stderr
        print(message, file=sys.stderr)
        # Optionally, offer to print to stdout or save to file as fallback?
        # print("\nBuffer content:\n---\n", buffer_content, "\n---", file=sys.stderr) # Maybe too verbose
        print(f"Buffer content is available in: {app_config.temp_buffer_path}", file=sys.stderr)
        # Ensure buffer is written to temp file in case copy fails
        try:
            app_config.temp_buffer_path.write_text(buffer_content, encoding='utf-8')
        except Exception as e:
            print(f"Additionally, failed to write buffer to temp file {app_config.temp_buffer_path}: {e}", file=sys.stderr)


def build_buffer_content(
    file_list: List[Path],
    app_config: AppConfig
) -> Tuple[str, int, int]:
    """
    Builds the formatted context buffer string from a list of files.

    Args:
        file_list: List of absolute paths to include.
        app_config: The application configuration.

    Returns:
        A tuple containing:
        - The buffer content string.
        - The number of files successfully included.
        - The number of files skipped due to errors or not being found.
    """
    buffer_lines: List[str] = []
    built_count = 0
    skipped_count = 0

    utils.debug_print(f"Building buffer from {len(file_list)} resolved files.")

    for abs_filepath in file_list:
        display_path = utils.get_relative_path_for_display(abs_filepath, app_config.project_root)
        try:
            if not abs_filepath.is_file():
                if not abs_filepath.exists():
                    print(f"Warning: Skipping missing file during buffer build: {display_path}", file=sys.stderr)
                else: # Exists but isn't a file
                    print(f"Warning: Skipping non-file path during buffer build: {display_path}", file=sys.stderr)
                skipped_count += 1
                continue # Skip to the next file

            # Read file content
            # TODO: Add encoding detection or option? Defaulting to utf-8.
            content = abs_filepath.read_text(encoding='utf-8')

            # Add formatted content to buffer
            buffer_lines.append(f"--- START: {display_path} ---")
            buffer_lines.append(content)
            buffer_lines.append(f"--- END: {display_path} ---")
            buffer_lines.append("") # Add blank line separator
            built_count += 1
            utils.debug_print(f"  Added content from: {display_path}")

        except IsADirectoryError:
            # Should be caught by is_file() check, but handle defensively
            print(f"Warning: Skipping directory listed for buffer build: {display_path}", file=sys.stderr)
            skipped_count += 1
        except IOError as e:
            print(f"Warning: Error reading file {display_path}: {e}", file=sys.stderr)
            skipped_count += 1
        except UnicodeDecodeError as e:
             print(f"Warning: Skipping file {display_path} due to encoding error: {e}. Try reading as binary or different encoding.", file=sys.stderr)
             skipped_count += 1
        except Exception as e:
            # Catch other potential errors
            print(f"Warning: Unexpected error processing file {display_path}: {e}", file=sys.stderr)
            skipped_count += 1

    final_buffer_content = "\n".join(buffer_lines)
    utils.debug_print(f"Buffer build complete. Included: {built_count}, Skipped: {skipped_count}")
    # Optionally write to temp file for debugging or other purposes
    # try:
    #     app_config.temp_buffer_path.write_text(final_buffer_content, encoding='utf-8')
    # except Exception as e:
    #     utils.debug_print(f"Warning: Failed to write debug temp buffer: {e}")

    return final_buffer_content, built_count, skipped_count
