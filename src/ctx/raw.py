# src/ctx/raw.py
import sys
import re
import shlex
import subprocess
from pathlib import Path
from typing import List, Optional
import argparse

# Relative imports
from . import utils
from .config import AppConfig




# ---------- Inline include expansion helpers ----------

# Line-based @filepath directive (whole line)
_include_line_re = re.compile(
    r'''^(?P<indent>\s*)@(?P<raw>(?:"[^"]+"|'[^']+'|[^\s#]+)(?:#L\d+(?:-L?\d+)?)?)\s*$'''
)
# Embedded @@filepath@@ tokens anywhere in text (supports line slices like @@file#L1-10@@)
_embedded_include_re = re.compile(r'@@(?P<raw>(?:[^@]|@(?!@))+?)@@')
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

def _read_and_slice(abs_path: Path, start: Optional[int], end: Optional[int]) -> str:
    """Helper to read a file and apply line slicing."""
    try:
        text = abs_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return f"[Error: file '{abs_path.name}' is not valid UTF-8]"
    except Exception as e:
        return f"[Error: failed to read '{abs_path.name}': {e}]"

    if start is not None:
        if start < 1:
            start = 1
        lines = text.splitlines(keepends=False)
        last = len(lines)
        end = end if end is not None else start
        if end < start:
            end = start
        text = "\n".join(lines[start - 1 : min(end, last)])

    return text

def expand_embedded_includes(text: str, args: argparse.Namespace, app_config: AppConfig) -> str:
    """
    Expands @@path/to/file@@ tokens found anywhere in the text.
    These are expanded IN-PLACE, without START/END markers, and stripped of trailing whitespace.
    Useful for mid-sentence file content insertion.
    """
    if not text:
        return text

    restrict_to_root = not getattr(args, "allow_outside_root", False)

    def replace_match(match):
        raw_target = match.group('raw')
        try:
            target_path_str, start, end = _parse_include_target(raw_target)
            abs_path = _resolve_include_path(target_path_str, app_config)

            if restrict_to_root and app_config.project_root:
                try:
                    abs_path.relative_to(app_config.project_root)
                except ValueError:
                    return f"[Error: Skipping include outside project root: {raw_target}]"

            content = _read_and_slice(abs_path, start, end)
            return content.strip()  # Strip for inline/embedded usage
        except Exception as e:
            return f"[Error expanding @@{raw_target}@@: {e}]"

    return _embedded_include_re.sub(replace_match, text)

def expand_inline_includes(prompt_text: str, args: argparse.Namespace, app_config: AppConfig) -> str:
    """
    Expands @path/to/file lines (whole line directives with START/END markers).
    Note: @@filepath@@ embedded includes are handled separately by expand_embedded_includes().
    """
    if not prompt_text:
        return prompt_text
    restrict_to_root = not getattr(args, "allow_outside_root", False)
    wrap_markers = not getattr(args, "no_include_markers", False)
    out_lines: List[str] = []
    for line in prompt_text.splitlines(keepends=True):
        # Escape: '@@@file' at line start -> output '@@file' literally (triple @ -> double @)
        # This allows escaping embedded includes if needed
        stripped = line.lstrip()
        if stripped.startswith('@@@') and not stripped.startswith('@@@@'):
            indent_len = len(line) - len(stripped)
            indent = line[:indent_len]
            rest = stripped[1:]  # Remove one @
            out_lines.append(indent + rest)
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


def process_full_expansion(text: str, args: argparse.Namespace, app_config: AppConfig) -> str:
    """
    Main entry point to expand all directives:
    1. @@embedded@@ inline includes (no markers, stripped)
    2. @line includes (with START/END markers)
    3. git diff commands (if enabled)
    """
    if not text:
        return text
    # 1. Expand embedded @@filepath@@ tokens first
    expanded = expand_embedded_includes(text, args, app_config)
    # 2. Expand line-based @filepath directives
    expanded = expand_inline_includes(expanded, args, app_config)
    # 3. Expand git diffs (if enabled)
    expanded = expand_inline_git_diffs(expanded, args, app_config)
    return expanded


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

    # Process all expansions
    expanded = process_full_expansion(template_text, args, app_config)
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
