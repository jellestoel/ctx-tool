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
from . import raw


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
    manifest_subparsers = parser_manifest.add_subparsers(dest="manifest_command", title="Manifest Commands", metavar="<subcommand>")
    # manifest add
    parser_manifest_add = manifest_subparsers.add_parser("add", help="Add file(s) by specific path(s) OR by glob pattern (--pattern). Skips gitignored files by default.")
    parser_manifest_add.add_argument("--tags", "-t", nargs="+", metavar="'T1 T2...'", help="Space-separated tags to apply (use quotes if needed).")
    parser_manifest_add.add_argument("--no-ignore", action="store_true", help="Add files even if they are ignored by git.")
    group_add = parser_manifest_add.add_mutually_exclusive_group(required=True)
    group_add.add_argument("files", nargs='*', default=None, help="Path(s) to specific file(s) to add (relative or absolute).")
    group_add.add_argument("--pattern", "-p", metavar="'GLOB_PATTERN'", default=None, help="Glob pattern to find files to add (e.g., 'src/**/*.py'). Quote if needed.")
    parser_manifest.set_defaults(func=lambda args, config: parser_manifest.print_help(sys.stderr))
    parser_manifest_add.set_defaults(func=manifest.cmd_manifest_add)
    # manifest remove
    parser_manifest_remove = manifest_subparsers.add_parser("remove", aliases=["rm"], help="Remove file(s) or pattern matches from the manifest.")
    parser_manifest_remove.add_argument("files_or_patterns", nargs='+', help="Path(s) or glob pattern(s) of items to remove from manifest.")
    parser_manifest_remove.set_defaults(func=manifest.cmd_manifest_remove)
    # manifest tag
    parser_manifest_tag = manifest_subparsers.add_parser("tag", help="Add tag(s) to file(s) already in the manifest, found by path or pattern.")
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
    parser_set_define.add_argument("--include", "--inc", dest="include_specs", metavar="SPEC", help="Include rules: Tags ('+t1 t2', default), all ('+*'), untagged ('+').")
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
    list_subparsers = parser_list.add_subparsers(dest="list_command", title="List Commands", metavar="<subcommand>")

    parser_list_files = list_subparsers.add_parser(
        "files",
        help="List files matching a scope query expression." # Updated help
    )
    parser_list_files.add_argument(
        "scope",
        metavar='"QUERY"',
        help="Query expression to select files (e.g., 'tag:backend AND NOT path:tests/**'). See docs for syntax."
    )
    parser_list_files.set_defaults(func=context.cmd_list_files) 

    # list tags
    parser_list_tags = list_subparsers.add_parser("tags", help="List all unique tags used across all files in the manifest.")
    parser_list_tags.set_defaults(func=manifest.cmd_list_tags) # Link to manifest.cmd_list_tags
    parser_list.set_defaults(func=lambda args, config: parser_list.print_help(sys.stderr))



    # --- Show Command ---
    parser_show = subparsers.add_parser("show", aliases=["view", "cat"], help="Concatenate and display content for files matching a scope query.") # Updated help
    parser_show.add_argument(
        "scope", # Name of the positional argument (will map to args.scope)
        metavar='QUERY', # Display name in help message
        help="Query expression to select files (e.g., 'tag:backend AND NOT path:tests/**'). See docs for syntax."
    )
    parser_show.set_defaults(func=buffer.cmd_show)

    # --- Copy Command ---
    parser_copy = subparsers.add_parser("copy", aliases=["pbcopy", "clip"], help="Copy content for files matching a set or filters to clipboard.")
    parser_copy.add_argument(
        "scope", # Name of the positional argument (will map to args.scope)
        metavar='QUERY', # Display name in help message
        help="Query expression to select files (e.g., 'tag:backend AND NOT path:tests/**'). See docs for syntax."
    )
    parser_copy.set_defaults(func=buffer.cmd_copy) 

    # --- Clear Command ---
    parser_clear = subparsers.add_parser("clear", aliases=["clean", "reset"], help="Wipes manifest & sets config (prompts for confirmation).")
    parser_clear.set_defaults(func=sets.cmd_clear) # Link to sets.cmd_clear

    # --- Raw Command Group ---
    parser_raw = subparsers.add_parser("raw", help="Operate directly on files and patterns, ignoring the manifest.")
    raw_subparsers = parser_raw.add_subparsers(dest="raw_command", title="Raw Commands", metavar="<subcommand>")
    
    # raw show
    parser_raw_show = raw_subparsers.add_parser(
        "show",
        aliases=["view", "cat"],
        help="Show content of files specified by paths or glob patterns."
    )
    parser_raw_show.add_argument(
        "files_or_patterns",
        nargs='*',  # Changed from '+' to '*' to make arguments optional
        default=['**/*'],  # Default to all files recursively
        help="File path(s) or glob pattern(s) to show (e.g., 'README.md', 'src/**/*.py'). Defaults to '**/*' if not specified."
    )
    parser_raw_show.add_argument(
        "--exclude", "-x",
        dest="exclude_patterns",
        metavar="PATTERN",
        action="append",
        default=None,
        help="Glob pattern to exclude from raw output (can be passed multiple times, e.g., '--exclude \"**/node_modules/**\"')."
    )
    parser_raw_show.add_argument(
        "--prompt", "-p",
        dest="prefix_prompt",
        default=None,
        help="Prompt text to prefix at the top of the output."
    )
    parser_raw_show.set_defaults(func=raw.cmd_raw_show)
    
    # raw copy
    parser_raw_copy = raw_subparsers.add_parser(
        "copy",
        aliases=["pbcopy", "clip"],
        help="Copy content of files specified by paths or glob patterns to clipboard."
    )
    parser_raw_copy.add_argument(
        "files_or_patterns",
        nargs='*',  # Changed from '+' to '*' to make arguments optional
        default=['**/*'],  # Default to all files recursively
        help="File path(s) or glob pattern(s) to copy (e.g., 'README.md', 'src/**/*.py'). Defaults to '**/*' if not specified."
    )
    parser_raw_copy.add_argument(
        "--exclude", "-x",
        dest="exclude_patterns",
        metavar="PATTERN",
        action="append",
        default=None,
        help="Glob pattern to exclude from raw output (can be passed multiple times, e.g., '--exclude \"**/node_modules/**\"')."
    )
    parser_raw_copy.add_argument(
        "--prompt", "-p",
        dest="prefix_prompt",
        default=None,
        help="Prompt text to prefix at the top of the copied content."
    )
    parser_raw_copy.set_defaults(func=raw.cmd_raw_copy)

    # raw prompt
    parser_raw_prompt = raw_subparsers.add_parser(
        "prompt",
        help="(Alias) Like 'raw show -p', but will interactively ask or read the prompt."
    )
    parser_raw_prompt.add_argument(
        "files_or_patterns",
        nargs='*',  # Optional: default to all files
        default=['**/*'],
        help="File path(s) or glob pattern(s) to show (e.g., 'README.md', 'src/**/*.py'). Defaults to '**/*' if not specified."
    )
    parser_raw_prompt.add_argument(
        "--exclude", "-x",
        dest="exclude_patterns",
        metavar="PATTERN",
        action="append",
        default=None,
        help="Glob pattern to exclude from raw output (can be passed multiple times, e.g., '--exclude \"**/node_modules/**\"')."
    )
    parser_raw_prompt.add_argument(
        "--prompt", "-p",
        dest="prefix_prompt",
        default=None,
        help="Prompt text to prefix. If omitted, will read from stdin if piped, otherwise prompt interactively."
    )
    parser_raw_prompt.add_argument(
        "--multiline",
        action="store_true",
        help="When prompting interactively, accept multiple lines until EOF (Ctrl-D/Ctrl-Z)."
    )
    parser_raw_prompt.set_defaults(func=raw.cmd_raw_prompt)

    # raw expand
    parser_raw_expand = raw_subparsers.add_parser(
        "expand",
        help="Expand @-includes (and optional 'git diff' lines) inside a template file and print to stdout."
    )
    parser_raw_expand.add_argument(
        "template_file",
        nargs='?',
        default=None,
        help="Optional path to the template/markdown file to expand (UTF-8). If omitted, reads from stdin or prompts interactively."
    )
    parser_raw_expand.add_argument(
        "--copy", "-c",
        dest="copy_to_clipboard",
        action="store_true",
        help="Copy expanded output to the system clipboard."
    )
    parser_raw_expand.add_argument(
        "--output", "-o",
        dest="output_file",
        default=None,
        help="Write expanded output to a file."
    )
    parser_raw_expand.add_argument(
        "--allow-outside-root",
        action="store_true",
        help="Allow '@' includes to reference files outside the project root."
    )
    parser_raw_expand.add_argument(
        "--no-include-markers",
        action="store_true",
        help="Do not wrap inlined file content with START/END markers."
    )
    parser_raw_expand.add_argument(
        "--run-git-diff",
        dest="run_git_diff",
        action="store_true",
        help="Execute lines that begin with 'git diff' and inline their output (disabled by default for safety)."
    )
    parser_raw_expand.add_argument(
        "--no-command-markers",
        dest="no_command_markers",
        action="store_true",
        help="Do not wrap command output (e.g., git diff) with START/END markers."
    )
    parser_raw_expand.set_defaults(func=raw.cmd_raw_expand)

    # Set default handler for raw command without subcommand
    parser_raw.set_defaults(func=lambda args, config: parser_raw.print_help(sys.stderr))

    return parser

# --- Main Execution Logic ---
def parse_and_run(app_config): # Accept app_config
    """Parses arguments and eventually dispatches to command functions."""
    parser = setup_parser(app_config) # Pass app_config if needed for epilog

    if len(sys.argv) == 1:
        parser.print_help(sys.stderr)
        sys.exit(1)

    args = parser.parse_args()

    # --- Command Dispatch ---
    if hasattr(args, 'func'):
        # Call the function associated with the command
        # The `args.scope` attribute will be populated correctly by argparse
        # from the positional argument, so no changes needed in the command functions.
        args.func(args, app_config)
    else:
        # This should not happen if all commands link a function
        parser.print_error(f"Command implementation missing for: {' '.join(sys.argv[1:])}")
        sys.exit(1) # Exit with error
