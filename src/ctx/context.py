# src/ctx/context.py
import sys

from pathlib import Path
from typing import List, Set, Optional, Dict, Tuple
from typing import List, Set, Optional, Dict, Tuple
import fnmatch
import glob
import re

# Relative imports
from . import utils
from . import config
from .config import AppConfig
from . import manifest
from . import sets 
from . import query_parser

# --- AST Evaluation Function ---

def evaluate_query_ast(
    ast_node: query_parser.AstNode,
    file_abs_path: Path,
    file_tags: Set[str],
    precalculated_set_memberships: Dict[str, Set[Path]],
    app_config: AppConfig # Needed for relative path matching
) -> bool:
    """
    Recursively evaluates the query AST for a given file.

    Args:
        ast_node: The current node in the AST to evaluate.
        file_abs_path: The absolute path of the file being checked.
        file_tags: The set of tags associated with the file.
        precalculated_set_memberships: Dict mapping set_name -> {abs_path,...}
                                         for sets referenced in the query.
        app_config: Application config containing project root for relative path matching.

    Returns:
        True if the file matches the criteria defined by the AST node, False otherwise.
    """
    display_path = utils.get_relative_path_for_display(file_abs_path, app_config.project_root)
    utils.debug_print(f"  Eval Start: Node={ast_node} for File='{display_path}' (Tags={file_tags})", app_config)
    node_type = type(ast_node)
    result = False # Default to False

    # --- Operator Nodes ---
    if node_type is query_parser.And:
        evaluated_ops = [evaluate_query_ast(op, file_abs_path, file_tags, precalculated_set_memberships, app_config)
                         for op in ast_node.operands]
        result = all(evaluated_ops)
        utils.debug_print(f"    Eval And: Operands evaluated to {evaluated_ops} -> {result}")
    elif node_type is query_parser.Or:
        evaluated_ops = [evaluate_query_ast(op, file_abs_path, file_tags, precalculated_set_memberships, app_config)
                         for op in ast_node.operands]
        result = any(evaluated_ops)
        utils.debug_print(f"    Eval Or: Operands evaluated to {evaluated_ops} -> {result}")
    elif node_type is query_parser.Not:
        operand_result = evaluate_query_ast(ast_node.operand, file_abs_path, file_tags, precalculated_set_memberships, app_config)
        result = not operand_result
        utils.debug_print(f"    Eval Not: Operand evaluated to {operand_result} -> {result}")

    # --- Terminal Nodes ---
    elif node_type is query_parser.Tag:
        result = ast_node.tag_name in file_tags
    elif node_type is query_parser.PathTerm:
        # Match the pattern against the path *relative to project root* if possible
        # This matches the behavior of manifest storage/display
        relative_path_for_match = utils.get_relative_path_for_storage(file_abs_path, app_config.project_root)
        try:
            # Use regex for robust glob matching, especially for **
            # fnmatch.translate converts glob to regex, but we might need to tweak it for ** behavior if needed.
            # The default fnmatch.translate usually handles ** as recursive in recent Python versions?
            # Actually, fnmatch.translate produces a regex. Let's try using it directly.
            # However, standard fnmatch.translate might produce atomic groups (?>...) which re module doesn't support?
            # Wait, re module DOES NOT support atomic groups (?>...). fnmatch.translate output depends on python version?
            # In Python 3.13 it might.
            # Let's use a safer approach: use fnmatch.translate but replace atomic group if present, 
            # OR just rely on the fact that we are in a controlled env.
            # My debug script showed: (?s:tests/(?>.*?/).*\.py)\Z
            # The (?>...) is atomic grouping, not supported by 're'.
            # We need to replace it with non-capturing group (?:...)
            
            pattern_regex = fnmatch.translate(ast_node.pattern)
            # Fix atomic groups for re module AND make it optional for ** behavior (zero or more dirs)
            # fnmatch.translate('dir/**/*.py') -> '(?s:dir/(?>.*?/).*\\.py)\\Z'
            # We want: '(?s:dir/(?:.*?/)?.*\\.py)\\Z'
            pattern_regex = pattern_regex.replace(r'(?>.*?/)', r'(?:.*?/)?')
            # Fallback: if (?> is still present (e.g. different pattern), just replace it with (?:
            pattern_regex = pattern_regex.replace(r'(?>', r'(?:')
            
            # DEBUG PRINTS
            # print(f"DEBUG: Pattern: {ast_node.pattern}")
            # print(f"DEBUG: Regex: {pattern_regex}")
            # print(f"DEBUG: Path: {str(relative_path_for_match)}")
            
            result = bool(re.match(pattern_regex, str(relative_path_for_match)))
            # print(f"DEBUG: Result: {result}")

            # ---------------------------------------------------------
            utils.debug_print(f"    Eval PathTerm Result: {result}", app_config)
        except Exception as e:
             # Pathlib match might raise different errors, keep generic catch for now
             utils.debug_print(f"Error during pathlib match for pattern '{ast_node.pattern}' on path '{relative_path_for_match}': {e}", app_config)
             result = False # Default to False on error
    elif node_type is query_parser.Set:
        # Check if the file is in the precalculated set for this name
        target_set_name = ast_node.set_name
        if target_set_name in precalculated_set_memberships:
            result = file_abs_path in precalculated_set_memberships[target_set_name]
        else:
            # This shouldn't happen if precalculation worked correctly
            utils.debug_print(f"Warning: Set '{target_set_name}' requested in query but not found in precalculated memberships.", app_config)
            result = False
    elif node_type is query_parser.Untagged:
        result = not file_tags # True if the tag set is empty
    elif node_type is query_parser.All:
        result = True # Matches every file

    # --- Unknown Node Type ---
    else:
        # This should ideally not be reached if the parser and this function cover all AST nodes
        utils.debug_print(f"  Eval Error: Unknown AST node type encountered: {node_type} for Node={ast_node!r}", app_config)
        raise TypeError(f"Unknown AST node type encountered: {node_type}")
    utils.debug_print(f"  Eval End: Node={ast_node!r} for File='{display_path}' -> {result}", app_config)
    return result

# --- Helper to extract set names from AST ---
def extract_set_names(ast_node: query_parser.AstNode) -> Set[str]:
    """Recursively find all set names referenced in a query AST."""
    names = set()
    node_type = type(ast_node)

    if node_type is query_parser.Set:
        names.add(ast_node.set_name)
    elif node_type in (query_parser.And, query_parser.Or):
        for operand in ast_node.operands:
            names.update(extract_set_names(operand))
    elif node_type is query_parser.Not:
        names.update(extract_set_names(ast_node.operand))
    # Other node types (Tag, PathTerm, Untagged, All) don't contain set names

    return names


def resolve_hybrid_inputs(
    app_config: AppConfig,
    inputs: List[str],
    exclude_patterns: List[str] = None
) -> List[Path]:
    """
    The Magic Function: Resolves a mix of file paths, glob patterns, 
    and Scope Query Language strings into a final unique list of files.
    """
    final_files: Set[Path] = set()
    
    # If no inputs provided, default to all files (or handle as error depending on preference)
    if not inputs:
        return []

    # 1. Load manifest data lazily (only if we detect query logic)
    manifest_loaded = False
    manifest_entries = {}
    precalculated_sets = {}

    def ensure_manifest():
        nonlocal manifest_loaded, manifest_entries, precalculated_sets
        if not manifest_loaded:
            manifest_entries.update(manifest._read_manifest(app_config.manifest_path, app_config.project_root))
            manifest_loaded = True

    # 2. Iterate over inputs
    for item in inputs:
        # A. Is it an existing file or directory?
        # Resolve relative to project root if possible
        if app_config.project_root:
             path_obj = (app_config.project_root / item).resolve(strict=False)
        else:
             path_obj = Path(item).resolve(strict=False)

        if path_obj.is_file():
            final_files.add(path_obj)
            continue
        elif path_obj.is_dir():
            # Recursively add all files in the directory
            # Use rglob('*') to get all files recursively
            # Filter out default ignored directories (e.g. .git, .ctx)
            DEFAULT_IGNORE_DIRS = {'.git', '.ctx', '__pycache__', 'node_modules', '.DS_Store'}
            
            for p in path_obj.rglob('*'):
                if p.is_file():
                    # Check if any part of the relative path matches an ignored directory
                    try:
                        rel_p = p.relative_to(path_obj)
                        if any(part in DEFAULT_IGNORE_DIRS for part in rel_p.parts):
                            continue
                    except ValueError:
                        pass # Should not happen given p comes from rglob(path_obj)
                        
                    final_files.add(p)
            continue

        # B. Is it a Glob pattern?
        # We assume if it contains *, ?, or [] it's a glob, OR if it matches files on disk
        # Use root_dir to glob relative to project root
        root_dir_arg = app_config.project_root if app_config.project_root else None
        glob_results = glob.glob(item, recursive=True, root_dir=root_dir_arg)
        
        if glob_results:
            for gp in glob_results:
                if app_config.project_root:
                    p = (app_config.project_root / gp).resolve()
                else:
                    p = Path(gp).resolve()
                
                if p.is_file():
                    final_files.add(p)
            continue
        
        # C. It's not a file on disk. Treat as a Query/Tag.
        ensure_manifest()
        
        try:
            # Re-using existing AST logic:
            ast_root = query_parser.parse_query(item)
            
            # We need to resolve sets if the AST references them
            referenced_sets = extract_set_names(ast_root)
            if referenced_sets and not precalculated_sets:
                all_defs = sets._read_sets_config(app_config.sets_config_path)
                for sname in referenced_sets:
                    if sname in all_defs:
                        inc, exc = all_defs[sname]
                        # Calculate members using existing _apply_filter_logic
                        parsed_inc = sets._parse_set_spec(inc)
                        parsed_exc = sets._parse_set_spec(exc)
                        precalculated_sets[sname] = _apply_filter_logic(manifest_entries, parsed_inc, parsed_exc)

            # Evaluate against manifest
            for abs_path, tags in manifest_entries.items():
                if evaluate_query_ast(ast_root, abs_path, tags, precalculated_sets, app_config):
                    final_files.add(abs_path)

        except Exception as e:
            # If it wasn't a file, and failed parsing as a query, warn the user
            print(f"Warning: Input '{item}' did not match any files and failed as a query: {e}", file=sys.stderr)

    # 3. Apply Excludes (Global exclude flag logic)
    if exclude_patterns:
        filtered = set()
        for f in final_files:
            rel_p = utils.get_relative_path_for_display(f, app_config.project_root)
            if not any(fnmatch.fnmatch(str(rel_p), pat) for pat in exclude_patterns):
                filtered.add(f)
        final_files = filtered

    return sorted(list(final_files))

def resolve_files_by_query(
    app_config: AppConfig,
    query_string: str
) -> List[Path]:
    """
    Resolves a list of absolute file paths based on a scope query expression.

    Args:
        app_config: The application configuration containing paths.
        query_string: The query expression string (from --scope).

    Returns:
        A sorted list of absolute Path objects matching the query.
        Returns an empty list if query matches nothing or on error during setup.
    """
    utils.debug_print(f"Resolving files for query: '{query_string}'", app_config)
    # 1. Parse the query string into an AST
    try:
        ast_root = query_parser.parse_query(query_string)
        utils.debug_print(f"Query parsed to AST: {ast_root!r}", app_config)
    except ValueError as e:
        print(f"Error parsing query: {e}", file=sys.stderr)
        return [] # Return empty list on parse error

    # 2. Read the manifest
    manifest_entries = manifest._read_manifest(app_config.manifest_path, app_config.project_root)
    if not manifest_entries:
        utils.debug_print("Manifest is empty, cannot resolve any files.", app_config)
        return []

    # 3. Identify referenced sets and pre-calculate their members
    referenced_set_names = extract_set_names(ast_root)
    utils.debug_print(f"Query references sets: {referenced_set_names}", app_config)
    precalculated_set_memberships: Dict[str, Set[Path]] = {}

    if referenced_set_names:
        all_set_definitions = sets._read_sets_config(app_config.sets_config_path)
        utils.debug_print(f"Loaded {len(all_set_definitions)} set definitions.", app_config)

        for set_name in referenced_set_names:
            definition = all_set_definitions.get(set_name)
            if definition is None:
                # Handle error: Set referenced in query but not defined
                print(f"Error: Set '{set_name}' used in query scope is not defined.", file=sys.stderr)
                return []
            else:
                inc_spec, exc_spec = definition
                utils.debug_print(f"  Pre-calculating members for set '{set_name}' (Inc='{inc_spec}', Exc='{exc_spec}')", app_config)
                try:
                    # Parse the canonical spec strings (already done by _read_sets_config, but safe to re-parse)
                    parsed_inc = sets._parse_set_spec(inc_spec)
                    parsed_exc = sets._parse_set_spec(exc_spec)
                    set_members = _apply_filter_logic(manifest_entries, parsed_inc, parsed_exc)

                    precalculated_set_memberships[set_name] = set_members
                    utils.debug_print(f"  -> Found {len(set_members)} members for set '{set_name}'", app_config)

                except Exception as e:
                     # Catch potential errors during filter logic itself
                     print(f"INTERNAL ERROR: Failed to pre-calculate set '{set_name}' using filter logic: {e}", file=sys.stderr)
                     if config.DEBUG_ENABLED:
                        import traceback
                        traceback.print_exc(file=sys.stderr)
                     return [] # Fail query if set calculation fails


    # 4. Iterate through manifest files and evaluate the AST
    matching_files: Set[Path] = set()
    utils.debug_print(f"Evaluating query AST against {len(manifest_entries)} manifest files...")
    for abs_path, tags in manifest_entries.items():
        try:
             # Evaluate the full AST for this file
            if evaluate_query_ast(ast_root, abs_path, tags, precalculated_set_memberships, app_config):
                matching_files.add(abs_path)
                # utils.debug_print(f"  Match: {utils.get_relative_path_for_display(abs_path, app_config.project_root)}")
        except Exception as e:
            # Catch potential errors during evaluation for a specific file
            display_path = utils.get_relative_path_for_display(abs_path, app_config.project_root)
            print(f"Warning: Error evaluating query for file '{display_path}': {e}. Skipping file.", file=sys.stderr)
            # Optionally add traceback here in debug mode
            if config.DEBUG_ENABLED:
                import traceback
                traceback.print_exc(file=sys.stderr)


    # 5. Sort and return results
    final_list = sorted(list(matching_files))
    utils.debug_print(f"Query resolved to {len(final_list)} unique files.")
    return final_list




#def get_set_definition(set_name: str, sets_config_path: Path) -> Optional[Tuple[str, str]]:
#    """
#    Retrieves the include and exclude specs for a given set name.
#    Returns (inc_spec, exc_spec) tuple or None if set not found.
#    """
#    utils.debug_print(f"Getting definition for set '{set_name}' from {sets_config_path}")
#    all_definitions = sets._read_sets_config(sets_config_path) # Use helper from sets module
#    definition = all_definitions.get(set_name)
#    if definition is None:
#        utils.debug_print(f"Set '{set_name}' not found in definitions.")
#    else:
def _apply_filter_logic(
    manifest_entries: Dict[Path, Set[str]],
    parsed_include_spec: str, 
    parsed_exclude_spec: str 
) -> Set[Path]:
    """
    Applies a single pair of *parsed* include/exclude specifications to manifest entries.

    Args:
        manifest_entries: Dict of absolute path -> tags.
        parsed_include_spec: Canonical include specification string (e.g., '+ foo bar', '+*', '+').
        parsed_exclude_spec: Canonical exclude specification string (e.g., '- test', '-*', '-').

    Returns:
        A set of absolute Path objects matching the criteria for this pair.
    """
    utils.debug_print(f"    Applying filter pair (Old Logic): Inc='{parsed_include_spec}', Exc='{parsed_exclude_spec}'")
    filtered_files: Set[Path] = set()

    # 1. Deconstruct include spec (already parsed)
    include_all = (parsed_include_spec == '+*')
    include_untagged_only = (parsed_include_spec == '+')
    include_tags = set()
    # Check if spec starts with '+' and has content after it
    if parsed_include_spec.startswith('+') and len(parsed_include_spec) > 1 and not include_all and not include_untagged_only:
        tag_part = parsed_include_spec[1:].strip()
        if tag_part:
            include_tags = utils.parse_tags(tag_part) # Re-parse tags from canonical string

    # 2. Deconstruct exclude spec (already parsed)
    exclude_all = (parsed_exclude_spec == '-*')
    exclude_untagged_only = (parsed_exclude_spec == '-')
    exclude_tags = set()
    # Check if spec starts with '-' and has content after it
    if parsed_exclude_spec.startswith('-') and len(parsed_exclude_spec) > 1 and not exclude_all and not exclude_untagged_only:
        tag_part = parsed_exclude_spec[1:].strip()
        if tag_part:
             exclude_tags = utils.parse_tags(tag_part)

    utils.debug_print(f"    Include Logic: all={include_all}, untagged_only={include_untagged_only}, tags={include_tags}")
    utils.debug_print(f"    Exclude Logic: all={exclude_all}, untagged_only={exclude_untagged_only}, tags={exclude_tags}")

    # Shortcut: If excluding all, return empty immediately
    if exclude_all:
        utils.debug_print("    Exclude all enabled, returning empty set for this filter pair.")
        return set()

    # 3. Iterate through manifest entries
    for abs_path, current_tags in manifest_entries.items():
        # Determine if included by the *current* include spec
        include_this = False
        if include_all:
            include_this = True
        elif include_untagged_only:
            include_this = not current_tags
        elif include_tags:
            # Check if ANY of the include tags match the file's tags (OR logic for tags in spec)
            if include_tags.intersection(current_tags):
                include_this = True
        # Handle case where include_spec is empty string "" -> nothing matches by default
        # This check might need refinement based on how "" is handled overall.
        elif not parsed_include_spec:
             include_this = False

        if not include_this:
            continue # Skip if not included by the current include spec

        # Determine if excluded by the *shared* exclude spec
        exclude_this = False
        if exclude_untagged_only:
            exclude_this = not current_tags
        elif exclude_tags:
            # Exclude if ANY of the exclude tags match the file's tags
            if exclude_tags.intersection(current_tags):
                exclude_this = True

        # Add to results if included and NOT excluded
        if not exclude_this:
            filtered_files.add(abs_path)

    utils.debug_print(f"    Filter pair resulted in {len(filtered_files)} files.")
    return filtered_files

# --- CLI Command Implementations using New Query Logic ---




# --- Remove old resolve_context_files ---
# def resolve_context_files(...): ... # DELETE THIS FUNCTION

# --- Remove old get_set_definition ---
# def get_set_definition(...): ... # DELETE THIS FUNCTION (logic moved into resolve_files_by_query)
