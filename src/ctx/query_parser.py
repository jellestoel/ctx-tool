
# src/ctx/query_parser.py
import pyparsing as pp
from typing import Union, List, Type
from dataclasses import dataclass, field

# --- AST Node Definitions ---
# (Keep existing: AstNode, Tag, PathTerm, Set, Untagged, All, Not, And, Or)
# Ensure they have __eq__ and __repr__ defined
@dataclass
class AstNode:
    pass

@dataclass
class Tag(AstNode):
    tag_name: str
    def __repr__(self): return f"Tag('{self.tag_name}')"

@dataclass
class PathTerm(AstNode):
    pattern: str
    def __repr__(self): return f"PathTerm('{self.pattern}')"

@dataclass
class Set(AstNode):
    set_name: str
    def __repr__(self): return f"Set('{self.set_name}')"

@dataclass
class Untagged(AstNode):
    def __repr__(self): return "Untagged()"

@dataclass
class All(AstNode):
    def __repr__(self): return "All()"

@dataclass
class Not(AstNode):
    operand: AstNode
    def __repr__(self): return f"Not({self.operand!r})"

@dataclass
class And(AstNode):
    operands: List[AstNode] = field(default_factory=list)
    # Ensure consistent order for comparison in tests if needed
    def __post_init__(self): self.operands.sort(key=repr)
    def __repr__(self): return f"And({self.operands!r})"

@dataclass
class Or(AstNode):
    operands: List[AstNode] = field(default_factory=list)
    # Ensure consistent order for comparison in tests if needed
    def __post_init__(self): self.operands.sort(key=repr)
    def __repr__(self): return f"Or({self.operands!r})"

# --- Simplified Parser Definition (Requires Explicit AND) ---

# Keywords and Operators (case insensitive)
AND, OR, NOT_OP = map(pp.CaselessKeyword, "AND OR NOT".split())
TAG, PATH, SET = map(pp.CaselessKeyword, "tag path set".split())
UNTAGGED_KW = pp.CaselessKeyword("untagged")
ALL_KW = pp.CaselessKeyword("all")
STAR = pp.Literal("*")

# Basic values
identifier = pp.Word(pp.alphas + "_-.", pp.alphanums + "_-.") # For tags/sets
# Allow most chars in unquoted paths except whitespace, parens, operators
path_safe_chars = pp.alphanums + "_-.*/?[]!"
path_unquoted_value = pp.Word(path_safe_chars)
path_value = pp.quotedString.copy().setParseAction(pp.removeQuotes) | path_unquoted_value

# --- Terminal Node Definitions ---
# Use setParseAction to directly create AST nodes

tag_term = pp.Group(pp.Optional(TAG + ":") + identifier)\
    .setParseAction(lambda t: Tag(t[0][-1]))

path_term = pp.Group(PATH + ":" + path_value)\
    .setParseAction(lambda t: PathTerm(t[0][-1]))

set_term = pp.Group(SET + ":" + identifier)\
    .setParseAction(lambda t: Set(t[0][-1]))

untagged_term = UNTAGGED_KW.copy().setParseAction(lambda: Untagged())
all_term = (ALL_KW | STAR).copy().setParseAction(lambda: All())

# Bare word defaults to tag, must not be a reserved keyword
reserved_keywords = AND | OR | NOT_OP | TAG | PATH | SET | UNTAGGED_KW | ALL_KW | STAR 

bare_word_term = ~reserved_keywords + identifier.copy().setParseAction(Tag)


# Base term (order matters for parsing ambiguity)
base_term = (
    untagged_term |   # Specific keywords first
    all_term |
    path_term |       # Then terms with prefixes
    set_term |
    tag_term |
    bare_word_term    # General bare word last
)

# --- Define Expression using infixNotation ---
# Use Forward for recursive definition (for parentheses)
query_expr = pp.Forward()

# Define how to handle binary operators (AND, OR)
# Input 't' is a ParseResults object from infixNotation, e.g., [operand1, op, operand2, op, operand3]
def build_binary_op(node_type: Type[Union[And, Or]]):
    def _builder(t):
        # t[0] contains the flat list [operand1, op, operand2, op, operand3, ...]
        operands = t[0][0::2] # Extract operands (already parsed AST nodes)
        # FIX: operands is already a list, no need for asList()
        return node_type(operands=list(operands)) # Pass the list directly (wrap in list() for safety?)
    return _builder


# Parenthesized expression
parenthesized_expr = pp.Suppress("(") + query_expr + pp.Suppress(")")

# Atom (basic building block for infixNotation)
atom = base_term | parenthesized_expr

# Define the operator precedence and parse actions
query_expr <<= pp.infixNotation(
    atom,
    [
        # Level 1: NOT (Right associative)
        (NOT_OP, 1, pp.opAssoc.RIGHT, lambda t: Not(operand=t[0][1])), # t[0] = [NOT, operand]
        # Level 2: AND (Left associative) - EXPLICIT AND ONLY
        (AND, 2, pp.opAssoc.LEFT, build_binary_op(And)),
        # Level 3: OR (Left associative)
        (OR, 2, pp.opAssoc.LEFT, build_binary_op(Or)),
    ]
)

# Final parser structure
final_parser = pp.StringStart() + query_expr + pp.StringEnd()

# --- Main Parsing Function ---
def parse_query(query_string: str) -> AstNode:
    """Parses the query string and returns the root AST node."""
    try:
        parsed = final_parser.parseString(query_string, parseAll=True)
        # The result of parseString is a ParseResults object; get the single root node
        if not parsed or len(parsed) != 1:
            raise ValueError(f"Parsing resulted in unexpected structure: {parsed}")
        return parsed[0]
    except pp.ParseException as e:
        error_context = ""
        if hasattr(e, 'line') and isinstance(e.line, str):
            # Show context around the error location
            start = max(0, e.loc - 10)
            end = min(len(e.line), e.loc + 10)
            error_context = f"...{e.line[start:e.loc]}>>>{e.line[e.loc:end]}..."

        raise ValueError(f"Invalid query syntax at column {e.col}: {e.msg}. Context: '{error_context}'") from e
    except Exception as e:
        # Catch other potential errors during parsing/AST building
        raise ValueError(f"Error building query AST: {e}") from e
