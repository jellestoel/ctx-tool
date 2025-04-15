# src/ctx/query_parser.py
from dataclasses import dataclass, field
from typing import List, Union, Type, Optional
import pyparsing as pp

# --- AST Node Definitions ---

class AstNode:
    """Base class for all AST nodes."""
    pass

@dataclass
class Tag(AstNode):
    tag_name: str
    def __repr__(self): return f"Tag({self.tag_name!r})" # Changed repr slightly

@dataclass
class PathTerm(AstNode):
    pattern: str
    def __repr__(self): return f"PathTerm({self.pattern!r})"

@dataclass
class Set(AstNode):
    set_name: str
    def __repr__(self): return f"Set({self.set_name!r})"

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
    def __repr__(self): return f"And({self.operands!r})"

@dataclass
class Or(AstNode):
    operands: List[AstNode] = field(default_factory=list)
    def __repr__(self): return f"Or({self.operands!r})"


# --- PyParsing Grammar Definition ---

# Keywords (case-insensitive)
TAG = pp.CaselessKeyword("tag") | pp.CaselessKeyword("t")
PATH = pp.CaselessKeyword("path") | pp.CaselessKeyword("p")
SET = pp.CaselessKeyword("set") | pp.CaselessKeyword("s")
IS = pp.CaselessKeyword("is") # For is:untagged
UNTAGGED_KW = pp.CaselessKeyword("untagged")
ALL_KW = pp.CaselessKeyword("all") | pp.Literal("*") # Allow '*' as alias for all
NOT_OP = pp.CaselessKeyword("not")
AND_OP = pp.CaselessKeyword("and")
OR_OP = pp.CaselessKeyword("or")

# Basic values
# Allow almost anything except whitespace and parentheses as simple tag/set names
# For paths, allow more characters including '/', '*', '.'
tag_char = pp.Word(pp.printables, exclude_chars='():')
path_char = pp.Word(pp.printables, exclude_chars='():') # Allow '*' and '/'
set_char = pp.Word(pp.printables, exclude_chars='():')

# Define expression components
# Use QuotedString for paths/tags if needed, or allow unquoted simple ones
# Unquoted value first, then maybe quoted string? Or just allow more chars?
# Let's allow richer unquoted values first.
# Need to be careful not to consume keywords like AND/OR as part of a tag.
# Use `~` (NotAny) to prevent keywords from being parsed as tag names.
value = ~AND_OP + ~OR_OP + ~NOT_OP + pp.Word(pp.printables, exclude_chars='()')

# Terminals
tag_expr = (TAG + pp.Suppress(":") + value).setParseAction(lambda t: Tag(t[1]))
path_expr = (PATH + pp.Suppress(":") + value).setParseAction(lambda t: PathTerm(t[1])) # value allows '*' etc.
set_expr = (SET + pp.Suppress(":") + value).setParseAction(lambda t: Set(t[1]))
untagged_expr = (IS + pp.Suppress(":") + UNTAGGED_KW).setParseAction(lambda t: Untagged()) | UNTAGGED_KW.copy().setParseAction(lambda t: Untagged())
all_expr = ALL_KW.copy().setParseAction(lambda t: All()) # Use copy to avoid modifying original

# Implicit tag (must not be a keyword or special term)
# Make sure it doesn't match keywords/terminals defined above
implicit_tag_term = ~(TAG | PATH | SET | IS | UNTAGGED_KW | ALL_KW | NOT_OP | AND_OP | OR_OP | pp.Literal("(") | pp.Literal(")")) + value.copy()
implicit_tag_expr = implicit_tag_term.copy().setParseAction(lambda t: Tag(t[0]))

# Base atom (terminal expression or a parenthesized group)
expr = pp.Forward() # Forward declaration for recursion
atom = (
    tag_expr | path_expr | set_expr | untagged_expr | all_expr | implicit_tag_expr
    | pp.Suppress("(") + expr + pp.Suppress(")")
)

# Define operator precedence using infixNotation
# Apply NOT first, then AND, then OR
expr <<= pp.infixNotation(atom, [
    (NOT_OP, 1, pp.opAssoc.RIGHT, lambda t: Not(t[0][1])),
    # *** FIX: Remove .asList() after slicing ***
    (AND_OP, 2, pp.opAssoc.LEFT, lambda t: And(t[0][0::2])), # Slice returns a list already
    (OR_OP, 2, pp.opAssoc.LEFT, lambda t: Or(t[0][0::2])),   # Slice returns a list already
])

# Final parser
query_parser = pp.StringStart() + expr + pp.StringEnd()


def parse_query(query_string: str) -> AstNode:
    """Parses the query string and returns the root AST node."""
    try:
        parsed = query_parser.parseString(query_string, parseAll=True)
        if not parsed or len(parsed) > 1:
             # Should not happen with parseAll=True and StringEnd
             raise ValueError(f"Parsing resulted in unexpected structure: {parsed}")
        return parsed[0] # Result is typically wrapped in a list
    except pp.ParseException as e:
        # Provide more context from the exception
        raise ValueError(f"Invalid query syntax near '{e.line[e.loc:e.loc+15].strip()}' (col {e.col}): {e.msg}") from e
    except Exception as e:
         # Catch other potential errors during parsing setup or action execution
         raise ValueError(f"An unexpected error occurred during query parsing: {e}") from e


