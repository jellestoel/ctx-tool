# ctx-tool: Stop Manually Copy-Pasting Code for Your LLM!

Ever find yourself digging through your project, copying snippets from different files just to ask an LLM a question about your code? It's tedious, error-prone, and you often miss crucial context.

**`ctx-tool` solves this.**

It helps you instantly gather the *right* code and context from your project using simple tags and reusable recipes ("sets"), ready to be pasted into your favorite LLM.

## The "Aha!" Moment - A Quick Example

**Problem:** You want to ask ChatGPT/Claude/etc. about your Python backend API, but *only* the API routes and related models, specifically excluding any test files.

**The Old Way:**
1. Find `api/routes/users.py`, copy content.
2. Find `api/routes/products.py`, copy content.
3. Find `models/user.py`, copy content.
4. Find `models/product.py`, copy content.
5. Find `utils/auth_helpers.py`, copy content.
6. Paste everything together... oops, forgot `schemas/product_schema.py`!
7. Go back, find it, copy, paste again.
8. Accidentally included some test code? LLM might get confused.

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
ctx set define backend_api --include='+api +model +schema +util' --exclude='-test'
```

*(Every time you need it)*
```bash
# 4. Instantly copy the relevant context!
ctx copy backend_api
# Ready to paste into your LLM!
```

**Result:** Faster, consistent, less error-prone context gathering. You define it once, use it forever.

## Why Use `ctx-tool`?

*   **Save Time:** No more manual searching and copying.
*   **Reduce Errors:** Consistently grab the right files, avoid missing context or including irrelevant code.
*   **Reusable Context:** Define common contexts (like "backend", "frontend", "feature-X") once and reuse them.
*   **`.gitignore` Aware:** Automatically skips ignored files by default when adding.
*   **LLM Friendly Output:** Formats the combined code clearly with start/end markers for each file.
*   **Simple & Stateless:** No complex state to manage. What you ask for is what you get.

## How It Works: Core Concepts

`ctx-tool` manages context using files within a `.ctx` directory in your project root:

1.  **Find Project Root:** Looks for `.git` or a `.ctx-root` file marker upwards from where you run it. Falls back to the current directory with a warning.
2.  **Manifest (`.ctx/manifest.tsv`):** An index of files you've told `ctx-tool` about. You add files using `ctx manifest add` (with paths or `--pattern`). Format: `path/relative/to/root@@@MANIFEST@@@tag1 tag2`
3.  **Tags:** Simple labels (like `backend`, `ui`, `feature-x`) you apply to files in the manifest using `ctx manifest tag` or during `add`.
4.  **Sets (`.ctx/context_sets.cfg`):** Named recipes defining which *tags* to include or exclude. You create them with `ctx set define`. Format: `set_name@@@SETS@@@inc_spec@@@SETS@@@exc_spec`
    *   **Include/Exclude Specs:** Rules like `+api` (include tag `api`), `+*` (include all), `+` (include untagged), `-tests` (exclude tag `tests`), `-*` (exclude all), `-` (exclude untagged). Default prefix is `+` if omitted (e.g., `api tests` means `+api +tests`).
5.  **Filters (`--include`/`--exclude`):** Ad-hoc include/exclude rules used directly with `ctx show` or `ctx copy` instead of a named set. **Important:** Specs starting with `-` (like `-tests` or `-*`) often need quoting (`--exclude='-tests'`) or the equals syntax (`--exclude=-tests`) in your shell.

## Installation

1.  **Prerequisites:** Python >= 3.7. Git recommended (`.gitignore` handling). Clipboard tool (`pbcopy`, `clip`, `xclip`, `xsel`) needed for `copy`.
2.  **Clone:** `git clone <your-repo-url> ctx-tool && cd ctx-tool`
3.  **Setup Env (Recommended):** `python3 -m venv .venv && source .venv/bin/activate`
4.  **Install Editable:** `pip install -e .` (Links the `ctx` command to your source code)
    *Or Install Normally:* `pip install .`

## More Practical Usage Scenarios

*(Assume `ctx` installed, in project directory, files added/tagged)*

**Scenario: Getting context for a specific feature ('auth')**
```bash
# (Assuming relevant files are tagged 'auth')
ctx set define auth_feature --include='+auth'
ctx show auth_feature # See it in terminal
ctx copy auth_feature # Copy to clipboard
```

**Scenario: Grabbing all UI components (tagged 'ui'), except legacy ones (tagged 'legacy')**
```bash
# Using ad-hoc filters:
ctx copy --include='+ui' --exclude='-legacy'
```

**Scenario: Just showing untagged files (like README, maybe config files not yet tagged)**
```bash
# Use the '+' include spec for untagged
ctx show --include='+'
# Or define a set for it
ctx set define untagged --include='+'
ctx show untagged
```

**Scenario: Copying everything except tests**
```bash
# Use '+*' to include all, '-tests' to exclude test tag
ctx copy --include='+*' --exclude='-tests'
# Or define a reusable set
ctx set define all_but_tests --include='+*' --exclude='-tests'
ctx copy all_but_tests
```

**Scenario: Listing which files are in the 'backend_api' set**
```bash
ctx list files backend_api
```

**Scenario: Listing all unique tags you've used**
```bash
ctx list tags
```

**Scenario: Managing your index (Manifest)**
```bash
# Add all markdown files, tag 'docs'
ctx manifest add --pattern '**/*.md' --tags docs --no-ignore # Include potentially gitignored md files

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
    *   `files (<set_name> | --include SPEC [--exclude SPEC])`
    *   `tags`
*   `ctx show (<set_name> | --include SPEC [--exclude SPEC])`
*   `ctx copy (<set_name> | --include SPEC [--exclude SPEC])`
*   `ctx clear` (DANGER: Wipes manifest & sets, prompts first)

*(Use `ctx <command> --help` for detailed arguments)*

## Debugging

Set `CTX_DEBUG=1` for verbose output: `export CTX_DEBUG=1; ctx show backend_api`

---
**Stateless Design Note:** `ctx show`, `ctx copy`, and `ctx list files` always require you to specify the target context (via a set name *or* `--include`/`--exclude` filters). There's no hidden "active" set, ensuring predictable output based only on the command you run.
```

