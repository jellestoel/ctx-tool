# src/ctx/raw.py
import sys
import glob
import re
import shlex
import subprocess
from pathlib import Path
from typing import List, Set, Iterable, Optional
import argparse

# Relative imports
from . import utils
from .config import AppConfig


def _apply_excludes(paths: Iterable[str], exclude_patterns: Optional[List[str]]) -> List[str]:
    """
    Filter a collection of paths using glob-style exclude patterns.

    Excludes are applied after expansion; this keeps the implementation
    simple while still letting users drop noisy paths like node_modules.
    """
    if not exclude_patterns:
        return sorted(set(paths))

    import fnmatch

    result: Set[str] = set()
    for p in paths:
        # If any exclude pattern matches, skip this path
        if any(fnmatch.fnmatch(p, pat) for pat in exclude_patterns):
            continue
        result.add(p)
    return sorted(result)


def expand_patterns_to_files(
    patterns: List[str],
    exclude_patterns: Optional[List[str]] = None,
) -> List[str]:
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
    
    # Apply excludes and return sorted list for deterministic order
    return _apply_excludes(paths_set, exclude_patterns)

# ---------- Inline include expansion helpers ----------

_include_line_re = re.compile(
    r'''^(?P<indent>\s*)@(?P<raw>(?:"[^"]+"|'[^']+'|[^\s#]+)(?:#L\d+(?:-L?\d+)?)?)\s*$'''
)
_slice_re = re.compile(r'#L(?P<start>\d+)(?:-L?(?P<end>\d+))?$')
_git_diff_re = re.compile(r'^(\s*)(git\s+diff\b.*)$')

def _parse_include_target(raw: str):
    token = raw.strip()
    m = _slice_re.search(token)
    start = end = None
    if m:
        start = int(m.group('start'))
        end = int(m.group('end')) if m.group('end') else start
        token = token[:m.start()].rstrip()
    if (token.startswith('"') and token.endswith('"')) or (token.startswith("'") and token.endswith("'")):
        token = token[1:-1]
    return token, start, end

def _resolve_include_path(path_str: str, app_config: AppConfig) -> Path:
    p = Path(path_str)
    if p.is_absolute():
        return p.resolve(strict=False)
    base = app_config.project_root if app_config.project_root else Path.cwd()
    return (base / p).resolve(strict=False)

def _indent_block(text: str, indent: str) -> str:
    lines = text.splitlines(keepends=True)
    if not lines:
        return indent
    return "".join((indent + s) if s else indent for s in lines)

def expand_inline_includes(prompt_text: str, args: argparse.Namespace, app_config: AppConfig) -> str:
    if not prompt_text:
        return prompt_text
    restrict_to_root = not getattr(args, "allow_outside_root", False)
    wrap_markers = not getattr(args, "no_include_markers", False)
    out_lines: List[str] = []
    for line in prompt_text.splitlines(keepends=True):
        # Escape: only treat '@@...' as escape if removing one '@' yields a valid include line
        if line.lstrip().startswith('@@'):
            indent_len = len(line) - len(line.lstrip())
            indent = line[:indent_len]
            rest = line[indent_len:]
            candidate = indent + rest[1:]
            if _include_line_re.match(candidate):
                out_lines.append(candidate)
                continue
        m = _include_line_re.match(line)
        if not m:
            out_lines.append(line)
            continue
        indent, raw_target = m.group('indent'), m.group('raw')
        try:
            target_path_str, start, end = _parse_include_target(raw_target)
        except Exception as e:
            print(f"Warning: could not parse include target '{raw_target}': {e}", file=sys.stderr)
            out_lines.append(line)
            continue
        abs_path = _resolve_include_path(target_path_str, app_config)
        if restrict_to_root and app_config.project_root:
            try:
                abs_path.relative_to(app_config.project_root)
            except Exception:
                print(f"Skipping include outside project root: {abs_path}", file=sys.stderr)
                out_lines.append(line)
                continue
        display_path = utils.get_relative_path_for_display(abs_path, app_config.project_root)
        try:
            text = abs_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            print(f"Warning: include '{display_path}' is not valid UTF-8 (skipping).", file=sys.stderr)
            out_lines.append(line)
            continue
        except Exception as e:
            print(f"Warning: failed to read include '{display_path}': {e}", file=sys.stderr)
            out_lines.append(line)
            continue
        # Slice
        if start is not None:
            if start < 1:
                start = 1
            lines = text.splitlines(keepends=False)
            last = len(lines)
            end = end if end is not None else start
            if end < start:
                end = start
            text = "\n".join(lines[start - 1 : min(end, last)]) + "\n"
        # Wrap
        if wrap_markers:
            suffix = f" (L{start}-{end})" if start is not None else ""
            block = f"--- START: {display_path}{suffix} ---\n{text}--- END: {display_path} ---\n"
        else:
            block = text
        out_lines.append(_indent_block(block, indent))
    return "".join(out_lines)

def expand_inline_git_diffs(text: str, args: argparse.Namespace, app_config: AppConfig) -> str:
    """Replace lines that start with 'git diff ...' by running the command (opt-in)."""
    if not getattr(args, "run_git_diff", False):
        return text
    wrap_markers = not getattr(args, "no_command_markers", False)
    out_lines: List[str] = []
    for line in text.splitlines(keepends=True):
        m = _git_diff_re.match(line)
        if not m:
            out_lines.append(line)
            continue
        indent, cmd_str = m.groups()
        try:
            argv = shlex.split(cmd_str)
        except Exception as e:
            print(f"Warning: could not parse command '{cmd_str}': {e}", file=sys.stderr)
            out_lines.append(line)
            continue
        cwd = app_config.project_root if app_config.project_root else Path.cwd()
        try:
            res = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, check=False)
            out = res.stdout if res.stdout else ""
            if res.returncode != 0:
                print(f"Warning: command '{cmd_str}' exited with {res.returncode}. Stderr: {res.stderr.strip()}", file=sys.stderr)
        except FileNotFoundError:
            print(f"Warning: command not found for '{cmd_str}'.", file=sys.stderr)
            out_lines.append(line)
            continue
        except Exception as e:
            print(f"Warning: error running '{cmd_str}': {e}", file=sys.stderr)
            out_lines.append(line)
            continue
        if wrap_markers:
            block = f"--- START: $ {cmd_str} ---\n{out}--- END: $ {cmd_str} ---\n"
        else:
            block = out if out.endswith("\n") else out + "\n"
        out_lines.append(_indent_block(block, indent))
    return "".join(out_lines)


def cmd_raw_show(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'raw show' command."""
    utils.debug_print(f"Running cmd_raw_show with args: {args}")

    # Expand all patterns to get actual file paths
    file_paths = expand_patterns_to_files(
        args.files_or_patterns,
        getattr(args, "exclude_patterns", None),
    )
    
    if not file_paths:
        patterns_str = "', '".join(args.files_or_patterns)
        print(f"No files found matching: '{patterns_str}'", file=sys.stderr)
        return
    
    # Build the context buffer
    from .buffer import build_context_buffer  # Lazy import to avoid importing context/query parser unless needed
    print(f"Generating context from {len(file_paths)} file(s)...", file=sys.stderr)
    buffer_content = build_context_buffer(file_paths)
    
    # Print the output
    print(f"--- Raw Context ---", file=sys.stdout)
    
    # Optional prompt prefix when provided via --prompt/-p
    prompt_text = getattr(args, "prefix_prompt", None)
    if prompt_text:
        prompt_block = str(prompt_text).rstrip() + "\n\n"
        print(prompt_block, end='', file=sys.stdout)
    
    if not buffer_content.strip():
        print("(No content generated - files may be missing or empty)", file=sys.stdout)
    else:
        print(buffer_content, end='', file=sys.stdout)
    
    print("-----------------------------------------", file=sys.stdout)


def cmd_raw_copy(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'raw copy' command."""
    utils.debug_print(f"Running cmd_raw_copy with args: {args}")
    
    # Expand all patterns to get actual file paths
    file_paths = expand_patterns_to_files(
        args.files_or_patterns,
        getattr(args, "exclude_patterns", None),
    )
    
    if not file_paths:
        patterns_str = "', '".join(args.files_or_patterns)
        print(f"No files found matching: '{patterns_str}'. Nothing copied.", file=sys.stderr)
        return
    
    # Build the context buffer
    from .buffer import build_context_buffer  # Lazy import to avoid importing context/query parser unless needed
    print(f"Generating context from {len(file_paths)} file(s)...", file=sys.stderr)
    buffer_content = build_context_buffer(file_paths)
    
    if not buffer_content.strip():
        print("Generated buffer content is empty (files may be missing or empty). Nothing copied.", file=sys.stderr)
        return
    
    # Optional prompt prefix when provided via --prompt/-p
    prompt_text = getattr(args, "prefix_prompt", None)
    if prompt_text:
        prefix = str(prompt_text).rstrip() + "\n\n"
        buffer_content = prefix + buffer_content
    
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


def _read_prompt_text(args: argparse.Namespace) -> str:
    """Read the prompt text from args, stdin, or interactive input."""
    # If provided explicitly via flag, use it
    if getattr(args, "prefix_prompt", None):
        return str(args.prefix_prompt)

    # If stdin is not a TTY, read everything as the prompt (supports piping)
    try:
        if not sys.stdin.isatty():
            return sys.stdin.read()
    except Exception:
        # Fallback to interactive if isatty check fails for any reason
        pass

    # Interactive prompt
    if getattr(args, "multiline", False):
        print("Enter prompt (finish with Ctrl-D/Ctrl-Z):", file=sys.stderr)
        try:
            return sys.stdin.read()
        except KeyboardInterrupt:
            return ""
    else:
        try:
            return input("Prompt: ")
        except EOFError:
            return ""


def cmd_raw_prompt(args: argparse.Namespace, app_config: AppConfig):
    """Handles the 'raw prompt' command: show like 'raw show' but prefix a prompt."""
    utils.debug_print(f"Running cmd_raw_prompt with args: {args}")

    # Expand all patterns to get actual file paths
    file_paths = expand_patterns_to_files(
        args.files_or_patterns,
        getattr(args, "exclude_patterns", None),
    )

    if not file_paths:
        patterns_str = "', '".join(args.files_or_patterns)
        print(f"No files found matching: '{patterns_str}'", file=sys.stderr)
        return

    # Read prompt text
    prompt_text = _read_prompt_text(args)

    # Build the context buffer
    print(f"Generating context from {len(file_paths)} file(s)...", file=sys.stderr)
    buffer_content = build_context_buffer(file_paths)

    # Print the output, prefixing the prompt
    print(f"--- Raw Context ---", file=sys.stdout)

    if prompt_text:
        # Ensure single trailing newline after prompt block
        prompt_block = prompt_text.rstrip() + "\n\n"
        print(prompt_block, end='', file=sys.stdout)

    if not buffer_content.strip():
        print("(No content generated - files may be missing or empty)", file=sys.stdout)
    else:
        print(buffer_content, end='', file=sys.stdout)

    print("-----------------------------------------", file=sys.stdout)

def cmd_raw_expand(args: argparse.Namespace, app_config: AppConfig):
    """Expand @-includes (and optionally 'git diff' lines) inside a template file."""
    utils.debug_print(f"Running cmd_raw_expand with args: {args}")
    template_text = None
    if getattr(args, "template_file", None):
        tpl_path = Path(str(args.template_file))
        try:
            template_text = tpl_path.read_text(encoding="utf-8")
        except Exception as e:
            print(f"Error: could not read template '{tpl_path}': {e}", file=sys.stderr)
            return
    else:
        # No file provided: read from stdin if piped, otherwise prompt interactively (multi-line until EOF)
        try:
            if not sys.stdin.isatty():
                template_text = sys.stdin.read()
            else:
                print("Enter template content (finish with Ctrl-D/Ctrl-Z):", file=sys.stderr)
                try:
                    template_text = sys.stdin.read()
                except KeyboardInterrupt:
                    template_text = ""
        except Exception:
            # Fallback to empty if something unexpected happens during stdin handling
            template_text = ""
    # Expand includes
    expanded = expand_inline_includes(template_text, args, app_config)
    # Expand commands (git diff)
    expanded = expand_inline_git_diffs(expanded, args, app_config)
    # Print to stdout
    print(expanded, end="")
    # Optionally write to file
    if getattr(args, "output_file", None):
        try:
            Path(args.output_file).write_text(expanded, encoding="utf-8")
            print(f"\nWritten expanded output to: {args.output_file}", file=sys.stderr)
        except Exception as e:
            print(f"\nWarning: failed writing to '{args.output_file}': {e}", file=sys.stderr)
    # Optionally copy to clipboard
    if getattr(args, "copy_to_clipboard", False):
        ok, msg = utils.copy_to_clipboard(expanded)
        print(msg, file=sys.stderr)
