"""Directory listing and search operations."""

from fnmatch import fnmatch
from pathlib import Path

from pydantic import BaseModel, Field

from .utils import validate_path


class ListDirectoryInput(BaseModel):
    directory: str = Field(default=".", description="Subdirectory path relative to working directory")
    pattern: str = Field(default="*", description="Glob pattern to filter files")


class GlobInput(BaseModel):
    pattern: str = Field(description="Glob pattern to search for (e.g., '**/*.py')")
    directory: str = Field(default=".", description="Subdirectory path relative to working directory")


class TreeInput(BaseModel):
    directory: str = Field(default=".", description="Subdirectory path relative to working directory")
    max_depth: int = Field(default=3, description="Maximum depth to traverse")


class GrepInput(BaseModel):
    pattern: str = Field(description="The string or regex pattern to search for")
    directory: str = Field(default=".", description="Subdirectory to search in (relative to working_dir)")
    file_pattern: str = Field(default="*", description="Glob pattern to filter files (e.g., '*.py', '*.txt')")
    is_regex: bool = Field(default=False, description="If True, treat pattern as regex; otherwise as literal string")
    case_sensitive: bool = Field(default=True, description="If True, search is case-sensitive")
    max_results: int = Field(default=100, description="Maximum number of matches to return")
    context_lines: int = Field(default=0, description="Number of lines to show before and after each match")


def list_directory(
    working_dir: str,
    directory: str = ".",
    pattern: str = "*",
) -> str:
    """
    List files and directories within the working directory.
    
    Args:
        working_dir: Base working directory
        directory: Subdirectory path relative to working directory (default: "." for root)
        pattern: Glob pattern to filter files (default: "*" for all files)
        
    Returns:
        Formatted list of files and directories with sizes and types
    """
    try:
        working_dir_path = Path(working_dir).resolve()
        working_dir_path.mkdir(parents=True, exist_ok=True)

        # Validate the directory path
        if directory == ".":
            target_dir = working_dir_path
        else:
            target_dir = validate_path(directory, working_dir)

        # Check if directory exists
        if not target_dir.exists():
            return f"Error: Directory '{directory}' does not exist in '{working_dir}'"

        if not target_dir.is_dir():
            return f"Error: '{directory}' is not a directory"

        # Get all matching files
        matches = list(target_dir.glob(pattern))

        if not matches:
            return f"No files found matching pattern '{pattern}' in '{directory}'"

        # Sort: directories first, then files, both alphabetically
        matches.sort(key=lambda p: (not p.is_dir(), p.name.lower()))

        # Build the output
        result = [f"📁 Listing '{directory}' in '{working_dir}' (pattern: '{pattern}'):\n"]

        dirs_count = 0
        files_count = 0
        total_size = 0

        for item in matches:
            try:
                rel_path = item.relative_to(working_dir_path)

                if item.is_dir():
                    # Count items in directory
                    item_count = sum(1 for _ in item.iterdir())
                    result.append(f"  📂 {rel_path}/ ({item_count} items)")
                    dirs_count += 1
                else:
                    size = item.stat().st_size
                    total_size += size

                    # Format file size
                    if size < 1024:
                        size_str = f"{size} B"
                    elif size < 1024 * 1024:
                        size_str = f"{size / 1024:.1f} KB"
                    else:
                        size_str = f"{size / (1024 * 1024):.2f} MB"

                    result.append(f"  📄 {rel_path} ({size_str})")
                    files_count += 1
            except Exception as e:
                result.append(f"  ⚠️ {item.name} (error: {str(e)})")

        # Add summary
        result.append(f"\n📊 Total: {dirs_count} directories, {files_count} files")
        if total_size > 0:
            if total_size < 1024 * 1024:
                result.append(f"💾 Total size: {total_size / 1024:.1f} KB")
            else:
                result.append(f"💾 Total size: {total_size / (1024 * 1024):.2f} MB")

        return "\n".join(result)

    except ValueError as e:
        return f"Error: {str(e)}"
    except Exception as e:
        return f"Error listing files: {str(e)}"


def glob_files(
    working_dir: str,
    pattern: str,
    directory: str = ".",
) -> str:
    """
    Find files and directories matching a glob pattern.
    
    Args:
        working_dir: Base working directory
        pattern: Glob pattern to filter files (e.g., '**/*.py')
        directory: Subdirectory path relative to working directory (default: "." for root)
        
    Returns:
        Formatted list of matching files and directories
    """
    try:
        working_dir_path = Path(working_dir).resolve()
        working_dir_path.mkdir(parents=True, exist_ok=True)

        # Validate the directory path
        if directory == ".":
            target_dir = working_dir_path
        else:
            target_dir = validate_path(directory, working_dir)

        # Check if directory exists
        if not target_dir.exists():
            return f"Error: Directory '{directory}' does not exist in '{working_dir}'"

        if not target_dir.is_dir():
            return f"Error: '{directory}' is not a directory"

        # Get all matching items
        matches = list(target_dir.glob(pattern))

        if not matches:
            return f"No items found matching pattern '{pattern}' in '{directory}'"

        # Sort: directories first, then files, both alphabetically
        matches.sort(key=lambda p: (not p.is_dir(), p.name.lower()))

        # Build the output
        result = [f"🔍 Glob results for '{pattern}' in '{directory}':\n"]

        dirs_count = 0
        files_count = 0

        for item in matches:
            try:
                rel_path = item.relative_to(working_dir_path)

                if item.is_dir():
                    result.append(f"  📂 {rel_path}/")
                    dirs_count += 1
                else:
                    result.append(f"  📄 {rel_path}")
                    files_count += 1
            except Exception as e:
                result.append(f"  ⚠️ {item.name} (error: {str(e)})")

        # Add summary
        result.append(f"\n📊 Total: {dirs_count} directories, {files_count} files matched")

        return "\n".join(result)

    except ValueError as e:
        return f"Error: {str(e)}"
    except Exception as e:
        return f"Error during glob search: {str(e)}"


def get_tree_structure(working_dir: str, directory: str = ".", max_depth: int = 3) -> str:
    """
    Get the directory tree structure starting from a directory within working_dir.
    
    Args:
        working_dir: Base working directory
        directory: Subdirectory path relative to working directory (default: "." for root)
        max_depth: Maximum depth to traverse (default: 3)
        
    Returns:
        Directory tree structure as a string
    """
    try:
        working_dir_path = Path(working_dir).resolve()
        working_dir_path.mkdir(parents=True, exist_ok=True)

        # Validate the directory path
        if directory == ".":
            target_path = working_dir_path
        else:
            target_path = validate_path(directory, working_dir)

        if not target_path.exists():
            return f"Error: Directory '{directory}' does not exist in '{working_dir}'"

        if not target_path.is_dir():
            return f"Error: '{directory}' is not a directory"

        exclude = [
            "*.pyc",
            ".git",
            "__pycache__",
            "*.egg-info",
            ".venv",
            "node_modules",
        ]

        lines = []

        def is_excluded(entry: Path) -> bool:
            try:
                rel = str(entry.relative_to(target_path)).replace("\\", "/")
            except Exception:
                rel = entry.name

            for pat in exclude:
                if fnmatch(entry.name, pat) or fnmatch(rel, pat):
                    return True
            return False

        def walk(p: Path, current_prefix: str, depth: int = 0):
            if max_depth is not None and depth >= max_depth:
                return

            try:
                entries = sorted(
                    p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())
                )
            except PermissionError:
                return

            entries = [e for e in entries if not is_excluded(e)]

            for index, entry in enumerate(entries):
                is_last = index == len(entries) - 1
                connector = "└── " if is_last else "├── "

                extension = "    " if is_last else "│   "

                name = f"{entry.name}/" if entry.is_dir() else entry.name
                lines.append(f"{current_prefix}{connector}{name}")

                if entry.is_dir():
                    walk(entry, current_prefix + extension, depth + 1)

        if not is_excluded(target_path):
            root_name = (
                f"{target_path.name}/" if target_path.is_dir() else target_path.name
            )
            lines.append(f"{root_name}")
            if target_path.is_dir():
                walk(target_path, "", 0)

        return "\n".join(lines)

    except ValueError as e:
        return f"Error: {str(e)}"
    except Exception as e:
        return f"Error getting tree structure: {str(e)}"
