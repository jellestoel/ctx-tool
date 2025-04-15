# ctx-tool: Stop Manually Copy-Pasting Code for Your LLM!

Ever find yourself digging through your project, copying snippets from different files just to ask an LLM a question about your code? It's tedious, error-prone, and you often miss crucial context.

**`ctx-tool` solves this.**

It helps you instantly gather the *right* code and context from your project using tags, path patterns, powerful query expressions, and reusable recipes ("sets"), ready to be pasted into your favorite LLM.

## The "Aha!" Moment - A Quick Example

**Problem:** You want to ask ChatGPT/Claude/etc. about your Python backend API, but *only* the API routes and related models, specifically excluding any test files.

**The Old Way:**
1.  Find `api/routes/users.py`, copy content.
2.  Find `api/routes/products.py`, copy content.
3.  Find `models/user.py`, copy content.
4.  Find `models/product.py`, copy content.
5.  Find `utils/auth_helpers.py`, copy content.
6.  Paste everything together... oops, forgot `schemas/product_schema.py`!
7.  Go back, find it, copy, paste again.
8.  Accidentally included some test code? LLM might get confused.

**The `ctx-tool` Way:**

*(One-time setup)*
```bash
# 1. Tell ctx about your Python files
ctx manifest add --pattern 'src/**/*.py' --tags python

# 2. Tag the relevant components
ctx manifest tag src/api/routes/** --tags api backend route
ctx manifest tag src/models/** --tags model backend
ctx manifest tag src/schemas/** --tags schema backend
ctx manifest tag src/utils/** --tags util backend # Or tag specific utils
ctx manifest tag tests/** --tags test # Tag tests separately

# 3. Define a reusable "set" for your backend API context
#    (Set *definition* still uses simple include/exclude for convenience)
ctx set define backend_api --include='+api +model +schema +util' --exclude='-test'
```

*(Every time you need it)*
```bash
# 4a. Instantly copy using the predefined set within a scope query!
ctx copy --scope "set:backend_api"
# Ready to paste into your LLM!

# 4b. Or, use a direct query without a predefined set:
ctx copy --scope "(tag:api OR tag:model OR tag:schema OR tag:util) AND NOT tag:test"
# Also ready to paste!

# 4c. Combine tags and paths:
ctx copy --scope "tag:backend AND NOT path:tests/**"
```

**Result:** Faster, consistent, less error-prone context gathering. Use powerful queries directly or reference reusable sets defined once.

## Why Use `ctx-tool`?

*   **Save Time:** No more manual searching and copying.
*   **Reduce Errors:** Consistently grab the right files, avoid missing context or including irrelevant code.
*   **Powerful Selection:** Use tags, path patterns, boolean logic (`AND`, `OR`, `NOT`), and parentheses for precise file selection.
*   **Reusable Context:** Define common contexts as "sets" (using simple rules) and reference them in your queries (`set:name`).
*   **`.gitignore` Aware:** Automatically skips ignored files by default when adding via `manifest add`.
*   **LLM Friendly Output:** Formats the combined code clearly with start/end markers for each file.
*   **Simple & Stateless:** No complex state to manage. What you query for is what you get.

## How It Works: Core Concepts

`ctx-tool` manages context using files within a `.ctx` directory in your project root:

1.  **Find Project Root:** Looks for `.git` or a `.ctx-root` file marker upwards from where you run it. Falls back to the current directory with a warning.
2.  **Manifest (`.ctx/manifest.tsv`):** An index of files you've told `ctx-tool` about. You add files using `ctx manifest add` (with paths or `--pattern`). Format: `path/relative/to/root@@@MANIFEST@@@tag1 tag2`
3.  **Tags:** Simple labels (like `backend`, `ui`, `feature-x`) you apply to files in the manifest using `ctx manifest tag` or during `add`.
4.  **Sets (`.ctx/context_sets.cfg`):** Named recipes defining which *tags* to include or exclude. **Important:** Sets are *defined* using `ctx set define` with simple include/exclude rules (`+tag`, `-tag`, `+*`, `-*`, `+`, `-`). They are *used* within scope queries via the `set:<set_name>` term. Format: `set_name@@@SETS@@@inc_spec@@@SETS@@@exc_spec`
5.  **Scope Query (`--scope "QUERY"`):** A mandatory argument for `show`, `copy`, and `list files` that uses a query language to select files.
    *   **Query String Structure:** Composed of `Terms` combined with `Operators`.
    *   **Terms:**
        *   `tag:<tagname>` or `<tagname>` (bare word): Matches files having `<tagname>`. Bare words cannot be operators or keywords.
        *   `path:<glob_pattern>`: Matches files whose relative path (from project root) matches the glob pattern (e.g., `path:src/**/*.py`, `path:"docs/api spec.md"`). Uses `pathlib` glob syntax. Quote patterns with spaces or special characters.
        *   `set:<set_name>`: Matches files belonging to the predefined `<set_name>`. Resolution uses the simple `+/-` rules stored for the set.
        *   `untagged`: Matches files with no tags.
        *   `all` or `*`: Matches all files in the manifest.
    *   **Operators (Case-Insensitive):**
        *   `AND` (or implicit juxtaposition): Logical conjunction (e.g., `python backend` is `python AND backend`).
        *   `OR`: Logical disjunction.
        *   `NOT`: Logical negation (applies to the term or group immediately following).
    *   **Grouping:**
        *   `( )`: Parentheses control the order of operations.
    *   **Precedence (Highest to Lowest):** `()`, `NOT`, `AND` (and implicit `AND`), `OR`.

## Installation

1.  **Prerequisites:** Python >= 3.7. Git recommended (`.gitignore` handling). Clipboard tool (`pbcopy`, `clip`, `xclip`, `xsel`) needed for `copy`. `pyparsing` library (`pip install pyparsing`).
2.  **Clone:** `git clone <your-repo-url> ctx-tool && cd ctx-tool`
3.  **Setup Env (Recommended):** `python3 -m venv .venv && source .venv/bin/activate`
4.  **Install Editable:** `pip install -e .` (Links the `ctx` command to your source code)
    *Or Install Normally:* `pip install .`

## More Practical Usage Scenarios

*(Assume `ctx` installed, in project directory, files added/tagged)*

**Scenario: Getting context for a specific feature ('auth')**
```bash
# Option 1: Assuming relevant files are tagged 'auth'
ctx show --scope "tag:auth"

# Option 2: Define a set (definition unchanged) and use it
ctx set define auth_feature --include='+auth'
ctx show --scope "set:auth_feature"
ctx copy --scope "set:auth_feature" # Copy to clipboard
```

**Scenario: Grabbing all UI components (tagged 'ui'), except legacy ones (tagged 'legacy')**
```bash
ctx copy --scope "tag:ui AND NOT tag:legacy"
# Or shorter:
ctx copy --scope "ui AND NOT legacy"
```

**Scenario: Just showing untagged files (like README, maybe config files not yet tagged)**
```bash
ctx show --scope "untagged"
# Or define a set for it and use the set
ctx set define untagged_files --include='+'
ctx show --scope "set:untagged_files"
```

**Scenario: Copying everything except tests**
```bash
ctx copy --scope "all AND NOT tag:test"
# Or define a reusable set
ctx set define all_but_tests --include='+*' --exclude='-test'
ctx copy --scope "set:all_but_tests"
```

**Scenario: Copying specific Python files and all markdown**
```bash
ctx copy --scope "(tag:python AND path:src/core/*) OR path:**/*.md"
```

**Scenario: Listing which files are in the 'backend_api' set**
```bash
# The set definition itself determines the files. Use set:name in the query.
ctx list files --scope "set:backend_api"
```

**Scenario: Listing all unique tags you've used**
```bash
ctx list tags # Unchanged
```

**Scenario: Managing your index (Manifest)**
```bash
# (Manifest commands are unchanged)
# Add all markdown files, tag 'docs'
ctx manifest add --pattern '**/*.md' --tags docs --no-ignore

# Add specific config files
ctx manifest add config/app.yaml config/secrets.prod --tags config production

# See all tracked files
ctx manifest list

# See only files tagged 'config'
ctx manifest list --tags config

# Remove a file you no longer need
ctx manifest remove config/secrets.prod

# Remove the 'production' tag from app.yaml
ctx manifest untag config/app.yaml --tags production
```

## Command Reference

*   `ctx manifest`
    *   `add [--tags TAG...] (--pattern P | <files...>) [--no-ignore]`
    *   `remove <files_or_patterns...>`
    *   `tag <files_or_patterns...> --tags TAG... [--no-ignore]`
    *   `untag <files_or_patterns...> --tags TAG...`
    *   `list [--tags TAG...] [--untagged]`
*   `ctx set`
    *   `define <name> [--include SPEC] [--exclude SPEC]`
    *   `remove <name>`
    *   `list`
*   `ctx list`
    *   `files --scope "QUERY"` (List files matching the query expression)
    *   `tags` (List all unique tags in the manifest)
*   `ctx show --scope "QUERY"` (Concatenate and display content for files matching the query)
*   `ctx copy --scope "QUERY"` (Copy content for files matching the query to clipboard)
*   `ctx clear` (DANGER: Wipes manifest & sets, prompts first)

*(Use `ctx <command> --help` for detailed arguments. See "How It Works" for QUERY syntax.)*

## Debugging

Set `CTX_DEBUG=1` for verbose output: `export CTX_DEBUG=1; ctx show --scope "set:backend_api"`

---
**Stateless Design Note:** `ctx show`, `ctx copy`, and `ctx list files` always require you to specify the target context via the `--scope` argument. The resulting files depend only on the query, the current manifest, and set definitions, ensuring predictable output based only on the command you run.
