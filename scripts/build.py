import os
import shutil
import sys
import zipapp
from pathlib import Path
import site

def build():
    # 1. Setup Paths
    project_root = Path(__file__).parent.parent.resolve()
    src_dir = project_root / "src" / "ctx"
    build_dir = project_root / "build"
    dist_dir = project_root / "dist"
    
    print(f"Building ctx from {project_root}...")

    # 2. Clean/Create Directories
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir()
    
    if not dist_dir.exists():
        dist_dir.mkdir()

    # 3. Copy Application Code
    print("Copying application code...")
    shutil.copytree(src_dir, build_dir / "ctx")

    # 4. Vendor Dependencies (pyparsing)
    print("Vendoring dependencies...")
    try:
        import pyparsing
        pyparsing_path = Path(pyparsing.__file__).parent
        shutil.copytree(pyparsing_path, build_dir / "pyparsing")
        print(f"  - pyparsing copied from {pyparsing_path}")
    except ImportError:
        print("Error: pyparsing not found. Please install dependencies first.")
        sys.exit(1)

    # 5. Create Entry Point
    print("Creating entry point...")
    (build_dir / "__main__.py").write_text(
        "from ctx.main import main_func\n"
        "if __name__ == '__main__':\n"
        "    main_func()\n"
    )

    # 6. Create Zipapp
    output_file = dist_dir / "ctx"
    print(f"Creating zipapp at {output_file}...")
    
    # The shebang requested by the user
    interpreter = "/usr/bin/env -S uv run --script"
    
    zipapp.create_archive(
        source=build_dir,
        target=output_file,
        interpreter=interpreter,
        compressed=True
    )

    print("Build complete!")
    print(f"Executable created at: {output_file}")
    print("Try running it: ./dist/ctx --help")

if __name__ == "__main__":
    build()
