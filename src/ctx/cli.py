# src/ctx/cli.py
import argparse
import sys
from . import config, manifest, sets, context, buffer, raw

def setup_parser(app_config=None) -> argparse.ArgumentParser:
    epilog = "Tips:\n  ctx copy src/*.py        -> Copy by glob\n  ctx copy tag:backend     -> Copy by tag\n  ctx copy src/ main.py    -> Copy specific files\n  ctx copy src/ tag:docs   -> Mix files and tags"
    
    parser = argparse.ArgumentParser(
        description="ctx: The Developer's Context Tool.",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    # Global flags
    parser.add_argument("--exclude", "-x", dest="global_excludes", action="append", help="Glob patterns to exclude (e.g. '*.lock')")

    subparsers = parser.add_subparsers(dest="command", metavar="<command>", required=True)

    # --- 1. MAIN COMMANDS (Merged Raw + Query) ---

    # SHOW
    p_show = subparsers.add_parser("show", aliases=["cat", "view"], help="Print context for files, globs, or queries.")
    p_show.add_argument("inputs", nargs='+', help="Files, globs, or tags (e.g. 'src/*.py', 'backend', 'tag:api')")
    p_show.add_argument("--exclude", "-x", dest="global_excludes", action="append", help="Glob patterns to exclude")
    p_show.set_defaults(func=run_unified_show)

    # COPY
    p_copy = subparsers.add_parser("copy", aliases=["cp", "clip"], help="Copy context for files, globs, or queries.")
    p_copy.add_argument("inputs", nargs='+', help="Files, globs, or tags.")
    p_copy.add_argument("--exclude", "-x", dest="global_excludes", action="append", help="Glob patterns to exclude")
    p_copy.set_defaults(func=run_unified_copy)

    # PROMPT (Interactive / Ad-hoc)
    p_prompt = subparsers.add_parser("prompt", aliases=["p"], help="Wrap context for files/globs/queries with a prompt.")
    p_prompt.add_argument("inputs", nargs='*', default=['**/*'], help="Files to include context for.")
    p_prompt.add_argument("-m", "--message", dest="prompt_message", help="Inline prompt message.")
    p_prompt.add_argument("--exclude", "-x", dest="global_excludes", action="append", help="Glob patterns to exclude")
    p_prompt.set_defaults(func=run_unified_prompt)

    # --- 2. MANAGEMENT COMMANDS ---

    # MANIFEST
    p_man = subparsers.add_parser("manifest", aliases=["m"], help="Manage tracked files/tags.")
    man_subs = p_man.add_subparsers(dest="subcommand", required=True)
    
    p_add = man_subs.add_parser("add", help="Track files.")
    p_add.add_argument("files", nargs='+', help="Files/Globs to add.")
    p_add.add_argument("-t", "--tags", nargs="+", help="Tags to apply.")
    p_add.add_argument("--no-ignore", action="store_true", help="Add files even if ignored by git.")
    p_add.set_defaults(func=manifest.cmd_manifest_add)

    p_tag = man_subs.add_parser("tag", help="Add tags to tracked files.")
    p_tag.add_argument("files", nargs='+', help="Files/Globs.")
    p_tag.add_argument("-t", "--tags", nargs="+", required=True)
    p_tag.add_argument("--no-ignore", action="store_true", help="Tag files even if ignored by git.")
    p_tag.set_defaults(func=manifest.cmd_manifest_tag)

    p_untag = man_subs.add_parser("untag", help="Remove tags from tracked files.")
    p_untag.add_argument("files", nargs='+', help="Files/Globs.")
    p_untag.add_argument("-t", "--tags", nargs="+", required=True)
    p_untag.set_defaults(func=manifest.cmd_manifest_untag)

    p_ls = man_subs.add_parser("list", aliases=["ls"], help="List tracked files.")
    p_ls.set_defaults(func=manifest.cmd_manifest_list)
    
    p_rm = man_subs.add_parser("remove", aliases=["rm"], help="Remove files from manifest.")
    p_rm.add_argument("files", nargs='+', help="Files/Globs to remove.")
    p_rm.set_defaults(func=manifest.cmd_manifest_remove)

    # SETS
    p_set = subparsers.add_parser("set", aliases=["s"], help="Define named file groups.")
    set_subs = p_set.add_subparsers(dest="subcommand", required=True)
    
    p_set_def = set_subs.add_parser("define", help="Create a set.")
    p_set_def.add_argument("name")
    p_set_def.add_argument("--include", default="+")
    p_set_def.add_argument("--exclude", default="")
    p_set_def.set_defaults(func=sets.cmd_set_define)
    
    p_set_ls = set_subs.add_parser("list", aliases=["ls"])
    p_set_ls.set_defaults(func=sets.cmd_set_list)

    # UTILS
    p_expand = subparsers.add_parser("expand", help="Expand @includes in a template file.")
    p_expand.add_argument("template_file", nargs="?", help="Template file to expand (reads from stdin if not provided).")
    p_expand.add_argument("-o", "--output", dest="output_file", help="Write output to file.")
    p_expand.add_argument("-c", "--copy", dest="copy_to_clipboard", action="store_true", help="Copy output to clipboard.")
    p_expand.add_argument("--run-diff", dest="run_git_diff", action="store_true", help="Execute 'git diff' commands found in template.")
    p_expand.add_argument("--no-markers", dest="no_include_markers", action="store_true", help="Do not wrap includes in START/END markers.")
    p_expand.add_argument("--allow-outside", dest="allow_outside_root", action="store_true", help="Allow including files outside project root.")
    p_expand.set_defaults(func=raw.cmd_raw_expand)

    return parser

# --- Unified Handlers ---

def run_unified_show(args, config):
    files = context.resolve_hybrid_inputs(config, args.inputs, args.global_excludes)
    content, _, _ = buffer.build_buffer_content(files, config)
    print(content)

def run_unified_copy(args, config):
    files = context.resolve_hybrid_inputs(config, args.inputs, args.global_excludes)
    content, _, _ = buffer.build_buffer_content(files, config)
    
    if not content.strip():
        print("No content found.", file=sys.stderr)
        return

    success, msg = context.utils.copy_to_clipboard(content)
    print(msg, file=sys.stderr)

def run_unified_prompt(args, config):
    # 1. Get context
    files = context.resolve_hybrid_inputs(config, args.inputs, args.global_excludes)
    context_str, _, _ = buffer.build_buffer_content(files, config)

    # 2. Get Prompt text
    prompt = args.prompt_message
    if not prompt:
        # Read from stdin or interactive
        if not sys.stdin.isatty():
             prompt = sys.stdin.read()
        else:
             try:
                prompt = input("Prompt: ")
             except: prompt = ""

    # 3. Expand the prompt text (Handle @file and @@file@@)
    if prompt:
        # Ensure args has the flags required by raw.py logic (defaults for prompt command)
        if not hasattr(args, 'allow_outside_root'): args.allow_outside_root = False
        if not hasattr(args, 'no_include_markers'): args.no_include_markers = False
        if not hasattr(args, 'run_git_diff'): args.run_git_diff = False
        if not hasattr(args, 'no_command_markers'): args.no_command_markers = False

        prompt = raw.process_full_expansion(prompt, args, config)

    # 4. Output
    print("--- PROMPT ---")
    print(prompt)
    print("\n--- CONTEXT ---")
    print(context_str)

def parse_and_run(app_config):
    parser = setup_parser(app_config)
    if len(sys.argv) == 1:
        parser.print_help()
        sys.exit(1)
    args = parser.parse_args()
    if hasattr(args, 'func'):
        args.func(args, app_config)
