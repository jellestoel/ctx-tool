# ctx-tool: Context Management for LLMs

`ctx` helps you manage and build context for Large Language Models (LLMs) by tracking project files and their associated tags. You can define named context sets or use powerful query expressions to select exactly which files should be included in the context buffer, which can then be easily shown or copied to the clipboard.

## Installation

(Assuming standard Python package setup)

```bash
# For editable install (recommended for development)
pip install -e .

# Or for a regular install
pip install .
```

## Core Concepts

*   **Project Root:** `ctx` operates within a project. It identifies the root by searching upwards from the current directory for a `.git` directory or a `.ctx-root` marker file. If neither is found, it defaults to using the current working directory.
*   **Context Directory (`.ctx`):** All configuration and metadata for `ctx` are stored within a `.ctx` subdirectory inside the identified project root (or current directory if no root is found).
*   **Manifest (`.ctx/manifest.tsv`):** This file lists all the files tracked by `ctx`. Each line typically contains a file path (relative to the project root, if possible) and its associated tags, separated by `@@@MANIFEST@@@`. Files can be added explicitly or via glob patterns.
    ```
    src/main.py@@@MANIFEST@@@python core backend
    src/utils.py@@@MANIFEST@@@python utils
    README.md
    /abs/path/outside/project.cfg@@@MANIFEST@@@config external
    ```
*   **Context Sets (`.ctx/context_sets.cfg`):** This file defines named context sets using include/exclude rules based on tags or wildcards. Each line defines a set: `set_name@@@SETS@@@include_spec@@@SETS@@@exclude_spec`.
    *   **Include/Exclude Specs:**
        *   `+ tag1 tag2`: Include files matching *any* of these tags.
        *   `- tag1 tag2`: Exclude files matching *any* of these tags.
        *   `+`: Include only files with *no* tags (untagged).
        *   `-`: Exclude only files with *no* tags (untagged).
        *   `+*`: Include *all* tracked files.
        *   `-*`: Exclude *all* tracked files (results in an empty set).
        *   If a spec starts with neither `+` nor `-`, `+` is assumed. Tags within a spec are always sorted alphabetically in the canonical form stored in the file.
    *   **Default Sets:**
        *   `_all_`: Defined as `+*` (includes everything).
        *   `_none_`: Defined as `-*` (includes nothing).
    ```
    backend@@@SETS@@@+ backend core@@@SETS@@@- tests db
    frontend@@@SETS@@@+ css js ui@@@SETS@@@
    all_but_tests@@@SETS@@@+*@@@SETS@@@- tests
    _all_@@@SETS@@@+*@@@SETS@@@
    _none_@@@SETS@@@@@@SETS@@@- *
    ```

## Query Language (`scope`)

The `show`, `copy`, and `list files` commands use a powerful scope query language to select files from the manifest.

**Operators (Case-Insensitive):**

*   `AND`: Logical AND. **Required** for combining terms implicitly joined by AND previously.
*   `OR`: Logical OR.
*   `NOT`: Logical NOT (prefix operator).
*   `()`: Parentheses for grouping expressions.

**Operator Precedence:** `NOT` > `AND` > `OR`.

**Terminal Expressions:**

*   `tag:<tag_name>` or `t:<tag_name>`: Matches files having the specified tag.
*   `<tag_name>` (Bare word): If a word isn't a keyword or part of another expression, it's treated as `tag:<tag_name>`.
*   `path:<glob_pattern>` or `p:<glob_pattern>`: Matches files whose path *relative to the project root* matches the given pattern.
    *   Uses `fnmatch`-style globbing (supports `*`, `?`, `[]`).
    *   Use quotes (`"..."`) around the pattern if it contains spaces: `path:"tests/data sets/*.csv"`.
    *   `**` is intended for recursive directory matching (e.g., `path:src/**/*.py`). *(Note: Verify behavior, as some complex glob patterns might have limitations)*.
*   `set:<set_name>` or `s:<set_name>`: Matches files belonging to the pre-defined named context set.
*   `untagged` or `is`: Matches files that have *no* tags assigned in the manifest.
*   `all` or `*`: Matches *all* files currently tracked in the manifest.

**Case Sensitivity:**

*   Operators (`AND`, `OR`, `NOT`) and Keywords (`tag`, `path`, `set`, `untagged`, `all`, `is`, `t`, `p`, `s`) are **case-insensitive**.
*   Tag names, set names, and path patterns are generally **case-sensitive** (path sensitivity may depend on your operating system).

**Examples:**

```bash
# Show all files tagged 'python' in the 'src' directory
ctx show "tag:python AND path:src/*"

# Copy all python files EXCEPT those tagged 'test'
ctx copy "python AND NOT test"

# List all files tagged 'frontend' OR 'css'
ctx list files --scope "frontend OR css"

# Show files from the 'backend' set OR untagged files
ctx show "set:backend OR untagged"

# Show files matching a specific path pattern
ctx show 'path:src/utils/*.py'

# Show python files that are NOT in the 'legacy' set
ctx show "python AND NOT set:legacy"

# Show files tagged 'core' OR 'db', but only if also tagged 'python'
ctx show "(core OR db) AND python"

# List all non-python files
ctx list files --scope "NOT python"

# List files that are untagged (using alias)
ctx list files --scope "is"
```

## Commands

### `manifest`

Manage the list of tracked files and their tags.

*   **`add [options] (files... | --pattern PATTERN)`**
    *   Adds files/directories or files matching a glob pattern to the manifest.
    *   Recurses into directories.
    *   Skips gitignored files by default.
    *   `--tags | -t 'T1 T2...'`: Apply space-separated tags.
    *   `--pattern | -p 'GLOB'`: Use a glob pattern (relative to CWD) instead of specific files.
    *   `--no-ignore`: Include files even if gitignored.
    ```bash
    ctx manifest add src/ tests/ --tags 'python' # Add dirs with tag
    ctx manifest add README.md Dockerfile
    ctx manifest add --pattern 'data/**/*.csv' --tags 'csv data'
    ctx manifest add specific/file.txt --no-ignore
    ```

*   **`remove | rm files_or_patterns...`**
    *   Removes files or pattern matches from the manifest.
    ```bash
    ctx manifest rm src/old_feature.py '**/temp.*'
    ```

*   **`tag [options] files_or_patterns... --tags TAGS_TO_ADD`**
    *   Adds tags to existing files in the manifest matched by path or pattern.
    *   `--tags | -t TAG1 TAG2...`: (Required) Tags to add.
    *   `--no-ignore`: Tag matching files even if gitignored (they must still be in the manifest).
    ```bash
    ctx manifest tag src/main.py --tags 'critical entrypoint'
    ctx manifest tag '**/*.js' --tags 'javascript'
    ```

*   **`untag files_or_patterns... --tags TAGS_TO_REMOVE`**
    *   Removes tags from existing files in the manifest matched by path or pattern.
    *   `--tags | -t TAG1 TAG2...`: (Required) Tags to remove.
    ```bash
    ctx manifest untag src/main.py --tags 'critical'
    ```

*   **`list | ls [options]`**
    *   Lists files in the manifest, optionally filtered.
    *   `--tags 'T1 T2...'`: Show only files matching ALL specified tags.
    *   `--untagged`: Show only files with no tags.
    ```bash
    ctx manifest ls
    ctx manifest ls --tags 'python backend'
    ctx manifest ls --untagged
    ```

### `set`

Manage named context set definitions.

*   **`define <name> [--include SPEC] [--exclude SPEC]`**
    *   Define or update a named set using include/exclude specifications (see Core Concepts).
    ```bash
    ctx set define backend --include '+ backend core' --exclude '- tests'
    ctx set define frontend --include 'js css' # Defaults to '+'
    ctx set define all_code --include '+*' --exclude '- docs assets'
    ```

*   **`remove | rm <name>`**
    *   Removes a named context set definition. Cannot remove `_all_` or `_none_`.
    ```bash
    ctx set rm old_set
    ```

*   **`list | ls`**
    *   Lists all defined context sets and their canonical rules.

### `list`

List various items managed by `ctx`.

*   **`files --scope "QUERY"`**
    *   Lists files matching the specified scope query expression.
    *   `--scope | -s "QUERY"`: (Required) The query string.
    ```bash
    ctx list files --scope "tag:python AND NOT path:tests/*"
    ctx list files --scope "set:frontend OR path:*.html"
    ```

*   **`tags`**
    *   Lists all unique tags used across all files in the manifest.

### Context Retrieval

*   **`show | view | cat "QUERY"`**
    *   Concatenates and prints the content of files matching the scope query to standard output.
    *   Includes start/end markers for each file.
    ```bash
    ctx show "python AND core" > context.txt
    ctx show "set:api" | llm --system "Review this API code" -
    ```

*   **`copy | pbcopy | clip "QUERY"`**
    *   Builds the context buffer for files matching the scope query and copies it to the system clipboard.
    ```bash
    ctx copy "set:frontend AND path:**/*.js"
    # (Paste into LLM chat)
    ```

### `clear`

*   **`clear | clean | reset`**
    *   **USE WITH CAUTION!** Wipes the manifest (`manifest.tsv`) and set definitions (`context_sets.cfg`), prompting for confirmation first. Recreates default sets (`_all_`, `_none_`).

## Debugging

Set the `CTX_DEBUG=1` environment variable before running `ctx` to enable verbose debug output on stderr.

```bash
CTX_DEBUG=1 ctx manifest add src/ --tags python
```

## Raw Mode

Operate directly on files and glob patterns, ignoring the manifest and query language. Useful for quick ad-hoc contexts.

- `ctx raw show [--prompt|-p TEXT] [--exclude|-x PATTERN...] [files_or_patterns...]`
  - Show concatenated content for file paths or glob patterns (defaults to `**/*`).
  - Optionally prefix with a prompt using `--prompt/-p`.
  - Optionally exclude glob pattern(s) with `--exclude/-x` (can be passed multiple times), e.g. `--exclude "**/node_modules/**" --exclude "*.log"`.
  - Example: `ctx raw show -p "You are an expert reviewer" --exclude "**/node_modules/**" 'src/**/*.py' README.md`

- `ctx raw copy [--prompt|-p TEXT] [--exclude|-x PATTERN...] [files_or_patterns...]`
  - Copy concatenated content for file paths or glob patterns to clipboard.
  - Optionally prefix with a prompt using `--prompt/-p`.
  - Optionally exclude glob pattern(s) with `--exclude/-x` (can be passed multiple times).

- `ctx raw prompt [--prompt|-p TEXT] [--exclude|-x PATTERN...] [--multiline] [files_or_patterns...]`
  - Alias of `raw show` with prompt behavior; if `--prompt` is omitted, it will ask interactively or read from stdin. Useful for ad-hoc prompting.
