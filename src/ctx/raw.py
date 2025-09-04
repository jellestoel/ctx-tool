# src/ctx/raw.py
import sys
import glob
from pathlib import Path
from typing import List, Set
import argparse

# Relative imports
from . import utils
from .buffer import build_context_buffer
from .config import AppConfig


def expand_patterns_to_files(patterns: List[str]) -> List[str]:
    """
    Expands a list of file paths and glob patterns into a list of actual file paths.
    If a directory is specified, it recursively includes all files within it.
    
    Args:
        patterns: List of file paths, directory paths, and/or glob patterns
    
    Returns:
        List of unique file paths in sorted order
    """
    # Use a set to ensure uniqueness
    paths_set: Set[str] = set()
    
    for pattern in patterns:
        path = Path(pattern)
        
        # Check if the pattern is a directory
        if path.is_dir():
            # If it's a directory, convert to a recursive glob pattern
            dir_pattern = str(path / "**" / "*")
            expanded = glob.glob(dir_pattern, recursive=True)
            for expanded_path in expanded:
                if Path(expanded_path).is_file():
                    paths_set.add(expanded_path)
        else:
            # Use glob to expand the pattern (handles both files and patterns)
            # recursive=True allows ** to match any number of directories
            expanded = glob.glob(pattern, recursive=True)
            
            if expanded:
                # Add all expanded paths
                for expanded_path in expanded:
                    # Only add files, not directories
                    if Path(expanded_path).is_file():
                        paths_set.add(expanded_path)
            else:
                # If glob doesn't find anything, check if it's a file that exists
                if path.is_file():
                    paths_set.add(pattern)
                # If the path exists but is a directory (not caught by is_dir above),
                # it might be a symlink or special case - don't add it
    
    # Return sorted list for deterministic order
    return sorted(list(paths_set))


def cmd_raw_show(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'raw show' command."""
    utils.debug_print(f"Running cmd_raw_show with args: {args}")
    
    # Expand all patterns to get actual file paths
    file_paths = expand_patterns_to_files(args.files_or_patterns)
    
    if not file_paths:
        patterns_str = "', '".join(args.files_or_patterns)
        print(f"No files found matching: '{patterns_str}'", file=sys.stderr)
        return
    
    # Build the context buffer
    print(f"Generating context from {len(file_paths)} file(s)...", file=sys.stderr)
    buffer_content = build_context_buffer(file_paths)
    
    # Print the output
    print(f"--- Raw Context ---", file=sys.stdout)
    
    if not buffer_content.strip():
        print("(No content generated - files may be missing or empty)", file=sys.stdout)
    else:
        print(buffer_content, end='', file=sys.stdout)
    
    print("-----------------------------------------", file=sys.stdout)


def cmd_raw_copy(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'raw copy' command."""
    utils.debug_print(f"Running cmd_raw_copy with args: {args}")
    
    # Expand all patterns to get actual file paths
    file_paths = expand_patterns_to_files(args.files_or_patterns)
    
    if not file_paths:
        patterns_str = "', '".join(args.files_or_patterns)
        print(f"No files found matching: '{patterns_str}'. Nothing copied.", file=sys.stderr)
        return
    
    # Build the context buffer
    print(f"Generating context from {len(file_paths)} file(s)...", file=sys.stderr)
    buffer_content = build_context_buffer(file_paths)
    
    if not buffer_content.strip():
        print("Generated buffer content is empty (files may be missing or empty). Nothing copied.", file=sys.stderr)
        return
    
    # Copy to clipboard
    success, message = utils.copy_to_clipboard(buffer_content)
    
    if success:
        line_count = buffer_content.count('\n')
        if buffer_content and not buffer_content.endswith('\n'):
            line_count += 1
        char_count = len(buffer_content)
        print(f"Raw context ({line_count} lines, {char_count} chars) copied successfully.", file=sys.stderr)
        utils.debug_print(f"Clipboard message: {message}")
    else:
        print(message, file=sys.stderr)
        # Save to temp file as fallback
        try:
            temp_path = app_config.temp_buffer_path
            temp_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path.write_text(buffer_content, encoding='utf-8')
            print(f"Buffer content saved to: {temp_path}", file=sys.stderr)
        except Exception as e:
            print(f"Additionally, failed to write buffer to temp file {app_config.temp_buffer_path}: {e}", file=sys.stderr)