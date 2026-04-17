"""Resolve CLI inputs to a list of files.

Inputs may be file paths, directories, globs, or query strings. Sets are
defined as queries (see ``sets.py``) and are resolved through the same
AST evaluator as any other query.
"""
from __future__ import annotations

import fnmatch
import glob as glob_lib
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set

from . import config, manifest, query_parser, sets, utils
from .config import AppConfig


_DEFAULT_IGNORE_DIRS = utils.DEFAULT_IGNORE_DIRS


# ---------------------------------------------------------------------------
# Glob-to-regex translation
# ---------------------------------------------------------------------------
#
# Glob semantics (matching common developer expectations / gitignore / git-ls):
#   *        zero or more characters, excluding the path separator `/`
#   ?        exactly one character, excluding `/`
#   [abc]    character class (may be negated with `!` or `^`)
#   **       any sequence of characters including `/`
#   **/      zero or more complete path components (so `foo/**/bar` matches
#            `foo/bar` as well as `foo/x/y/bar`)
#
# ``fnmatch.translate`` does not implement any of these correctly for paths —
# its `*` spans `/`, and `**` collapses to two independent `.*` groups.

def _glob_to_regex(pattern: str) -> str:
    i = 0
    n = len(pattern)
    out: List[str] = []
    while i < n:
        c = pattern[i]
        if c == "*":
            if i + 1 < n and pattern[i + 1] == "*":
                # `**/` swallows zero or more complete path components.
                if i + 2 < n and pattern[i + 2] == "/":
                    out.append("(?:.*/)?")
                    i += 3
                    continue
                # `**` at end or followed by non-slash matches anything.
                out.append(".*")
                i += 2
                continue
            out.append("[^/]*")
            i += 1
            continue
        if c == "?":
            out.append("[^/]")
            i += 1
            continue
        if c == "[":
            j = i + 1
            if j < n and pattern[j] in "!^":
                j += 1
            if j < n and pattern[j] == "]":
                j += 1
            while j < n and pattern[j] != "]":
                j += 1
            if j >= n:
                out.append(re.escape("["))
                i += 1
                continue
            body = pattern[i + 1 : j]
            if body.startswith("!"):
                body = "^" + body[1:]
            out.append("[" + body + "]")
            i = j + 1
            continue
        out.append(re.escape(c))
        i += 1
    return r"(?s:" + "".join(out) + r")\Z"


def _path_matches(pattern: str, rel_path: str) -> bool:
    return bool(re.match(_glob_to_regex(pattern), rel_path))


def evaluate_query_ast(
    ast_node: query_parser.AstNode,
    file_abs_path: Path,
    file_tags: Set[str],
    precalculated_set_memberships: Dict[str, Set[Path]],
    app_config: AppConfig,
) -> bool:
    node_type = type(ast_node)

    if node_type is query_parser.And:
        return all(
            evaluate_query_ast(op, file_abs_path, file_tags,
                               precalculated_set_memberships, app_config)
            for op in ast_node.operands
        )
    if node_type is query_parser.Or:
        return any(
            evaluate_query_ast(op, file_abs_path, file_tags,
                               precalculated_set_memberships, app_config)
            for op in ast_node.operands
        )
    if node_type is query_parser.Not:
        return not evaluate_query_ast(
            ast_node.operand, file_abs_path, file_tags,
            precalculated_set_memberships, app_config,
        )
    if node_type is query_parser.Tag:
        return ast_node.tag_name in file_tags
    if node_type is query_parser.PathTerm:
        rel = str(utils.get_relative_path_for_storage(file_abs_path,
                                                      app_config.project_root))
        return _path_matches(ast_node.pattern, rel)
    if node_type is query_parser.Set:
        members = precalculated_set_memberships.get(ast_node.set_name)
        return bool(members) and file_abs_path in members
    if node_type is query_parser.Untagged:
        return not file_tags
    if node_type is query_parser.All:
        return True
    raise TypeError(f"Unknown AST node: {node_type!r}")


def extract_set_names(ast_node: query_parser.AstNode) -> Set[str]:
    names: Set[str] = set()
    t = type(ast_node)
    if t is query_parser.Set:
        names.add(ast_node.set_name)
    elif t in (query_parser.And, query_parser.Or):
        for op in ast_node.operands:
            names |= extract_set_names(op)
    elif t is query_parser.Not:
        names |= extract_set_names(ast_node.operand)
    return names


# ---------------------------------------------------------------------------
# Set membership precalculation (queries only)
# ---------------------------------------------------------------------------

def _precalculate_sets(
    referenced: Set[str],
    set_definitions: Dict[str, str],
    manifest_entries: Dict[Path, Set[str]],
    app_config: AppConfig,
    _stack: Optional[Set[str]] = None,
) -> Dict[str, Set[Path]]:
    """Compute the set of matching absolute paths for each named set.

    Sets may reference other sets. Cycles raise ValueError.
    """
    _stack = _stack or set()
    result: Dict[str, Set[Path]] = {}

    for name in referenced:
        if name in result:
            continue
        if name in _stack:
            raise ValueError(f"Cycle detected in set definitions at '{name}'")
        if name not in set_definitions:
            print(f"Error: set '{name}' is not defined.", file=sys.stderr)
            result[name] = set()
            continue

        query_str = set_definitions[name]
        try:
            ast = query_parser.parse_query(query_str)
        except ValueError as e:
            print(
                f"Error: set '{name}' has invalid query '{query_str}': {e}",
                file=sys.stderr,
            )
            result[name] = set()
            continue

        nested = extract_set_names(ast) - {name}
        if nested:
            nested_memberships = _precalculate_sets(
                nested, set_definitions, manifest_entries,
                app_config, _stack | {name},
            )
        else:
            nested_memberships = {}

        members: Set[Path] = set()
        for abs_path, tags in manifest_entries.items():
            if evaluate_query_ast(ast, abs_path, tags, nested_memberships, app_config):
                members.add(abs_path)
        result[name] = members

    return result


# ---------------------------------------------------------------------------
# Hybrid input resolution
# ---------------------------------------------------------------------------

def _looks_like_query(item: str) -> bool:
    """Heuristic: does this string look like a query rather than a path?

    Any colon-prefixed term (tag:, path:, set:, t:, p:, s:) or bare keyword
    (all, untagged, is, AND/OR/NOT) is treated as a query.
    """
    stripped = item.strip()
    if not stripped:
        return False
    lowered = stripped.lower()
    if stripped == "*":
        return True
    for kw in ("tag:", "path:", "set:", "t:", "p:", "s:"):
        if lowered.startswith(kw):
            return True
    if lowered in {"all", "untagged", "is"}:
        return True
    # Compound queries contain boolean operators surrounded by whitespace.
    tokens = {t.lower() for t in stripped.split()}
    if tokens & {"and", "or", "not"}:
        return True
    return False


def _expand_filesystem_input(item: str, app_config: AppConfig) -> Optional[List[Path]]:
    """Return a list of files if `item` is a file/dir/glob; else None.

    Returns None if the input should be interpreted as a query instead.
    """
    if _looks_like_query(item):
        return None

    base = app_config.project_root if app_config.project_root else Path.cwd()
    p = Path(item)
    abs_p = p.resolve(strict=False) if p.is_absolute() else (base / p).resolve(strict=False)

    if abs_p.is_file():
        return [abs_p]
    if abs_p.is_dir():
        files: List[Path] = []
        for sub in abs_p.rglob("*"):
            if not sub.is_file():
                continue
            try:
                rel = sub.relative_to(abs_p)
            except ValueError:
                continue
            if any(part in _DEFAULT_IGNORE_DIRS for part in rel.parts):
                continue
            files.append(sub.resolve(strict=False))
        return sorted(files)

    if any(c in item for c in "*?["):
        pattern = str(base / item) if not Path(item).is_absolute() else item
        matches = sorted({Path(g).resolve(strict=False)
                          for g in glob_lib.glob(pattern, recursive=True)
                          if Path(g).is_file()})
        if matches:
            return matches
        # Glob matched nothing; fall through to query interpretation.
        return None

    return None


def resolve_hybrid_inputs(
    app_config: AppConfig,
    inputs: List[str],
    exclude_patterns: Optional[List[str]] = None,
) -> List[Path]:
    """Resolve a mixed list of files, globs, directories, and queries.

    Input order is preserved. Duplicates are dropped stably (first occurrence
    wins). Globs/directories are expanded deterministically (sorted).
    """
    if not inputs:
        return []

    ordered: Dict[Path, None] = {}

    manifest_loaded = False
    manifest_entries: Dict[Path, Set[str]] = {}
    set_definitions: Optional[Dict[str, str]] = None
    precalculated_sets: Dict[str, Set[Path]] = {}

    def _ensure_manifest() -> None:
        nonlocal manifest_loaded
        if not manifest_loaded:
            manifest_entries.update(
                manifest._read_manifest(app_config.manifest_path, app_config.project_root)
            )
            manifest_loaded = True

    for item in inputs:
        fs = _expand_filesystem_input(item, app_config)
        if fs is not None:
            for p in fs:
                ordered.setdefault(p, None)
            continue

        # Otherwise, treat as a query.
        _ensure_manifest()
        try:
            ast = query_parser.parse_query(item)
        except ValueError as e:
            print(
                f"Warning: '{item}' is not a file/glob and is not a valid query: {e}",
                file=sys.stderr,
            )
            continue

        needed_sets = extract_set_names(ast) - set(precalculated_sets)
        if needed_sets:
            if set_definitions is None:
                set_definitions = sets._read_sets_config(app_config.sets_config_path)
            try:
                precalculated_sets.update(
                    _precalculate_sets(needed_sets, set_definitions,
                                       manifest_entries, app_config)
                )
            except ValueError as e:
                print(f"Error: {e}", file=sys.stderr)
                continue

        matches = [
            abs_path for abs_path, tags in manifest_entries.items()
            if evaluate_query_ast(ast, abs_path, tags, precalculated_sets, app_config)
        ]
        for p in sorted(matches):
            ordered.setdefault(p, None)

    result: List[Path] = list(ordered)

    if exclude_patterns:
        result = [p for p in result
                  if not _is_excluded(p, exclude_patterns, app_config.project_root)]

    return result


def _is_excluded(path: Path,
                 patterns: List[str],
                 project_root: Optional[Path]) -> bool:
    """Match `path` against user-supplied exclude patterns.

    A trailing slash (`foo/`) is treated as "anything under this directory" —
    i.e. a prefix match against the relative path. This mirrors gitignore's
    mental model for directory excludes. All other patterns use standard
    fnmatch semantics.
    """
    rel = str(utils.get_relative_path_for_display(path, project_root))
    for pat in patterns:
        if pat.endswith("/"):
            prefix = pat.rstrip("/")
            if not prefix:
                continue
            if rel == prefix or rel.startswith(prefix + "/"):
                return True
        elif fnmatch.fnmatch(rel, pat):
            return True
    return False


def resolve_files_by_query(app_config: AppConfig, query_string: str) -> List[Path]:
    """Convenience wrapper: resolve a single query string to a sorted list."""
    files = resolve_hybrid_inputs(app_config, [query_string])
    return sorted(files)
