**LLM Prompt for New Thread:**

**Goal:**

We are refactoring the file selection mechanism for the Python CLI tool `ctx-tool`. This tool helps users gather code context (files) based on tags, paths, and predefined "sets" stored in a `.ctx` directory.

Currently, the `ctx show`, `ctx copy`, and `ctx list files` commands select files using either:
a) A positional `<set_name>` argument.
b) Mutually exclusive `--include` and `--exclude` flags using a simple `+/-/tag/*` syntax.

We want to **replace** this mechanism with a single, mandatory `--scope "EXPRESSION"` argument for these three commands (`show`, `copy`, `list files`). This expression will use a more powerful query language.

Crucially, the way sets themselves are *defined* (`ctx set define`) will **remain unchanged**, using the old `--include`/`--exclude` syntax. The new `--scope` expression language needs to be able to reference these simply defined sets using `set:name`.

**Task:**

Help me implement this change step-by-step. We will focus on:
1.  Modifying the CLI argument parsing (`argparse`) in `src/ctx/cli.py`.
2.  Defining and implementing the parsing of the new scope expression language (likely into an AST) within `src/ctx/context.py` or a new parser module.
3.  Implementing the evaluation logic for the parsed expression in `src/ctx/context.py`, including resolving `set:name` terms by using the *existing* set definition logic.

**Scope Expression Language Specification:**

1.  **Argument:** Filtering is controlled by a single, mandatory `--scope "QUERY_STRING"` argument for `show`, `copy`, and `list files`.
2.  **Query String Structure:** A string composed of `Terms` combined with `Operators`.
3.  **Terms:**
    *   `tag:<tagname>`: Matches files having `<tagname>`.
    *   `path:<glob_pattern>`: Matches files whose relative path matches `<glob_pattern>`. Quotes are needed if the pattern contains spaces or shell metacharacters intended literally. Uses standard `pathlib.Path.match` glob syntax.
    *   `set:<set_name>`: Matches files belonging to the predefined `<set_name>`. **Resolution uses the *old* simple `include/exclude` rules stored for the set.**
    *   `<bare_word>`: Defaults to `tag:<bare_word>`. Bare words cannot be operators (`AND`, `OR`, `NOT`) or special terms.
    *   `untagged`: Matches files with no tags.
    *   `all` or `*`: Matches all files in the manifest.
4.  **Operators (Case-Insensitive):**
    *   `AND`: Logical conjunction.
    *   `OR`: Logical disjunction.
    *   `NOT`: Logical negation (applies to the term immediately following).
5.  **Grouping:**
    *   `( )`: Parentheses are used to group expressions and override default precedence.
6.  **Precedence (Highest to Lowest):**
    *   `()`
    *   `NOT`
    *   `AND` (Implicit AND has same precedence)
    *   `OR`
7.  **Implicit `AND`:** If two `Terms` appear consecutively with no explicit `AND` or `OR` operator between them, `AND` is implied. E.g., `python backend` is equivalent to `python AND backend`.
8.  **Evaluation:** The query string is parsed into a logical structure (AST) and evaluated for each file in the manifest based on its tags and path. `set:name` evaluation involves fetching the set's simple `+/-` rules and applying that logic, *not* recursively parsing another scope expression.

