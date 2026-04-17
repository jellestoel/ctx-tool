# ctx: The Developer's Context Tool

**Stop manually copy-pasting files into LLMs.**

`ctx` is a CLI tool designed to aggregate your code into a clipboard-ready format for AI context. It seamlessly blends **filesystem operations** (files, globs, directories) with a **persistent knowledge base** (tags, sets), allowing you to select exactly what you need with a single command.

## Why?
- **Unified Interface:** Mix files, globs, and semantic tags in one command.
- **Smart Recursion:** Pass a directory, get all its files.
- **Persistent Context:** Tag files once ("auth", "db", "core") and recall them forever.
- **Query Language:** Use boolean logic (`AND`, `OR`, `NOT`) to craft precise contexts.
- **Clipboard Ready:** Formats code with file paths and delimiters optimized for LLMs.

## Installation

### Option 1: Binary (Recommended)
The easiest way to get started. Downloads the standalone executable to `~/.local/bin` (ensure this is in your `$PATH`).

```bash
# Download and install (Replace 'yourusername' with your actual GitHub username)
curl -Ls https://github.com/yourusername/ctx-tool/releases/latest/download/ctx -o ~/.local/bin/ctx && chmod +x ~/.local/bin/ctx
```

### Option 2: Python Tools (Best for Devs)
If you use Python, `uv` or `pipx` are the standard ways to install global CLIs. They handle `$PATH` and updates automatically.

```bash
# Using uv (Recommended)
uv tool install git+https://github.com/yourusername/ctx-tool

# Using pipx
pipx install git+https://github.com/yourusername/ctx-tool
```

### Option 3: Build from Source
If you want to build the standalone executable yourself:

```bash
# Clone the repository
git clone https://github.com/yourusername/ctx-tool && cd ctx-tool

# Install dependencies (needed for vendoring into zipapp)
pip install pyparsing

# Build the standalone zipapp
python scripts/build.py

# Copy to your PATH
cp dist/ctx ~/.local/bin/
```

## Usage

### 1. The "I just need these files" Mode
Directly select files, directories, or globs.

```bash
# Copy specific files
ctx copy src/main.py README.md

# Copy entire directory (Recursive)
ctx copy src/

# Copy using globs
ctx copy src/**/*.py
```

### 2. The "Hybrid" Mode
Mix filesystem paths with semantic tags.

```bash
# Copy 'main.py' AND everything tagged 'auth'
ctx copy src/main.py tag:auth
```

### 3. The "Query" Mode
Use the **Scope Query Language** for complex selections.

```bash
# All python files, but exclude tests
ctx copy "python AND NOT tests"

# Everything in src/ except the legacy module
ctx copy "path:src/**/* AND NOT path:src/legacy/*"
```

### 4. Prompting
Wrap your context with a custom prompt message.

```bash
# Inline prompt with -m flag
ctx prompt src/main.py -m "Refactor this code to be more modular"

# Interactive prompt (will ask for input)
ctx prompt src/auth/*.py

# Pipe prompt from another command
echo "Explain this code" | ctx prompt src/main.py
```

### 5. Templating
Use `@include` directives in a file to dynamically construct context.

**template.md:**
```markdown
Here is the database schema:
@src/models.py

And the API routes:
@src/routes.py

Only the auth function:
@src/auth.py#L10-L25
```

```bash
# Expand the template
ctx expand template.md

# Expand and copy to clipboard
ctx expand template.md -c

# Expand and write to file
ctx expand template.md -o output.md

# Include files outside project root
ctx expand template.md --allow-outside

# Strip START/END markers from output
ctx expand template.md --no-markers

# Execute git diff commands in template
ctx expand template.md --run-diff
```

## Core Concepts

### Manifest & Tags
`ctx` maintains a lightweight manifest (`.ctx/manifest.json`) to track files and tags.

```bash
# Track files with tags
ctx manifest add src/auth --tags auth security

# Add tags to existing files
ctx manifest tag src/db.py -t db
```

### Sets
Define named groups of files for repeated use.

```bash
# Define a set 'backend' that includes 'python' tag but excludes 'tests'
ctx set define backend --include "tag:python" --exclude "tag:tests"

# Use it later
ctx copy set:backend
```

## Command Reference

### Main Commands
- **`ctx copy <inputs...>`** (alias: `cp`, `clip`)
  Resolves inputs and copies formatted context to the clipboard.
  
- **`ctx show <inputs...>`** (alias: `cat`, `view`)
  Resolves inputs and prints formatted context to stdout.

- **`ctx prompt <inputs...> -m "message"`** (alias: `p`)
  Wraps the context with a user prompt.
  
  *Options:*
  - `--exclude <glob>`: Globally exclude patterns (e.g., `ctx copy src/ --exclude "*.test.js"`).

### Management Commands
- **`ctx manifest add <files> -t <tags>`**: Add files to tracking.
- **`ctx manifest tag <files> -t <tags>`**: Add tags to tracked files.
- **`ctx manifest untag <files> -t <tags>`**: Remove tags.
- **`ctx manifest remove <files>`**: Stop tracking files.
- **`ctx manifest list`**: List tracked files.
- **`ctx set define <name>`**: Create a named set.
- **`ctx set list`**: List defined sets.

### Utilities
- **`ctx expand [file]`**: Process a template file, expanding `@` include directives.

  *Options:*
  - `-o, --output <file>`: Write expanded output to file.
  - `-c, --copy`: Copy expanded output to clipboard.
  - `--run-diff`: Execute `git diff` commands found in template.
  - `--no-markers`: Omit START/END markers around included content.
  - `--allow-outside`: Allow including files outside project root.

## Query Language Reference

| Term | Description | Example |
| :--- | :--- | :--- |
| `tag:<name>` | Matches files with the given tag. | `tag:auth` |
| `<name>` | Shorthand for `tag:<name>`. | `auth` |
| `path:<pattern>` | Matches file paths (glob). | `path:src/*.py` |
| `set:<name>` | Expands to the files in a named set. | `set:core` |
| `AND` | Intersection of results. | `python AND backend` |
| `OR` | Union of results. | `auth OR security` |
| `NOT` | Exclusion. | `NOT tests` |
| `(...)` | Grouping for precedence. | `(auth OR db) AND NOT tests` |

## Configuration
`ctx` stores its state in a `.ctx/` directory at your project root:
- `manifest.json`: Stores file tracking and tags.
- `sets.json`: Stores set definitions.
- `temp_buffer.txt`: Temporary storage for last context.

---
*Built for developers who want to stay in the flow.*
