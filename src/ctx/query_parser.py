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
pp.ParserElement.enablePackrat() # Enable packrat parsing for potential performance boost and complexity handling
AND, OR, NOT_OP = map(pp.CaselessKeyword, "AND OR NOT".split())
# Define keywords with aliases
TAG_KW = pp.CaselessKeyword("tag") | pp.CaselessKeyword("t")
PATH_KW = pp.CaselessKeyword("path") | pp.CaselessKeyword("p")
SET_KW = pp.CaselessKeyword("set") | pp.CaselessKeyword("s")
UNTAGGED_KW = pp.CaselessKeyword("untagged") | pp.CaselessKeyword("is") # "is" alias added
ALL_KW = pp.CaselessKeyword("all")
STAR = pp.Literal("*")

# Basic values
tag_set_identifier = pp.Word(pp.alphanums + "_-.")

# --- Path Value Parsing (Revised) ---
quoted_path_value = pp.quotedString.copy().setParseAction(pp.removeQuotes)
# More permissive unquoted path: anything not parentheses or whitespace
# Combine ensures it's treated as a single token.
path_unquoted_value = pp.Combine(pp.OneOrMore(pp.CharsNotIn("() \t")))
path_value = quoted_path_value | path_unquoted_value # Quoted takes precedence

# --- Terminal Node Definitions ---

# Use functions instead of lambdas for clarity and better scope handling
def make_tag(t):
    # For 'tag:foo', t[0] is ParseResults(['tag', ':', 'foo']) -> t[0][-1] is 'foo'
    # For 'foo', t[0] is just the string 'foo'
    val = t[0]
    if isinstance(val, str):
        return Tag(val)
    elif isinstance(val, (list, pp.ParseResults)) and len(val) > 0:
        return Tag(str(val[-1])) # Assume identifier is last element
    else:
        raise pp.ParseException(f"Unexpected structure for Tag parse action: {t!r}")

def make_pathterm(t):
     # For 'path:foo', t[0] is ParseResults(['path', ':', 'foo']) -> t[0][-1] is 'foo'
    val = t[0]
    if isinstance(val, (list, pp.ParseResults)) and len(val) > 0:
         pattern_str = str(val[-1])
         # print(f"DEBUG: make_pathterm extracted: '{pattern_str}' from {t!r}") # Add debug print
         return PathTerm(pattern_str)
    else:
        # This case shouldn't happen with Group anymore, but handle defensively
        raise pp.ParseException(f"Unexpected structure for PathTerm parse action: {t!r}")

def make_set(t):
     # For 'set:foo', t[0] is ParseResults(['set', ':', 'foo']) -> t[0][-1] is 'foo'
    val = t[0]
    if isinstance(val, (list, pp.ParseResults)) and len(val) > 0:
         return Set(str(val[-1])) # Use AST class 'Set'
    else:
        raise pp.ParseException(f"Unexpected structure for Set parse action: {t!r}")

# Suppress the colon after the keyword
COLON = pp.Suppress(":")

tag_term = pp.Group(TAG_KW + COLON + tag_set_identifier).setParseAction(make_tag)
# Path term uses the revised path_value
path_term = pp.Group(PATH_KW + COLON + path_value).setParseAction(make_pathterm)
set_term = pp.Group(SET_KW + COLON + tag_set_identifier).setParseAction(make_set)
# Untagged term - Added "is" alias in UNTAGGED_KW definition
untagged_term = UNTAGGED_KW.copy().setParseAction(lambda: Untagged())
all_term = (ALL_KW | STAR).copy().setParseAction(lambda: All())

# Bare word defaults to tag, must not be a reserved keyword
# Update reserved_keywords list to include new compound keywords
# Important: Define keyword_or_paren *before* bare_word_identifier uses it implicitly via reserved_keywords_for_bare
keyword_or_paren = AND | OR | NOT_OP | pp.Literal("(") | pp.Literal(")") | pp.StringEnd() # Used for path lookahead etc.
reserved_keywords_for_bare = (AND | OR | NOT_OP | TAG_KW | PATH_KW | SET_KW | UNTAGGED_KW | ALL_KW | STAR)

# Bare word identifier (must not be a reserved keyword)
bare_word_identifier = ~reserved_keywords_for_bare + tag_set_identifier.copy()
bare_word_term = bare_word_identifier.copy().setParseAction(make_tag) # Use the same make_tag helper

# Base term (order matters for parsing ambiguity)
base_term = (
    all_term | # Match '*' or 'all' first
    untagged_term | # Match 'untagged' / 'is' next
    tag_term | # Match 'tag:foo'
    path_term | # Match 'path:...'
    set_term | # Match 'set:foo'
    bare_word_term # Match bare 'foo' last
)

# --- Define Expression using infixNotation ---
# Use Forward for recursive definition (for parentheses)
query_expr = pp.Forward()
atom = base_term | pp.Suppress("(") + query_expr + pp.Suppress(")") # Ensure parens work

def make_not(t):
    # t[0] structure is [NOT, operand_node]
    return Not(operand=t[0][1])

# --- Corrected Binary Operator Builder ---
def build_binary_op(node_type: Type[Union[And, Or]]):
    def _builder(t):
        # t[0] contains the flat list [operand1, op, operand2, op, operand3, ...]
        operands = t[0][0::2] # Extract operands (already parsed AST nodes)
        # FIX: operands is already a list-like structure, no need for asList()
        return node_type(operands=list(operands)) # Convert to list for safety and pass
    return _builder

# Parenthesized expression
parenthesized_expr = pp.Suppress("(") + query_expr + pp.Suppress(")")

# Atom (basic building block for infixNotation)
atom = base_term | parenthesized_expr

# Define the operator precedence and parse actions using the corrected builder
query_expr <<= pp.infixNotation(
    atom,
    [
        (NOT_OP, 1, pp.opAssoc.RIGHT, make_not),
        (AND, 2, pp.opAssoc.LEFT, build_binary_op(And)), # <-- FIX: Use corrected builder
        (OR, 2, pp.opAssoc.LEFT, build_binary_op(Or)),   # <-- FIX: Use corrected builder
    ]
)

# Final parser structure
final_parser = pp.StringStart() + query_expr + pp.StringEnd()

# --- Main Parsing Function ---
def parse_query(query_string: str) -> AstNode:
    """Parses the query string and returns the root AST node."""
    try:
        pp.ParserElement.resetCache() # Good practice before parsing complex grammars
        parsed = final_parser.parseString(query_string, parseAll=True)
        if not parsed or len(parsed) != 1:
            # This case should ideally not happen with parseAll=True if parsing succeeds
            raise ValueError(f"Parsing resulted in unexpected structure: {parsed!r}")
        return parsed[0]
    except pp.ParseException as e:
        # Improved error message context
        error_context = f"...{e.line[max(0, e.loc - 10):e.loc]} >>> {e.line[e.loc:min(len(e.line), e.loc + 10)]}..." \
                        if hasattr(e, 'line') and isinstance(e.line, str) else ""
        # Correct column number (pyparsing is 0-based, humans 1-based)
        raise ValueError(f"Invalid query syntax at column {e.col + 1}: {e.msg}. Context: '{error_context}'") from e
    except Exception as e:
        # Catch other potential errors during parsing/AST building
        # Add more specific exception handling if needed later
        raise ValueError(f"Error building query AST: {e}") from e

# --- END: src/ctx/query_parser.py ---
