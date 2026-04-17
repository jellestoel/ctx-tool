"""Command-line interface for ctx."""
from __future__ import annotations

import argparse
import sys
from typing import List

from . import buffer, context, manifest, raw, sets, utils


def setup_parser() -> argparse.ArgumentParser:
    epilog = (
        "Examples:\n"
        "  ctx copy src/*.py          # by glob\n"
        "  ctx copy tag:backend       # by tag\n"
        "  ctx copy src/ README.md    # specific paths\n"
        "  ctx copy set:backend       # by named set\n"
    )

    parser = argparse.ArgumentParser(
        description="ctx: the developer's context tool.",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    # --exclude is defined only on the subcommands that use it (show/copy/
    # prompt). Defining it on both the parent and the subparser silently
    # clobbers: argparse resets the dest to the subparser's default when it
    # dispatches, so `ctx -x foo show src` would drop the exclude.

    subparsers = parser.add_subparsers(dest="command", metavar="<command>", required=True)

    # ---- show / copy / prompt ----------------------------------------------
    p_show = subparsers.add_parser("show", aliases=["cat", "view"],
                                    help="Print context for files, globs, or queries.")
    p_show.add_argument("inputs", nargs="+")
    p_show.add_argument("--exclude", "-x", dest="global_excludes", action="append")
    p_show.set_defaults(func=run_show)

    p_copy = subparsers.add_parser("copy", aliases=["cp", "clip"],
                                    help="Copy context for files, globs, or queries.")
    p_copy.add_argument("inputs", nargs="+")
    p_copy.add_argument("--exclude", "-x", dest="global_excludes", action="append")
    p_copy.set_defaults(func=run_copy)

    p_prompt = subparsers.add_parser("prompt", aliases=["p"],
                                      help="Wrap context with a prompt message.")
    p_prompt.add_argument("inputs", nargs="*")
    p_prompt.add_argument("-m", "--message", dest="prompt_message",
                          help="Inline prompt message; stdin used if omitted.")
    p_prompt.add_argument("--exclude", "-x", dest="global_excludes", action="append")
    p_prompt.add_argument("--run-diff", dest="run_git_diff", action="store_true")
    p_prompt.add_argument("--no-markers", dest="no_include_markers", action="store_true")
    p_prompt.add_argument("--allow-outside", dest="allow_outside_root", action="store_true")
    p_prompt.set_defaults(func=run_prompt)

    # ---- manifest ----------------------------------------------------------
    p_man = subparsers.add_parser("manifest", aliases=["m"], help="Manage tracked files.")
    man_subs = p_man.add_subparsers(dest="subcommand", required=True)

    p_add = man_subs.add_parser("add", help="Track files.")
    p_add.add_argument("files", nargs="+")
    p_add.add_argument("-t", "--tags", nargs="+")
    p_add.add_argument("--no-ignore", action="store_true")
    p_add.set_defaults(func=manifest.cmd_manifest_add)

    p_tag = man_subs.add_parser("tag", help="Add tags to tracked files.")
    p_tag.add_argument("files", nargs="+")
    p_tag.add_argument("-t", "--tags", nargs="+", required=True)
    p_tag.add_argument("--no-ignore", action="store_true")
    p_tag.set_defaults(func=manifest.cmd_manifest_tag)

    p_untag = man_subs.add_parser("untag", help="Remove tags from tracked files.")
    p_untag.add_argument("files", nargs="+")
    p_untag.add_argument("-t", "--tags", nargs="+", required=True)
    p_untag.set_defaults(func=manifest.cmd_manifest_untag)

    p_ls = man_subs.add_parser("list", aliases=["ls"], help="List tracked files.")
    p_ls.add_argument("-t", "--tags", nargs="+",
                      help="Only show entries matching ALL of these tags.")
    p_ls.add_argument("--untagged", action="store_true",
                      help="Only show entries with no tags.")
    p_ls.set_defaults(func=manifest.cmd_manifest_list)

    p_rm = man_subs.add_parser("remove", aliases=["rm"],
                                help="Remove files from the manifest.")
    p_rm.add_argument("files", nargs="+")
    p_rm.set_defaults(func=manifest.cmd_manifest_remove)

    # ---- sets --------------------------------------------------------------
    p_set = subparsers.add_parser("set", aliases=["s"], help="Manage named sets.")
    set_subs = p_set.add_subparsers(dest="subcommand", required=True)

    p_set_def = set_subs.add_parser(
        "define",
        help="Define a set as a query, e.g. 'tag:python AND NOT tag:tests'.",
    )
    p_set_def.add_argument("name")
    p_set_def.add_argument("query",
                           help="Query string in the unified query language.")
    p_set_def.set_defaults(func=sets.cmd_set_define)

    p_set_ls = set_subs.add_parser("list", aliases=["ls"], help="List defined sets.")
    p_set_ls.set_defaults(func=sets.cmd_set_list)

    p_set_rm = set_subs.add_parser("remove", aliases=["rm"], help="Remove a set.")
    p_set_rm.add_argument("name")
    p_set_rm.set_defaults(func=sets.cmd_set_remove)

    # ---- expand ------------------------------------------------------------
    p_expand = subparsers.add_parser("expand", help="Expand @includes in a template.")
    p_expand.add_argument("template_file", nargs="?",
                          help="Template file; stdin if omitted.")
    p_expand.add_argument("-o", "--output", dest="output_file")
    p_expand.add_argument("-c", "--copy", dest="copy_to_clipboard", action="store_true")
    p_expand.add_argument("--run-diff", dest="run_git_diff", action="store_true")
    p_expand.add_argument("--no-markers", dest="no_include_markers", action="store_true")
    p_expand.add_argument("--allow-outside", dest="allow_outside_root", action="store_true")
    p_expand.set_defaults(func=raw.cmd_raw_expand)

    return parser


# ---------------------------------------------------------------------------
# show / copy / prompt handlers
# ---------------------------------------------------------------------------

def _resolve_inputs(args, app_config):
    return context.resolve_hybrid_inputs(
        app_config,
        args.inputs,
        getattr(args, "global_excludes", None),
    )


def run_show(args, app_config):
    files = _resolve_inputs(args, app_config)
    content, _included, _skipped = buffer.build_buffer_content(files, app_config)
    print(content, end="" if content.endswith("\n") else "\n")


def run_copy(args, app_config):
    files = _resolve_inputs(args, app_config)
    content, _included, _skipped = buffer.build_buffer_content(files, app_config)

    if not content.strip():
        print("No content found.", file=sys.stderr)
        return

    _ok, msg = utils.copy_to_clipboard(content)
    print(msg, file=sys.stderr)


def run_prompt(args, app_config):
    inputs: List[str] = args.inputs or []
    if inputs:
        files = context.resolve_hybrid_inputs(
            app_config, inputs, getattr(args, "global_excludes", None)
        )
        context_str, _inc, _skp = buffer.build_buffer_content(files, app_config)
    else:
        context_str = ""

    prompt_text = args.prompt_message
    if not prompt_text:
        if not sys.stdin.isatty():
            prompt_text = sys.stdin.read()
        else:
            try:
                prompt_text = input("Prompt: ")
            except (EOFError, KeyboardInterrupt):
                prompt_text = ""

    if prompt_text:
        # Expansion is explicit in prompt/expand mode only.
        for flag in ("allow_outside_root", "no_include_markers",
                     "run_git_diff", "no_command_markers"):
            if not hasattr(args, flag):
                setattr(args, flag, False)
        prompt_text = raw.process_full_expansion(prompt_text, args, app_config)

    print("--- PROMPT ---")
    print(prompt_text)
    if context_str:
        print("\n--- CONTEXT ---")
        print(context_str)


# ---------------------------------------------------------------------------
# Entry
# ---------------------------------------------------------------------------

def parse_and_run(app_config):
    parser = setup_parser()
    if len(sys.argv) == 1:
        parser.print_help()
        sys.exit(1)
    args = parser.parse_args()
    if hasattr(args, "func"):
        args.func(args, app_config)
