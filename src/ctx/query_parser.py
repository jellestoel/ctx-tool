# src/ctx/query_parser.py

from typing import Union, List, Optional, Type
import pyparsing as pp
from pathlib import Path # For PathTerm later

# --- Define AST Node Classes ---

class AstNode:
    """Base class for all AST nodes."""
    pass

class OperatorNode(AstNode):
    """Base for operator nodes (AND, OR, NOT)."""
    pass

class TermNode(AstNode):
    """Base for terminal nodes (tag, path, etc.)."""
    pass

# Operators
class And(OperatorNode):
    def __init__(self, operands: List[AstNode]):
        self.operands = operands
    def __repr__(self):
        return f"And({self.operands})"

class Or(OperatorNode):
    def __init__(self, operands: List[AstNode]):
        self.operands = operands
    def __repr__(self):
        return f"Or({self.operands})"

class Not(OperatorNode):
    def __init__(self, operand: AstNode):
        self.operand = operand
    def __repr__(self):
        return f"Not({self.operand})"

# Terms
class Tag(TermNode):
    def __init__(self, tag_name: str):
        self.tag_name = tag_name
    def __repr__(self):
        return f"Tag('{self.tag_name}')"

class PathTerm(TermNode): # Renamed to avoid conflict with pathlib.Path
    def __init__(self, pattern: str):
        # Store the raw glob pattern string
        self.pattern = pattern
    def __repr__(self):
        return f"PathTerm('{self.pattern}')"

class Set(TermNode):
    def __init__(self, set_name: str):
        self.set_name = set_name
    def __repr__(self):
        return f"Set('{self.set_name}')"

class Untagged(TermNode):
    def __repr__(self):
        return "Untagged()"

class All(TermNode):
    def __repr__(self):
        return "All()"

# --- Pyparsing Grammar Definition ---

def build_parser() -> pp.ParserElement:
    """Builds the pyparsing parser for the scope query language."""
    LPAR, RPAR = map(pp.Suppress, "()")
    AND = pp.CaselessKeyword("AND")
    OR = pp.CaselessKeyword("OR")
    NOT = pp.CaselessKeyword("NOT")

    # --- Define Terminals ---

    # Identifiers (for tags, set names, paths potentially if not quoted)
    # Allow alphanumeric, _, -, :, .
    identifier = pp.Word(pp.alphanums + "_-.:")

    # Definition for allowed characters in unquoted paths/globs
    # Includes identifier chars plus /?*[]
    # Excludes parentheses and whitespace which delimit expressions
    path_chars = pp.alphanums + "_-.:/?*[]"
    unquoted_path_pattern = pp.Word(path_chars)
    # Handle quoted strings for paths containing spaces or special chars
    quoted_string = pp.originalTextFor(pp.QuotedString('"', escChar='\\') | pp.QuotedString("'", escChar='\\'))

    # Tag Term: tag:<name> or just <name> (bare word)
    # Need to ensure bare words aren't keywords (handled later)
    bare_identifier_tag = identifier.copy().setParseAction(lambda t: Tag(t[0]))
    tag_term = (pp.Keyword("tag:") + identifier).setParseAction(lambda t: Tag(t[1])) | \
               bare_identifier_tag # Bare word defaults to tag

    # Path Term: path:<pattern> (pattern can be unquoted or quoted string)
    path_pattern = quoted_string.copy().setParseAction(lambda t: t[0][1:-1]) | unquoted_path_pattern
    path_term = (pp.Keyword("path:") + path_pattern).setParseAction(lambda t: PathTerm(t[1]))

    # Set Term: set:<name>
    set_term = (pp.Keyword("set:") + identifier).setParseAction(lambda t: Set(t[1]))

    # Untagged Term: untagged
    untagged_term = pp.CaselessKeyword("untagged").setParseAction(lambda: Untagged())

    # All Term: all or *
    all_term = (pp.CaselessKeyword("all") | pp.Literal("*")).setParseAction(lambda: All())

    # Combine all basic terms (order matters for bare word matching)
    # Make sure specific keywords like 'untagged', 'all', 'tag:', etc. are matched *before* the generic bare word tag
    basic_term = pp.Group(
                    all_term |
                    untagged_term |
                    set_term |
                    path_term |
                    tag_term # Keep tag_term (which includes bare word) last among keyword-like terms
                 ).setParseAction(lambda t: t[0][0]) # Extract the AST node from the group

    # --- Define Operators and Precedence ---
    # Use infixNotation (formerly operatorPrecedence) for handling precedence and associativity
    expr = pp.infixNotation(basic_term, [
        (NOT, 1, pp.opAssoc.RIGHT, lambda t: Not(t[0][1])),
        # Implicit AND: Define a pseudo-operator that matches juxtaposition
        # We'll handle this by parsing sequences and converting them later if AND/OR not present
        # For now, let pyparsing handle explicit AND first
        (AND, 2, pp.opAssoc.LEFT, lambda t: And(t[0][0::2])), # Process left-associative AND
        # Implicit AND will be handled by processing lists of results
        (pp.Optional(AND, default=None), 2, pp.opAssoc.LEFT), # Placeholder for implicit AND logic
        (OR, 2, pp.opAssoc.LEFT, lambda t: Or(t[0][0::2])), # Process left-associative OR
    ])

    # --- Refine parse actions to handle implicit AND ---
    # The default list structure from infixNotation needs processing
    # Define actions to convert ['a', None, 'b'] -> And(['a', 'b']) etc.
    def process_infix_list(tokens):
        # If the result from infixNotation is not a list/ParseResults
        # (e.g., for a single term query like "python"),
        # it's already the final AST node. Return it directly.
        # We check against list as well as ParseResults for safety.
        if not isinstance(tokens[0], (pp.ParseResults, list)):
            return tokens[0]
        tlist = tokens[0].asList()
        #print(f"Processing list: {tlist}") # Debug
        while len(tlist) >= 3:
            # Find first operator (OR has higher precedence in the *list processing* phase)
            op_indices = [i for i, x in enumerate(tlist) if isinstance(x, (Or, And)) or x is None]
            if not op_indices: break

            # Prioritize explicit OR, then explicit AND, then implicit AND (None)
            or_idx = next((i for i, x in enumerate(tlist) if isinstance(x, Or)), None)
            and_idx = next((i for i, x in enumerate(tlist) if isinstance(x, And)), None)
            implicit_idx = next((i for i, x in enumerate(tlist) if x is None), None)

            idx_to_process = -1
            op_node_type = None

            if or_idx is not None: idx_to_process, op_node_type = or_idx, Or
            elif and_idx is not None: idx_to_process, op_node_type = and_idx, And
            elif implicit_idx is not None: idx_to_process, op_node_type = implicit_idx, And
            else: break
            operand1, operand2 = tlist[idx_to_process - 1], tlist[idx_to_process + 1]
            if isinstance(operand1, op_node_type): new_node = op_node_type(operand1.operands + [operand2])
            elif isinstance(operand2, op_node_type): new_node = op_node_type([operand1] + operand2.operands)
            else: new_node = op_node_type([operand1, operand2])





            # Replace the operands and operator with the new node
            tlist = tlist[:idx_to_process-1] + [new_node] + tlist[idx_to_process+2:]

        return tlist[0] if tlist else None

    # Use infixNotation with the helper
    expr = pp.infixNotation(basic_term, [
        (NOT, 1, pp.opAssoc.RIGHT, lambda t: Not(t[0][1])),
        # Use originalTextFor('') as a placeholder for implicit AND
        # It matches zero-width space between terms allowing list building
        (pp.Optional(AND, default=None), 2, pp.opAssoc.LEFT), # Matches explicit AND or juxtaposition
        (OR, 2, pp.opAssoc.LEFT),
    ]).setParseAction(process_infix_list)


    # --- Final Parser ---
    # Add start and end anchors to ensure the whole string is parsed
    final_parser = pp.StringStart() + expr + pp.StringEnd()

    # Filter out specific keywords from being matched as bare tags
    # We do this *after* defining the grammar using a condition on the Tag node
    reserved_keywords = {"AND", "OR", "NOT", "tag", "path", "set", "untagged", "all"}
    bare_identifier_tag.addCondition(
         lambda tokens: tokens[0].tag_name.upper() not in reserved_keywords,
         message="Identifier is a reserved keyword"
    )

    def check_bare_tag(tokens):
        node = tokens[0]
        if isinstance(node, Tag):
            if node.tag_name.upper() in reserved_keywords:
                raise pp.ParseException(f"'{node.tag_name}' is a reserved keyword and cannot be used as a bare tag.")
        # Must return the original tokens for chained actions
        return tokens

    # Apply the check to the 'identifier' part *before* it's parsed into a Tag node
    # Modify the bare identifier rule within tag_term definition
    bare_identifier = identifier.copy().setParseAction(lambda t: Tag(t[0])).addCondition(
         lambda tokens: tokens[0].tag_name.upper() not in reserved_keywords,
         message="Identifier is a reserved keyword"
    )
    tag_term = (pp.Keyword("tag:") + identifier).setParseAction(lambda t: Tag(t[1])) | bare_identifier


    # Rebuild the basic_term and expr with the updated tag_term
    basic_term = pp.Group(
                    all_term |
                    untagged_term |
                    set_term |
                    path_term |
                    tag_term # Use updated tag_term
                 ).setParseAction(lambda t: t[0][0])

    expr = pp.infixNotation(basic_term, [
        (NOT, 1, pp.opAssoc.RIGHT, lambda t: Not(t[0][1])),
        (pp.Optional(AND, default=None), 2, pp.opAssoc.LEFT),
        (OR, 2, pp.opAssoc.LEFT),
    ]).setParseAction(process_infix_list)

    final_parser = pp.StringStart() + expr + pp.StringEnd()


    return final_parser


# --- Public Parse Function ---
# Cache the parser instance
_parser_instance = None

def parse_query(query_string: str) -> AstNode:
    """Parses the scope query string into an AST. Raises ParseException on error."""
    global _parser_instance
    if _parser_instance is None:
        _parser_instance = build_parser()

    try:
        # Use parseString with parseAll=True to ensure the entire string matches
        result = _parser_instance.parseString(query_string, parseAll=True)
        # The result should be a ParseResults object containing the single root AST node
        if result and len(result) == 1:
             ast_root = result[0]
             #print(f"Parsed AST: {ast_root}") # Debug print
             return ast_root
        else:
            # This case might occur if parsing partially succeeded but not fully
             raise pp.ParseException(query_string, msg="Could not fully parse query expression.")

    except pp.ParseException as e:
        # Re-raise or handle the error more gracefully
        # print(f"Parse Error: {e.explain()}") # Detailed explanation
        # print(f"             {e.line}")
        # print(f"             {' ' * (e.column - 1)}^")
        raise ValueError(f"Invalid query syntax near '{e.line[e.column-1:]}': {e.msg}") from e
    except Exception as e:
        # Catch other potential errors during parsing
        raise ValueError(f"Unexpected error parsing query: {e}") from e
