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
    # Define keywords without actions here; actions applied in infixNotation or process_list
    AND = pp.CaselessKeyword("AND")
    OR = pp.CaselessKeyword("OR")
    NOT = pp.CaselessKeyword("NOT")

    # --- Define Terminals (Keep as before) ---
    identifier = pp.Word(pp.alphanums + "_-.:")
    path_chars = pp.alphanums + "_-.:/?*[]"
    unquoted_path_pattern = pp.Word(path_chars)
    quoted_string = pp.originalTextFor(pp.QuotedString('"', escChar='\\') | pp.QuotedString("'", escChar='\\'))
    bare_identifier_tag = identifier.copy().setParseAction(lambda t: Tag(t[0]))
    tag_term = (pp.Keyword("tag:") + identifier).setParseAction(lambda t: Tag(t[1])) | bare_identifier_tag
    path_pattern = quoted_string.copy().setParseAction(lambda t: t[0][1:-1]) | unquoted_path_pattern
    path_term = (pp.Keyword("path:") + path_pattern).setParseAction(lambda t: PathTerm(t[1]))
    set_term = (pp.Keyword("set:") + identifier).setParseAction(lambda t: Set(t[1]))
    untagged_term = pp.CaselessKeyword("untagged").setParseAction(lambda: Untagged())
    all_term = (pp.CaselessKeyword("all") | pp.Literal("*")).setParseAction(lambda: All())
    basic_term = pp.Group(
                    all_term |
                    untagged_term |
                    set_term |
                    path_term |
                    tag_term
                 ).setParseAction(lambda t: t[0][0])

    # --- Revised List Processor ---
    # This function takes the flat list like [operand, operator, operand, ...]
    # and reduces it based on precedence.
    def process_operator_list(tokens):
        # Handle single term case directly
        if not isinstance(tokens[0], (pp.ParseResults, list)):
            return tokens[0]

        tlist = tokens[0].asList()

        # Helper to combine operands for a given operator type
        def combine_operands(op1, op2, op_node_type):
            if isinstance(op1, op_node_type):
                 return op_node_type(op1.operands + [op2])
            # elif isinstance(op2, op_node_type): # Handle right-assoc if needed; AND/OR are left
            #      return op_node_type([op1] + op2.operands)
            else:
                 return op_node_type([op1, op2])

        # Process AND / Implicit AND (Precedence Level 2) - Left Associative
        i = 0
        while i < len(tlist):
            is_explicit_and = isinstance(tlist[i], str) and tlist[i].upper() == "AND"
            is_implicit_and = tlist[i] is None # Check for our implicit marker
            if (is_explicit_and or is_implicit_and) and i > 0 and i < len(tlist) - 1:
                operand1 = tlist[i-1]
                operand2 = tlist[i+1]
                new_node = combine_operands(operand1, operand2, And)
                tlist = tlist[:i-1] + [new_node] + tlist[i+2:]
                i = 0 # Restart scan after reduction
                continue
            i += 1

        # Process OR (Precedence Level 3) - Left Associative
        i = 0
        while i < len(tlist):
            if isinstance(tlist[i], str) and tlist[i].upper() == "OR" and i > 0 and i < len(tlist) - 1:
                operand1 = tlist[i-1]
                operand2 = tlist[i+1]
                new_node = combine_operands(operand1, operand2, Or)
                tlist = tlist[:i-1] + [new_node] + tlist[i+2:]
                i = 0 # Restart scan
                continue
            i += 1

        # Final check: should be reduced to a single node
        if len(tlist) == 1:
            return tlist[0]
        else:
            # This indicates a parsing logic error or incomplete reduction
            raise pp.ParseException(f"Expression could not be fully reduced. Remainder: {tlist}")


    # --- Define Operators using infixNotation ---
    # Let infixNotation handle the list building with operators/None as markers
    expr = pp.infixNotation(basic_term, [
        # Level 1: NOT (Right Associative) - Action creates the Node directly
        (NOT, 1, pp.opAssoc.RIGHT, lambda t: Not(t[0][1])),
        # Level 2: AND / Implicit AND (Left Associative)
        # Use AND keyword as the marker for explicit AND
        (AND, 2, pp.opAssoc.LEFT),
        # Use pp.Empty with a parse action that returns None for implicit AND
        (pp.Empty().setParseAction(lambda: None), 2, pp.opAssoc.LEFT),
        # Level 3: OR (Left Associative)
        # Use OR keyword as the marker
        (OR, 2, pp.opAssoc.LEFT),
    ]).setParseAction(process_operator_list) # Apply the final list reducer


    # --- Final Parser Setup (Keyword check, start/end anchors) ---
    final_parser = pp.StringStart() + expr + pp.StringEnd()
    reserved_keywords = {"AND", "OR", "NOT", "tag", "path", "set", "untagged", "all"}
    bare_identifier_tag.addCondition(
         lambda tokens: tokens[0].tag_name.upper() not in reserved_keywords,
         message="Identifier is a reserved keyword"
    )

    return final_parser


# --- Public Parse Function (Keep as before) ---
_parser_instance = None
def parse_query(query_string: str) -> AstNode:
    global _parser_instance
    if _parser_instance is None:
        _parser_instance = build_parser()
    try:
        result = _parser_instance.parseString(query_string, parseAll=True)
        if result and len(result) == 1:
             ast_root = result[0]
             return ast_root
        else:
             raise pp.ParseException(query_string, msg="Could not fully parse query expression.")
    except pp.ParseException as e:
        raise ValueError(f"Invalid query syntax near '{e.line[e.column-1:]}': {e.msg}") from e
    except Exception as e:
        # Catch other potential errors during parsing or reduction
        raise ValueError(f"Unexpected error parsing query: {e}") from e

