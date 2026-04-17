"""Build a flat context buffer from a list of files.

# Round-trip invariant

`ctx show` / `ctx copy` must emit the exact bytes of every file. That is
impossible with a purely line-delimited format: a file ending with ``\\n``
and the same file without a trailing newline would produce identical framed
output. It is also compromised by Python's text-mode line-ending
normalization (CRLF → LF).

This module solves both problems:

1. Files are read as raw bytes (``read_bytes``), then decoded as UTF-8. A
   file with CRLF endings keeps them in the emitted buffer.
2. Each file's START marker carries an explicit byte count:

       --- START: path [N bytes] ---
       <exactly N bytes of content>
       --- END: path ---

   A reader that wants exact bytes slurps the N bytes that follow the
   newline terminating the START line. The trailing ``\\n--- END ...`` is
   always present and is not part of the content.

No include expansion, variable substitution, or any other content
transformation happens here.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Optional, Tuple

from . import config, utils
from .config import AppConfig


def _start_marker(display_path: str, byte_len: int) -> str:
    return f"--- START: {display_path} [{byte_len} bytes] ---"


def _end_marker(display_path: str) -> str:
    return f"--- END: {display_path} ---"


def build_context_buffer(
    file_paths: List[str],
    root_path: Optional[Path] = None,
    app_config: Optional[AppConfig] = None,
    max_file_bytes: Optional[int] = None,
    max_total_bytes: Optional[int] = None,
) -> Tuple[str, int, int]:
    """Read files and frame them with START/END markers.

    Returns (buffer_text, included_count, skipped_count).
    """
    if max_file_bytes is None:
        max_file_bytes = config.MAX_FILE_SIZE_BYTES
    if max_total_bytes is None:
        max_total_bytes = config.MAX_TOTAL_SIZE_BYTES

    chunks: List[str] = []
    total_bytes = 0
    included = 0
    skipped = 0
    limit_reached = False

    for filepath_str in file_paths:
        filepath = Path(filepath_str)
        if root_path and not filepath.is_absolute():
            abs_filepath = (root_path / filepath).resolve(strict=False)
        elif filepath.is_absolute():
            abs_filepath = filepath
        else:
            abs_filepath = filepath.resolve(strict=False)

        display_path = filepath_str

        if not abs_filepath.is_file():
            if not abs_filepath.exists():
                print(f"Warning: skipping missing file: {display_path}", file=sys.stderr)
            else:
                print(f"Warning: skipping non-file path: {display_path}", file=sys.stderr)
            skipped += 1
            continue

        try:
            size = abs_filepath.stat().st_size
        except OSError as e:
            print(f"Warning: could not stat {display_path}: {e}", file=sys.stderr)
            skipped += 1
            continue

        if size > max_file_bytes:
            print(
                f"Warning: skipping {display_path} "
                f"({size} bytes > {max_file_bytes} limit).",
                file=sys.stderr,
            )
            skipped += 1
            continue

        if limit_reached or total_bytes + size > max_total_bytes:
            print(
                f"Warning: total buffer limit {max_total_bytes} bytes reached; "
                f"skipping {display_path} and any remaining files.",
                file=sys.stderr,
            )
            limit_reached = True
            skipped += 1
            continue

        # Raw bytes preserves CRLF, NUL, anything the file actually contains.
        try:
            raw = abs_filepath.read_bytes()
        except OSError as e:
            print(f"Warning: error reading {display_path}: {e}", file=sys.stderr)
            skipped += 1
            continue

        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError as e:
            print(
                f"Warning: skipping {display_path} due to encoding error: {e}",
                file=sys.stderr,
            )
            skipped += 1
            continue

        byte_len = len(raw)
        # Framing: START\n<content>\nEND\n. The \n before END is a separator
        # and is NOT part of the content. Readers that want exact bytes
        # consume exactly `byte_len` bytes after the START-line terminator.
        chunks.append(_start_marker(display_path, byte_len))
        chunks.append("\n")
        chunks.append(content)
        chunks.append("\n")
        chunks.append(_end_marker(display_path))
        chunks.append("\n\n")  # blank line between files

        total_bytes += byte_len
        included += 1

    buffer_text = "".join(chunks)
    if buffer_text.endswith("\n\n"):
        # Keep exactly one trailing newline overall for tidy terminal output.
        buffer_text = buffer_text[:-1]
    return buffer_text, included, skipped


def build_buffer_content(
    file_list: List[Path],
    app_config: AppConfig,
) -> Tuple[str, int, int]:
    """Wrapper used by the CLI handlers."""
    paths_str = [
        str(utils.get_relative_path_for_display(p, app_config.project_root))
        for p in file_list
    ]
    return build_context_buffer(paths_str, app_config.project_root, app_config)
