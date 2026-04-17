"""Named context sets.

A set is just a named query string in the unified query language. The old
include/exclude tag-filter model has been removed. Storage is JSON:

    {
      "backend": {"query": "tag:python AND NOT tag:tests"},
      "_all_":   {"query": "*"},
      "_none_":  {"query": "NOT *"}
    }
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Dict

from . import config, query_parser, utils
from . import main as main_module
from .config import AppConfig


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

def _read_sets_config(sets_config_path: Path) -> Dict[str, str]:
    """Return a mapping of set_name -> query string."""
    if not sets_config_path.is_file():
        return {}
    try:
        raw = sets_config_path.read_text(encoding="utf-8").strip()
        if not raw:
            return {}
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError) as e:
        print(
            f"Warning: could not parse sets config {sets_config_path}: {e}",
            file=sys.stderr,
        )
        return {}

    result: Dict[str, str] = {}
    if not isinstance(data, dict):
        print(
            f"Warning: sets config {sets_config_path} must be a JSON object.",
            file=sys.stderr,
        )
        return {}

    for name, entry in data.items():
        if not isinstance(name, str) or not name:
            continue
        if isinstance(entry, str):
            result[name] = entry
        elif isinstance(entry, dict) and isinstance(entry.get("query"), str):
            result[name] = entry["query"]
        else:
            print(
                f"Warning: skipping set '{name}' with unrecognized value.",
                file=sys.stderr,
            )
    return result


def _write_sets_config(sets_config_path: Path, definitions: Dict[str, str]) -> None:
    # Always persist defaults alongside whatever the user has defined.
    merged = dict(definitions)
    merged.setdefault(config.DEFAULT_SET_NAME, config.DEFAULT_SET_QUERY)
    merged.setdefault(config.NONE_SET_NAME, config.NONE_SET_QUERY)

    payload = {name: {"query": merged[name]} for name in sorted(merged)}
    tmp = sets_config_path.with_suffix(sets_config_path.suffix + ".tmp")
    try:
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        shutil.move(str(tmp), str(sets_config_path))
    except OSError as e:
        print(f"Error writing sets config {sets_config_path}: {e}", file=sys.stderr)
        if tmp.exists():
            try: tmp.unlink()
            except OSError: pass


def ensure_default_sets(sets_config_path: Path) -> None:
    definitions = _read_sets_config(sets_config_path)
    if (
        definitions.get(config.DEFAULT_SET_NAME) == config.DEFAULT_SET_QUERY
        and definitions.get(config.NONE_SET_NAME) == config.NONE_SET_QUERY
    ):
        return
    _write_sets_config(sets_config_path, definitions)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def _validate_query(query_str: str) -> bool:
    try:
        query_parser.parse_query(query_str)
        return True
    except ValueError as e:
        print(f"Error: invalid query: {e}", file=sys.stderr)
        return False


def cmd_set_define(args: argparse.Namespace, app_config: AppConfig) -> None:
    main_module.ensure_ctx_dir(app_config)

    name: str = args.name
    if not name or name.isspace() or name in config.RESERVED_SET_NAMES:
        print(f"Error: invalid or reserved set name '{name}'.", file=sys.stderr)
        sys.exit(1)

    query_str: str = args.query
    if not query_str or not query_str.strip():
        print("Error: set query cannot be empty.", file=sys.stderr)
        sys.exit(1)
    if not _validate_query(query_str):
        sys.exit(1)

    definitions = _read_sets_config(app_config.sets_config_path)
    existing = definitions.get(name)
    if existing == query_str:
        print(f"Set '{name}' unchanged.")
        return

    definitions[name] = query_str
    _write_sets_config(app_config.sets_config_path, definitions)
    action = "Updated" if existing is not None else "Added"
    print(f"{action} set '{name}': {query_str}")


def cmd_set_list(args: argparse.Namespace, app_config: AppConfig) -> None:
    main_module.ensure_ctx_dir(app_config)
    definitions = _read_sets_config(app_config.sets_config_path)
    if not definitions:
        print("(no sets defined)")
        return
    for name in sorted(definitions):
        print(f"{name}\t{definitions[name]}")


def cmd_set_remove(args: argparse.Namespace, app_config: AppConfig) -> None:
    main_module.ensure_ctx_dir(app_config)
    name = args.name
    if name in config.RESERVED_SET_NAMES:
        print(f"Error: cannot remove default set '{name}'.", file=sys.stderr)
        sys.exit(1)
    definitions = _read_sets_config(app_config.sets_config_path)
    if name not in definitions:
        print(f"Set '{name}' not found.")
        return
    del definitions[name]
    _write_sets_config(app_config.sets_config_path, definitions)
    print(f"Removed set '{name}'.")


def cmd_clear(args: argparse.Namespace, app_config: AppConfig) -> None:
    manifest_p = app_config.manifest_path
    sets_p = app_config.sets_config_path

    warning = (
        f"\nThis will permanently delete:\n"
        f"  Manifest: {manifest_p}\n"
        f"  Sets:     {sets_p}\n"
        f"\nContinue? [y/N] "
    )
    try:
        sys.stdout.flush()
        sys.stderr.flush()
        confirm = input(warning)
    except (EOFError, KeyboardInterrupt):
        print("\nAborted.", file=sys.stderr)
        sys.exit(1)

    if confirm.strip().lower() not in ("y", "yes"):
        print("Aborted.")
        return

    errors = False
    try:
        manifest_p.write_text("", encoding="utf-8")
    except OSError as e:
        print(f"Error clearing {manifest_p}: {e}", file=sys.stderr)
        errors = True

    try:
        sets_p.write_text("", encoding="utf-8")
        ensure_default_sets(sets_p)
    except OSError as e:
        print(f"Error clearing {sets_p}: {e}", file=sys.stderr)
        errors = True

    if errors:
        sys.exit(1)
    print("Cleared manifest and sets.")
