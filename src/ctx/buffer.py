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
from . import raw


# --- Command Implementations ---

def cmd_show(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'show' command using scope query."""
    utils.debug_print(f"Running cmd_show with args: {args}")

    # 1. Resolve the files based on the scope query
    # Use the new function from context module
    resolved_files = context.resolve_files_by_query(
        app_config,
        args.scope # Pass the query string
    )

    # Determine target description for header
    target_description = f"Scope Query '{args.scope}'" # Use the scope query string

    if not resolved_files:
        print(f"--- Context from {target_description} ---", file=sys.stdout) # Use stdout
        print("(No files match the specified scope query)", file=sys.stdout)
        print("-----------------------------------------", file=sys.stdout)
        return

    # 2. Build the buffer content
    print(f"Generating context from {len(resolved_files)} files for {target_description}...", file=sys.stderr)
    buffer_content, included_count, skipped_count = build_buffer_content(resolved_files, app_config)

    # 3. Print the output
    print(f"--- Context from {target_description} ---", file=sys.stdout)
    if skipped_count > 0:
         # Output skip count to stderr to avoid polluting context buffer on stdout
         print(f"({included_count} files included, {skipped_count} skipped due to errors)", file=sys.stderr)

    if not buffer_content.strip() and included_count > 0:
         print("(Resulting buffer is empty, likely due to empty files)", file=sys.stdout)
    elif not buffer_content.strip() and included_count == 0: # Check included_count too
        # This might be redundant if resolved_files check already happened
        print("(No content generated)", file=sys.stdout)
    else:
        # Print buffer content directly to stdout
        print(buffer_content, end='', file=sys.stdout) # Use end='' to avoid extra newline

    # Print final separator to stdout
    print("\n-----------------------------------------", file=sys.stdout)


def cmd_copy(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'copy' command using scope query."""
    utils.debug_print(f"Running cmd_copy with args: {args}")

    # 1. Resolve the files based on the scope query
    # Use the new function from context module
    resolved_files = context.resolve_files_by_query(
        app_config,
        args.scope # Pass the query string
    )

    # Determine target description for messages
    target_description = f"scope query '{args.scope}'" # Use the scope query string

    if not resolved_files:
        print(f"No files match criteria for {target_description}. Nothing copied.", file=sys.stderr)
        return

    # 2. Build the buffer content
    print(f"Generating context from {len(resolved_files)} files for {target_description}...", file=sys.stderr)
    buffer_content, included_count, skipped_count = build_buffer_content(resolved_files, app_config)

    if skipped_count > 0:
         print(f"Warning: {skipped_count} file(s) were skipped due to errors.", file=sys.stderr)

    if included_count == 0:
        # This condition might occur if resolved_files were found but all failed during build_buffer_content
        print(f"No files could be included in the buffer (all skipped?). Nothing copied.", file=sys.stderr)
        return

    if not buffer_content.strip():
        print(f"Generated buffer content is empty (likely empty files). Nothing copied.", file=sys.stderr)
        return

    # 3. Copy to clipboard
    success, message = utils.copy_to_clipboard(buffer_content)

    if success:
        line_count = buffer_content.count('\n') # More accurate line count
        if buffer_content and not buffer_content.endswith('\n'):
             line_count += 1
        char_count = len(buffer_content)
        # Print success message to stderr so stdout isn't polluted if piping
        print(f"Context buffer for {target_description} ({line_count} lines, {char_count} chars) copied successfully.", file=sys.stderr)
        utils.debug_print(f"Clipboard message: {message}") # Debug detail from copy utility
    else:
        # Print error message from copy utility to stderr
        print(message, file=sys.stderr)
        # Optionally, offer to print to stdout or save to file as fallback?
        # Ensure buffer is written to temp file in case copy fails
        try:
            # Use a try-except block for writing the temp file
            temp_path = app_config.temp_buffer_path
            temp_path.parent.mkdir(parents=True, exist_ok=True) # Ensure .ctx exists
            temp_path.write_text(buffer_content, encoding='utf-8')
            print(f"Buffer content saved to: {temp_path}", file=sys.stderr)
        except Exception as e:
            print(f"Additionally, failed to write buffer to temp file {app_config.temp_buffer_path}: {e}", file=sys.stderr)


def build_context_buffer(file_paths: List[str], root_path: Optional[Path] = None, app_config: Optional[AppConfig] = None) -> str:
    """
    Reads a list of files and concatenates their content into a single string,
    with header/footer markers for each file. Skips missing files and warns.

    Expands @@filepath@@ tokens found in file contents (inline file references).

    Args:
        file_paths: List of file paths (strings or Path objects) to include.
        root_path: Optional root directory to resolve relative paths against.
        app_config: Optional app config for expansion (uses root_path if not provided).

    Returns:
        The formatted context buffer string.
    """
    buffer_lines: List[str] = []

    # Create a minimal config for expansion if not provided
    if app_config is None and root_path is not None:
        app_config = AppConfig(
            project_root=root_path,
            ctx_dir=None,
            manifest_path=None,
            sets_config_path=None,
            temp_buffer_path=None,
            debug_enabled=False
        )

    # Args for expansion - allow outside root for context file references
    expand_args = argparse.Namespace(allow_outside_root=True)

    utils.debug_print(f"Building buffer from {len(file_paths)} files.")

    for filepath_str in file_paths:
        filepath = Path(filepath_str)
        if root_path and not filepath.is_absolute():
            abs_filepath = (root_path / filepath).resolve(strict=False)
        else:
            abs_filepath = filepath.resolve(strict=False) if not filepath.is_absolute() else filepath

        # Use filepath_str for display to maintain relative paths when possible
        display_path = filepath_str

        try:
            if not abs_filepath.is_file():
                if not abs_filepath.exists():
                    print(f"Warning: Skipping missing file during buffer build: {display_path}", file=sys.stderr)
                else:
                    print(f"Warning: Skipping non-file path during buffer build: {display_path}", file=sys.stderr)
                continue

            # Read file content
            content = abs_filepath.read_text(encoding='utf-8')

            # Expand @@filepath@@ tokens in the content
            if app_config is not None and '@@' in content:
                content = raw.expand_embedded_includes(content, expand_args, app_config)

            # Add formatted content to buffer
            buffer_lines.append(f"--- START: {display_path} ---")
            buffer_lines.append(content)
            buffer_lines.append(f"--- END: {display_path} ---")
            buffer_lines.append("")  # Add blank line separator
            utils.debug_print(f"  Added content from: {display_path}")
            
        except IsADirectoryError:
            print(f"Warning: Skipping directory listed for buffer build: {display_path}", file=sys.stderr)
        except IOError as e:
            print(f"Warning: Error reading file {display_path}: {e}", file=sys.stderr)
        except UnicodeDecodeError as e:
            print(f"Warning: Skipping file {display_path} due to encoding error: {e}. Try reading as binary or different encoding.", file=sys.stderr)
        except Exception as e:
            print(f"Warning: Unexpected error processing file {display_path}: {e}", file=sys.stderr)
    
    final_buffer_content = "\n".join(buffer_lines)
    # Strip potentially multiple trailing newlines, but keep a single trailing newline if content exists.
    if final_buffer_content:
        final_buffer_content = final_buffer_content.rstrip() + "\n"
    else:
        final_buffer_content = ""
    
    utils.debug_print(f"Buffer build complete.")
    return final_buffer_content


def build_buffer_content(
    file_list: List[Path],
    app_config: AppConfig
) -> Tuple[str, int, int]:
    """
    Builds the formatted context buffer string from a list of files.
    This is a compatibility wrapper around build_context_buffer that maintains
    the original interface for existing commands.

    Args:
        file_list: List of absolute paths to include.
        app_config: The application configuration.

    Returns:
        A tuple containing:
        - The buffer content string.
        - The number of files successfully included.
        - The number of files skipped due to errors or not being found.
    """
    # Convert Path objects to strings with proper relative display
    file_paths_str = []
    for abs_filepath in file_list:
        display_path = utils.get_relative_path_for_display(abs_filepath, app_config.project_root)
        file_paths_str.append(str(display_path))
    
    # Use the new utility function (pass app_config for @@...@@ expansion)
    buffer_content = build_context_buffer(file_paths_str, app_config.project_root, app_config)
    
    # Count the files that were included and skipped
    # This is a simple heuristic based on the START/END markers
    built_count = buffer_content.count("--- START:")
    # We can't accurately determine skipped count without modifying build_context_buffer
    # So we'll estimate based on the difference
    skipped_count = len(file_list) - built_count
    
    return buffer_content, built_count, skipped_count
