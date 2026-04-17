"""Manifest: tracks files and their tags.

Storage format is real TSV:
    <relative-or-absolute-path>\t<space-separated-tags>\n
The tag column is optional. Paths containing tab characters are rejected on
write. No magic delimiters are used.
"""
from __future__ import annotations

import argparse
import glob as glob_lib
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from . import config, utils
from . import main as main_module
from .config import AppConfig


# ---------------------------------------------------------------------------
# Storage primitives
# ---------------------------------------------------------------------------

def _read_manifest(manifest_path: Path,
                   project_root_override: Optional[Path] = None) -> Dict[Path, Set[str]]:
    entries: Dict[Path, Set[str]] = {}
    if not manifest_path.is_file():
        return entries

    try:
        text = manifest_path.read_text(encoding="utf-8")
    except OSError as e:
        print(f"Warning: could not read manifest {manifest_path}: {e}", file=sys.stderr)
        return entries

    project_root = (
        project_root_override
        if project_root_override is not None
        else utils.find_project_root()
    )

    for i, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.rstrip("\n")
        if not line.strip():
            continue

        parts = line.split("\t", 1)
        path_str = parts[0].strip()
        tags_str = parts[1].strip() if len(parts) > 1 else ""
        if not path_str:
            utils.debug_print(f"Skipping empty path on manifest line {i}")
            continue

        try:
            abs_path = utils.resolve_manifest_path(path_str, project_root)
            entries[abs_path] = utils.parse_tags(tags_str)
        except Exception as e:
            print(
                f"Warning: malformed manifest line {i} in {manifest_path}: '{line}'. {e}",
                file=sys.stderr,
            )

    return entries


def _write_manifest(manifest_path: Path,
                    entries: Dict[Path, Set[str]],
                    project_root: Optional[Path]) -> None:
    lines: List[str] = []

    def sort_key(item: Tuple[Path, Set[str]]) -> str:
        return str(utils.get_relative_path_for_storage(item[0], project_root))

    for abs_path, tags in sorted(entries.items(), key=sort_key):
        stored = str(utils.get_relative_path_for_storage(abs_path, project_root))
        if "\t" in stored or "\n" in stored:
            print(
                f"Warning: skipping path containing tab/newline (cannot store safely): {stored!r}",
                file=sys.stderr,
            )
            continue
        if tags:
            lines.append(f"{stored}\t{' '.join(sorted(tags))}\n")
        else:
            lines.append(f"{stored}\n")

    tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.writelines(lines)
        shutil.move(str(tmp), str(manifest_path))
    except OSError as e:
        print(f"Error writing manifest {manifest_path}: {e}", file=sys.stderr)
        if tmp.exists():
            try: tmp.unlink()
            except OSError: pass


def _update_manifest(manifest_path: Path,
                     project_root: Optional[Path],
                     updates: Dict[Path, Optional[Set[str]]]) -> Tuple[int, int, int]:
    """Apply updates; None value means remove. Returns (added, updated, removed)."""
    added = updated = removed = 0
    current = _read_manifest(manifest_path, project_root)
    changed = False

    for abs_path, new_tags in updates.items():
        exists = abs_path in current
        if new_tags is None:
            if exists:
                del current[abs_path]
                removed += 1
                changed = True
        else:
            if exists:
                if current[abs_path] != new_tags:
                    current[abs_path] = new_tags
                    updated += 1
                    changed = True
            else:
                current[abs_path] = new_tags
                added += 1
                changed = True

    if changed:
        _write_manifest(manifest_path, current, project_root)
    return added, updated, removed


# ---------------------------------------------------------------------------
# Input resolution helpers
# ---------------------------------------------------------------------------

def _is_glob(item: str) -> bool:
    return any(c in item for c in "*?[")


def _expand_input_to_paths(item: str,
                           project_root: Optional[Path]) -> List[Path]:
    """Resolve a single CLI input string to a list of regular file paths.

    Relative inputs are resolved against project_root if available, else CWD.
    Globs and directories are expanded (sorted); only regular files are
    returned. Directory recursion skips ``utils.DEFAULT_IGNORE_DIRS`` so
    ``ctx manifest add .`` does not sweep up ``.git``, ``.ctx``,
    ``node_modules`` and similar internals.
    """
    base = project_root if project_root else Path.cwd()

    if _is_glob(item):
        pattern = str(base / item) if not Path(item).is_absolute() else item
        files: List[Path] = []
        for match in glob_lib.glob(pattern, recursive=True):
            p = Path(match)
            if not p.is_file():
                continue
            resolved = p.resolve(strict=False)
            rel_parts: tuple
            try:
                rel_parts = resolved.relative_to(base).parts if project_root else ()
            except ValueError:
                rel_parts = ()
            if utils.has_ignored_part(rel_parts):
                continue
            files.append(resolved)
        return sorted(set(files))

    p = Path(item)
    abs_p = p.resolve(strict=False) if p.is_absolute() else (base / p).resolve(strict=False)

    if abs_p.is_dir():
        collected: List[Path] = []
        for sub in abs_p.rglob("*"):
            if not sub.is_file():
                continue
            try:
                rel_parts = sub.relative_to(abs_p).parts
            except ValueError:
                rel_parts = ()
            if utils.has_ignored_part(rel_parts):
                continue
            collected.append(sub.resolve(strict=False))
        return sorted(set(collected))

    return [abs_p]


def _match_manifest_paths(patterns_or_paths: List[str],
                          current_entries: Dict[Path, Set[str]],
                          project_root: Optional[Path]) -> Set[Path]:
    """Return manifest keys that match the given paths or glob patterns."""
    base = project_root if project_root else Path.cwd()
    matched: Set[Path] = set()

    direct: List[str] = []
    patterns: List[str] = []
    for item in patterns_or_paths:
        (patterns if _is_glob(item) else direct).append(item)

    for path_str in direct:
        p = Path(path_str)
        abs_p = p.resolve(strict=False) if p.is_absolute() else (base / p).resolve(strict=False)
        if abs_p in current_entries:
            matched.add(abs_p)
        else:
            display = utils.get_relative_path_for_display(abs_p, project_root)
            print(f"Warning: '{display}' is not in the manifest.", file=sys.stderr)

    for pattern in patterns:
        hit = False
        for abs_path in current_entries:
            rel = utils.get_relative_path_for_storage(abs_path, project_root)
            try:
                if Path(str(rel)).match(pattern):
                    matched.add(abs_path)
                    hit = True
            except Exception as e:
                utils.debug_print(f"match error for {pattern} vs {rel}: {e}")
        if not hit:
            print(f"Warning: pattern '{pattern}' matched no manifest entries.", file=sys.stderr)

    return matched


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_manifest_add(args: argparse.Namespace, app_config: AppConfig) -> None:
    utils.debug_print(f"manifest add: {args}")
    main_module.ensure_ctx_dir(app_config)

    tags: Set[str] = set(args.tags) if getattr(args, "tags", None) else set()
    files_arg: List[str] = args.files

    if not files_arg:
        print("Error: no files, directories, or patterns given.", file=sys.stderr)
        return

    candidate_files: List[Path] = []
    seen: Set[Path] = set()
    for item in files_arg:
        for p in _expand_input_to_paths(item, app_config.project_root):
            if p not in seen:
                seen.add(p)
                candidate_files.append(p)

    if not candidate_files:
        print("No files resolved from inputs.")
        return

    utils._check_git_availability(app_config.project_root)

    updates: Dict[Path, Optional[Set[str]]] = {}
    skipped_ignored = 0
    for abs_path in candidate_files:
        if not args.no_ignore and abs_path.exists():
            if utils.is_file_gitignored(abs_path, app_config.project_root):
                skipped_ignored += 1
                continue
        updates[abs_path] = tags

    if not updates:
        print("No files eligible for adding (all gitignored?).")
        return

    added, updated, _ = _update_manifest(
        app_config.manifest_path, app_config.project_root, updates
    )
    print(f"Added {added}, updated {updated}, skipped gitignored {skipped_ignored}.")


def cmd_manifest_list(args: argparse.Namespace, app_config: AppConfig) -> None:
    main_module.ensure_ctx_dir(app_config)
    entries = _read_manifest(app_config.manifest_path, app_config.project_root)
    if not entries:
        print("(manifest is empty)")
        return

    filter_tags: Optional[Set[str]] = None
    if getattr(args, "tags", None):
        filter_tags = set(args.tags) if isinstance(args.tags, list) else utils.parse_tags(args.tags)

    untagged_only = bool(getattr(args, "untagged", False))
    if filter_tags and untagged_only:
        print("Error: cannot use --tags and --untagged together.", file=sys.stderr)
        sys.exit(1)

    def keep(tags: Set[str]) -> bool:
        if filter_tags and not filter_tags.issubset(tags):
            return False
        if untagged_only and tags:
            return False
        return True

    shown = 0
    for abs_path, tags in sorted(
        entries.items(),
        key=lambda it: str(utils.get_relative_path_for_display(it[0], app_config.project_root)),
    ):
        if not keep(tags):
            continue
        display = utils.get_relative_path_for_display(abs_path, app_config.project_root)
        if tags:
            print(f"{display}\t{' '.join(sorted(tags))}")
        else:
            print(str(display))
        shown += 1

    if shown == 0:
        print("(no entries match filters)")


def cmd_manifest_remove(args: argparse.Namespace, app_config: AppConfig) -> None:
    main_module.ensure_ctx_dir(app_config)
    specs: List[str] = args.files
    if not specs:
        print("No files or patterns specified.", file=sys.stderr)
        return

    current = _read_manifest(app_config.manifest_path, app_config.project_root)
    if not current:
        print("(manifest is empty)")
        return

    to_remove = _match_manifest_paths(specs, current, app_config.project_root)
    if not to_remove:
        print("No matching manifest entries.")
        return

    updates: Dict[Path, Optional[Set[str]]] = {p: None for p in to_remove}
    _, _, removed = _update_manifest(
        app_config.manifest_path, app_config.project_root, updates
    )
    print(f"Removed {removed} entries.")


def cmd_manifest_tag(args: argparse.Namespace, app_config: AppConfig) -> None:
    main_module.ensure_ctx_dir(app_config)
    tags_to_add: Set[str] = set(args.tags) if args.tags else set()
    if not tags_to_add:
        print("Error: no tags to add.", file=sys.stderr)
        return
    if not args.files:
        print("Error: no files or patterns specified.", file=sys.stderr)
        return

    current = _read_manifest(app_config.manifest_path, app_config.project_root)
    if not current:
        print("(manifest is empty)")
        return

    targets = _match_manifest_paths(args.files, current, app_config.project_root)
    if not targets:
        return

    final_targets: Set[Path] = set()
    if not getattr(args, "no_ignore", False):
        for p in targets:
            if utils.is_file_gitignored(p, app_config.project_root):
                continue
            final_targets.add(p)
    else:
        final_targets = targets

    updates: Dict[Path, Optional[Set[str]]] = {}
    for p in final_targets:
        new_tags = current[p] | tags_to_add
        if new_tags != current[p]:
            updates[p] = new_tags

    if not updates:
        print("No tag updates needed.")
        return

    _, updated, _ = _update_manifest(
        app_config.manifest_path, app_config.project_root, updates
    )
    print(f"Tagged {updated} entries with {sorted(tags_to_add)}.")


def cmd_manifest_untag(args: argparse.Namespace, app_config: AppConfig) -> None:
    main_module.ensure_ctx_dir(app_config)
    tags_to_remove: Set[str] = set(args.tags) if args.tags else set()
    if not tags_to_remove:
        print("Error: no tags to remove.", file=sys.stderr)
        return
    if not args.files:
        print("Error: no files or patterns specified.", file=sys.stderr)
        return

    current = _read_manifest(app_config.manifest_path, app_config.project_root)
    if not current:
        print("(manifest is empty)")
        return

    targets = _match_manifest_paths(args.files, current, app_config.project_root)
    if not targets:
        return

    updates: Dict[Path, Optional[Set[str]]] = {}
    for p in targets:
        new_tags = current[p] - tags_to_remove
        if new_tags != current[p]:
            updates[p] = new_tags

    if not updates:
        print("No tag updates needed.")
        return

    _, updated, _ = _update_manifest(
        app_config.manifest_path, app_config.project_root, updates
    )
    print(f"Untagged {updated} entries, removed tags {sorted(tags_to_remove)}.")


def cmd_list_tags(args: argparse.Namespace, app_config: AppConfig) -> None:
    entries = _read_manifest(app_config.manifest_path, app_config.project_root)
    all_tags: Set[str] = set()
    for tags in entries.values():
        all_tags.update(tags)
    if not all_tags:
        print("(no tags in manifest)")
        return
    for tag in sorted(all_tags):
        print(tag)
