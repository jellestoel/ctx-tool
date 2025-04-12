# src/ctx/cli.py
import argparse
import sys
from typing import Optional
# Need config for the placeholder epilog
from . import config # Assuming config.py is in the same directory

from . import manifest
from . import sets
from . import context
from . import buffer


from .config import AppConfig

# from . import sets # Uncomment when sets commands are implemented
# from . import buffer # Uncomment when buffer commands (show/copy/list files) are implemented
# from . import commands # Example if 'clear' lives elsewhere

# --- Helper for Epilog (Placeholder - Needs AppConfig) ---
def create_epilog(app_config=None) -> str:
    # TODO: Pass app_config later to show actual paths
    # For now, just a placeholder
    ctx_dir_display = f"'{config.CTX_SUBDIR_NAME}' directory" if not app_config else app_config.ctx_dir
    proj_root_display = "project root" if not app_config else app_config.project_root or "current directory"

    epilog_text = (
        f"\nContext is managed within the {ctx_dir_display}.\n"
        f"Project Root: {proj_root_display}\n"
        # f"Manifest: {app_config.manifest_path}\n" # Could add more detail
    )
    return epilog_text

# --- Parser Setup ---
def setup_parser(app_config=None) -> argparse.ArgumentParser:
    """Sets up the argparse parser for all ctx commands."""

    epilog = "\nContext is managed within the '.ctx' directory found in your project root."

    parser = argparse.ArgumentParser(
        description="ctx: Manage project-local, tag-based context for LLMs.",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    subparsers = parser.add_subparsers(
        dest="command",
        title="Commands",
        metavar="<command>",
        required=True # Make a command required
    )

    # --- Manifest Commands ---
    parser_manifest = subparsers.add_parser("manifest", help="Manage the list of tracked files and their tags.")
    manifest_subparsers = parser_manifest.add_subparsers(dest="manifest_command", title="Manifest Commands", metavar="<subcommand>", required=True)
    # manifest add
    parser_manifest_add = manifest_subparsers.add_parser("add", help="Add file(s) by specific path(s) OR by glob pattern (--pattern). Skips gitignored files by default.")
    parser_manifest_add.add_argument("--tags", "-t", nargs="+", metavar="'T1 T2...'", help="Space-separated tags to apply (use quotes if needed).")
    parser_manifest_add.add_argument("--no-ignore", action="store_true", help="Add files even if they are ignored by git.")
    group_add = parser_manifest_add.add_mutually_exclusive_group(required=True)
    group_add.add_argument("files", nargs='*', default=None, help="Path(s) to specific file(s) to add (relative or absolute).")
    group_add.add_argument("--pattern", "-p", metavar="'GLOB_PATTERN'", default=None, help="Glob pattern to find files to add (e.g., 'src/**/*.py'). Quote if needed.")
    # manifest remove
    parser_manifest_remove = manifest_subparsers.add_parser("remove", aliases=["rm"], help="Remove file(s) or pattern matches from the manifest.")
    parser_manifest_remove.add_argument("files_or_patterns", nargs='+', help="Path(s) or glob pattern(s) of items to remove from manifest.")
    parser_manifest_remove.set_defaults(func=manifest.cmd_manifest_remove)
    # manifest tag
    parser_manifest_tag = manifest_subparsers.add_parser("tag", help="Add tag(s) to file(s) already in the manifest, found by path or pattern.")
    parser_manifest_add.set_defaults(func=manifest.cmd_manifest_add)
    parser_manifest_tag.add_argument("files_or_patterns", nargs='+', help="Path(s) or glob pattern(s) identifying files to tag.")
    parser_manifest_tag.add_argument( "--tags", "-t", dest="tags_to_add", metavar="TAG", nargs='+', required=True, help="Space-separated tag(s) to add.")
    parser_manifest_tag.add_argument("--no-ignore", action="store_true", help="Consider files even if they are ignored by git (they still must be in the manifest).")
    parser_manifest_tag.set_defaults(func=manifest.cmd_manifest_tag)
    # manifest untag
    parser_manifest_untag = manifest_subparsers.add_parser("untag", help="Remove tag(s) from file(s) in the manifest, found by path or pattern.")
    parser_manifest_untag.add_argument("files_or_patterns", nargs='+', help="Path(s) or glob pattern(s) identifying files to untag.")
    parser_manifest_untag.add_argument("--tags", "-t", dest="tags_to_remove", metavar="TAG", nargs='+', required=True, help="Space-separated tag(s) to remove.")
    parser_manifest_untag.set_defaults(func=manifest.cmd_manifest_untag)
    # manifest list
    parser_manifest_list = manifest_subparsers.add_parser("list", aliases=["ls"], help="List all tracked files in the manifest, optionally filter.")
    parser_manifest_list.add_argument("--tags", "-t", nargs="+", metavar="'T1 T2...'", help="Filter list to files matching ALL specified tags.")
    parser_manifest_list.add_argument("--untagged", action="store_true", help="Filter list to only show files with no tags.")
    parser_manifest_list.set_defaults(func=manifest.cmd_manifest_list)

    # --- Set Commands ---
    parser_set = subparsers.add_parser("set", help="Manage named context set definitions.")
    set_subparsers = parser_set.add_subparsers(dest="set_command", title="Set Commands", metavar="<subcommand>", required=True)
    # set define
    parser_set_define = set_subparsers.add_parser("define", help="Define or update a named context set based on include/exclude rules.")
    parser_set_define.add_argument("name", help="Name of the context set.")
    parser_set_define.add_argument("--include", "--inc", dest="include_spec", metavar="SPEC", help="Include rules: Tags ('+t1 t2', default), all ('+*'), untagged ('+').")
    parser_set_define.add_argument("--exclude", "--exc", dest="exclude_spec", metavar="SPEC", help="Exclude rules: Tags ('-t1 t2'), all ('-*'), untagged ('-').")
    parser_set_define.set_defaults(func=sets.cmd_set_define)
    # set remove
    parser_set_remove = set_subparsers.add_parser("remove", aliases=["rm"], help="Remove a named context set definition.")
    parser_set_remove.add_argument("name", help="Name of the set to remove.")
    parser_set_remove.set_defaults(func=sets.cmd_set_remove)
    # set list
    parser_set_list = set_subparsers.add_parser("list", aliases=["ls"], help="List all defined context sets and their rules.")
    parser_set_list.set_defaults(func=sets.cmd_set_list)

    # --- List Command (Top Level) ---
    parser_list = subparsers.add_parser("list", aliases=["ls"], help="List items (files in a set/filter, tags).")
    list_subparsers = parser_list.add_subparsers(dest="list_command", title="List Commands", metavar="<subcommand>", required=True)

    parser_list_files = list_subparsers.add_parser(
        "files",
        help="List files matching a set definition or ad-hoc filters."
    )
    parser_list_files.add_argument(
        "set_name", nargs='?', default=None, # Optional positional
        help="Name of the defined set whose files to list."
    )
    parser_list_files.add_argument(
        "--include", "--inc", dest="include_spec", metavar="SPEC",
        help="Include rules (e.g., '+t1 t2', '+*', '+'). Use if set_name is omitted."
    )
    parser_list_files.add_argument(
        "--exclude", "--exc", dest="exclude_spec", metavar="SPEC",
        help="Exclude rules (e.g., '-t1 t2', '-*', '-'). Can be used with --include."
    )
    parser_list_files.set_defaults(func=context.cmd_list_files) 
    # Link to function later: parser_list_files.set_defaults(func=...)

    # list tags
    parser_list_tags = list_subparsers.add_parser("tags", help="List all unique tags used across all files in the manifest.")
    parser_list_tags.set_defaults(func=manifest.cmd_list_tags) # Link to manifest.cmd_list_tags


    # --- Show Command --- -> Simplified definition
    parser_show = subparsers.add_parser("show", aliases=["view", "cat"], help="Concatenate and display content for files matching a set or filters.")
    parser_show.add_argument(
        "set_name", nargs='?', default=None,
        help="Name of the defined set to show."
    )
    parser_show.add_argument(
        "--include", "--inc", dest="include_spec", metavar="SPEC",
        help="Include rules (e.g., '+t1 t2', '+*', '+'). Use if set_name is omitted."
    )
    parser_show.add_argument(
        "--exclude", "--exc", dest="exclude_spec", metavar="SPEC",
        help="Exclude rules (e.g., '-t1 t2', '-*', '-'). Can be used with --include."
    )
    parser_show.set_defaults(func=buffer.cmd_show) # Link to buffer.cmd_show

    # --- Copy Command --- -> Simplified definition
    parser_copy = subparsers.add_parser("copy", aliases=["pbcopy", "clip"], help="Copy content for files matching a set or filters to clipboard.")
    parser_copy.add_argument(
        "set_name", nargs='?', default=None,
        help="Name of the defined set to copy."
    )
    parser_copy.add_argument(
        "--include", "--inc", dest="include_spec", metavar="SPEC",
        help="Include rules (e.g., '+t1 t2', '+*', '+'). Use if set_name is omitted."
    )
    parser_copy.add_argument(
        "--exclude", "--exc", dest="exclude_spec", metavar="SPEC",
        help="Exclude rules (e.g., '-t1 t2', '-*', '-'). Can be used with --include."
    )
    parser_copy.set_defaults(func=buffer.cmd_copy) # Link to buffer.cmd_copy

    # --- Clear Command ---
    parser_clear = subparsers.add_parser("clear", aliases=["clean", "reset"], help="Wipes manifest & sets config (prompts for confirmation).")
    parser_clear.set_defaults(func=sets.cmd_clear) # Link to sets.cmd_clear


    return parser

# --- Main Execution Logic ---
def parse_and_run(app_config): # Accept app_config
    """Parses arguments and eventually dispatches to command functions."""
    parser = setup_parser(app_config) # Pass app_config if needed for epilog

    if len(sys.argv) == 1:
        parser.print_help(sys.stderr)
        sys.exit(1)

    args = parser.parse_args()

    # --- Final Validation Logic ---
    command_needs_target_validation = (
        args.command in ["show", "copy"] or
        (args.command == "list" and getattr(args, 'list_command', None) == "files")
    )

    if command_needs_target_validation:
        # Get values safely
        set_name = getattr(args, 'set_name', None)
        include_spec = getattr(args, 'include_spec', None)
        exclude_spec = getattr(args, 'exclude_spec', None)

        # Determine subcommand string for error messages
        subcommand_str = f" {args.list_command}" if args.command == "list" else ""
        command_name = f"'{args.command}{subcommand_str}'"

        # Condition 1: Must provide EITHER set_name OR --include
        if set_name is None and include_spec is None:
            parser.error(f"Command {command_name} requires either a <set_name> or the --include flag.")

        # Condition 2: Cannot provide BOTH set_name AND filters
        if set_name is not None and (include_spec is not None or exclude_spec is not None):
             parser.error(f"Argument <set_name> ('{set_name}') cannot be used with --include or --exclude flags.")

        # Condition 3: Cannot use --exclude without --include (if set_name is not used)
        if set_name is None and exclude_spec is not None and include_spec is None:
             parser.error("Argument --exclude cannot be used without --include when not specifying a set_name.")


    # --- Command Dispatch ---
    if hasattr(args, 'func'):
        # Call the function associated with the command
        args.func(args, app_config) # Pass args and app_config
    else:
        # This should not happen if all commands link a function
        parser.print_error(f"Command implementation missing for: {' '.join(sys.argv[1:])}")
        sys.exit(1) # Exit with error
