# src/ctx/utils.py
import os
import sys
import shutil
import subprocess
from pathlib import Path
from typing import Set, Optional, Tuple, List, Dict

# Import DEBUG_ENABLED from config
from .config import DEBUG_ENABLED, PROJECT_ROOT_MARKER, CTX_SUBDIR_NAME

# --- Default ignore set (shared across discovery paths) ---
DEFAULT_IGNORE_DIRS = frozenset({
    ".git", ".ctx", "__pycache__", "node_modules", ".DS_Store",
    ".venv", "venv", ".mypy_cache", ".pytest_cache", ".ruff_cache",
})


def has_ignored_part(rel_parts) -> bool:
    """True if any path component is in DEFAULT_IGNORE_DIRS."""
    return any(part in DEFAULT_IGNORE_DIRS for part in rel_parts)


# --- Debugging ---
def debug_print(*args, **kwargs):
    """Prints debug messages only if CTX_DEBUG=1 environment variable is set."""
    if DEBUG_ENABLED:
        print("DEBUG:", *args, file=sys.stderr, **kwargs)

# --- Tag Parsing ---
def parse_tags(tag_string: Optional[str]) -> Set[str]:
    """Parses a space-separated tag string into a set."""
    if not tag_string:
        return set()
    tag_string_normalized = tag_string.replace(',', ' ')
    return {tag for tag in tag_string_normalized.strip().split() if tag}

# --- Path Manipulation ---
def get_absolute_path(file_rel_path: str) -> Path:
    """Gets an absolute path, resolving relative to CWD."""
    p = Path(file_rel_path)
    if p.is_absolute():
        # Even if absolute, resolve '.' and '..' components
        return p.resolve(strict=False)
    else:
        # Resolve relative to CWD
        return (Path.cwd() / p).resolve(strict=False)

def get_relative_path_for_storage(abs_path: Path, project_root: Optional[Path]) -> Path:
    """Determines the path to store (relative to project root if possible)."""
    if not project_root:
        # No project root, store absolute path
        return abs_path
    try:
        # Attempt to make relative to project root
        relative_path = abs_path.relative_to(project_root)
        return relative_path
    except ValueError:
        # Path is not under project root, store absolute path
        return abs_path
    except Exception as e:
        debug_print(f"Error making path relative '{abs_path}' vs root '{project_root}': {e}. Storing absolute.")
        return abs_path # Fallback to absolute

def get_relative_path_for_display(abs_path: Path, project_root: Optional[Path]) -> Path:
    """Determines the path to display (relative to project root or CWD if possible)."""
    # 1. Try relative to project_root if it exists
    if project_root:
        try:
            return abs_path.relative_to(project_root)
        except ValueError:
            # Path is not inside project_root, fall through to try CWD
            pass
        except Exception as e:
            # Handle potential errors during relative_to calculation
            debug_print(f"Error making path relative to root '{abs_path}' vs '{project_root}': {e}. Trying CWD.")
            pass # Fall through

    # 2. If no project_root or not relative to it, try relative to CWD
    try:
        return abs_path.relative_to(Path.cwd())
    except ValueError:
        # Not relative to CWD either, return the original absolute path
        return abs_path
    except Exception as e:
        # Handle potential errors during relative_to calculation
        debug_print(f"Error making path relative to CWD '{abs_path}' vs '{Path.cwd()}': {e}. Returning absolute.")
        return abs_path # Fallback to absolute path

def resolve_manifest_path(stored_path_str: str, project_root: Optional[Path]) -> Path:
    """Resolves a path string (potentially relative) from the manifest to an absolute Path."""
    stored_path = Path(stored_path_str)
    if stored_path.is_absolute():
        return stored_path.resolve(strict=False)
    elif project_root:
         # Resolve relative to project root
         return (project_root / stored_path).resolve(strict=False)

    else:
         # No project root, resolve relative to CWD (less reliable)
         # This warning should now only appear if project_root was truly None
         debug_print(f"Warning: Resolving relative manifest path '{stored_path_str}' against CWD "
                      f"({Path.cwd()}) because no project root was provided/found.")
         return (Path.cwd() / stored_path).resolve(strict=False)


# --- Project Root Finding ---
def find_project_root(start: Optional[Path] = None) -> Optional[Path]:
    """
    Finds the project root containing .git (dir or file, for worktrees) or .ctx-root.
    Searches upwards starting from `start` (defaults to CWD).
    Returns the Path object of the root directory or None if not found.
    """
    d = (start if start is not None else Path.cwd()).resolve()
    while True:
        git_path = d / ".git"
        if git_path.is_dir() or git_path.is_file():
            debug_print(f"Project root found at: {d}")
            return d
        if (d / PROJECT_ROOT_MARKER).is_file():
            debug_print(f"Project root found at: {d}")
            return d

        if d == d.parent:
            debug_print("Reached filesystem root without finding project root marker.")
            return None

        d = d.parent

# --- Git Integration ---
_git_executable_path: Optional[str] = None
_git_checked: bool = False
_is_git_repo_checked: Dict[Path, bool] = {} # Cache per project root
_is_git_repo: Dict[Path, bool] = {}        # Cache per project root

def _check_git_availability(project_root: Optional[Path]):
    """Checks for git executable and if project root is a repo, caches results."""
    global _git_checked, _git_executable_path, _is_git_repo_checked, _is_git_repo

    if not _git_checked:
        _git_executable_path = shutil.which("git")
        if not _git_executable_path:
            debug_print("Git executable not found in PATH.")
        else:
            debug_print(f"Git executable found at: {_git_executable_path}")
        _git_checked = True

    if project_root and _git_executable_path:
        if project_root not in _is_git_repo_checked:
            git_path = project_root / ".git"
            is_repo = git_path.is_dir() or git_path.is_file()
            _is_git_repo[project_root] = is_repo
            _is_git_repo_checked[project_root] = True
            if is_repo:
                debug_print(f"Project root '{project_root}' appears to be a Git repository.")
            else:
                debug_print(f"Project root '{project_root}' does not contain a .git entry.")





_git_executable_path: Optional[str] = None
_git_checked: bool = False
_is_git_repo_checked: Dict[Path, bool] = {} # Cache per project root
_is_git_repo: Dict[Path, bool] = {}        # Cache per project root

def is_file_gitignored(filepath: Path, project_root: Optional[Path]) -> bool:
    """Checks if a filepath is ignored by git using 'git check-ignore'. Returns False if git is unavailable or not a repo."""
    global _git_executable_path, _is_git_repo
    _check_git_availability(project_root) # Ensure checks have run

    if not _git_executable_path or not project_root or not _is_git_repo.get(project_root, False):
        # Cannot check if git isn't found, no project root, or not a git repo
        return False

    try:
        abs_filepath = filepath.resolve(strict=False)
    except Exception as e:
        debug_print(f"Warning: Could not resolve path {filepath} for git check-ignore: {e}. Assuming not ignored.")
        return False

    cmd = [_git_executable_path, 'check-ignore', '--quiet', str(abs_filepath)]
    debug_print(f"Running git check-ignore: {cmd} in {project_root}")

    try:
        result = subprocess.run(
            cmd,
            cwd=project_root,
            capture_output=True,
            text=True,
            check=False
        )
        debug_print(f"git check-ignore result: exit_code={result.returncode}, stdout='{result.stdout}', stderr='{result.stderr}'")

        if result.returncode == 0:
            return True # File is ignored
        elif result.returncode == 1:
            return False # File is not ignored
        else:
            print(f"Warning: 'git check-ignore' failed for {abs_filepath} (exit code {result.returncode}). Assuming not ignored.", file=sys.stderr)
            if result.stderr:
                print(f"Git stderr: {result.stderr.strip()}", file=sys.stderr)
            return False
    except FileNotFoundError:
        print("Warning: Git command not found during execution. Cannot check gitignore.", file=sys.stderr)
        _git_executable_path = None # Mark as unavailable
        return False
    except Exception as e:
        print(f"Warning: Error running 'git check-ignore' for {abs_filepath}: {e}. Assuming not ignored.", file=sys.stderr)
        return False

# --- Clipboard Integration ---
def copy_to_clipboard(text: str) -> Tuple[bool, str]:
    """Tries to copy text to the system clipboard. Returns (success_bool, message_string)."""
    clipboard_cmd: Optional[List[str]] = None
    cmd_name = "unknown"
    try:
        if sys.platform == "darwin":
            if shutil.which("pbcopy"):
                clipboard_cmd = ["pbcopy"]
                cmd_name = "pbcopy"
        elif sys.platform == "win32":
            if shutil.which("clip"):
                clipboard_cmd = ["clip"]
                cmd_name = "clip"
        else: # Linux/other POSIX
            if shutil.which("xclip"):
                clipboard_cmd = ["xclip", "-selection", "clipboard"]
                cmd_name = "xclip"
            elif shutil.which("xsel"):
                clipboard_cmd = ["xsel", "--clipboard", "--input"]
                cmd_name = "xsel"
    except Exception as e:
        msg = f"Warning: Error while detecting clipboard command: {e}"
        debug_print(msg)
        # Continue to check if clipboard_cmd was found anyway

    if not clipboard_cmd:
        return False, "Error: No clipboard command found (tried pbcopy, clip, xclip, xsel). Cannot copy."

    try:
        process = subprocess.run(
            clipboard_cmd,
            input=text,
            encoding='utf-8',
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )
        return True, f"Copied via '{cmd_name}'."

    except FileNotFoundError:
        return False, f"Error: Clipboard command '{cmd_name}' not found."
    except subprocess.CalledProcessError as e:
        stderr_info = f" Stderr: {e.stderr.strip()}" if e.stderr else ""
        stdout_info = f" Stdout: {e.stdout.strip()}" if e.stdout else ""
        return False, f"Error running clipboard command '{cmd_name}': Exit code {e.returncode}.{stderr_info}{stdout_info}"
    except Exception as e:
        return False, f"An unexpected error occurred during clipboard operation: {e}"
