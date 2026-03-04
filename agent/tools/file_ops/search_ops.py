"""File search operations using grep."""

import re
from fnmatch import fnmatch
from pathlib import Path

from pydantic import BaseModel, Field

from .utils import validate_path


class GrepInput(BaseModel):
    pattern: str = Field(description="The string or regex pattern to search for")
    directory: str = Field(default=".", description="Subdirectory to search in (relative to working_dir)")
    file_pattern: str = Field(default="*", description="Glob pattern to filter files (e.g., '*.py', '*.txt')")
    is_regex: bool = Field(default=False, description="If True, treat pattern as regex; otherwise as literal string")
    case_sensitive: bool = Field(default=True, description="If True, search is case-sensitive")
    max_results: int = Field(default=100, description="Maximum number of matches to return")
    context_lines: int = Field(default=0, description="Number of lines to show before and after each match")


def grep_search(
    working_dir: str,
    pattern: str,
    directory: str = ".",
    file_pattern: str = "*",
    is_regex: bool = False,
    case_sensitive: bool = True,
    max_results: int = 100,
    context_lines: int = 0,
) -> str:
    """
    Search for a string or regex pattern across multiple files.
    
    Args:
        working_dir: Base working directory
        pattern: The string or regex pattern to search for
        directory: Subdirectory to search in (relative to working_dir)
        file_pattern: Glob pattern to filter files (e.g., "*.py", "*.txt")
        is_regex: If True, treat pattern as regex; otherwise as literal string
        case_sensitive: If True, search is case-sensitive
        max_results: Maximum number of matches to return (default: 100)
        context_lines: Number of lines to show before and after each match (default: 0)
        
    Returns:
        Formatted search results with file names, line numbers, and matching lines
    """
    try:
        working_dir_path = Path(working_dir).resolve()
        working_dir_path.mkdir(parents=True, exist_ok=True)

        # Validate the directory path
        if directory == ".":
            target_dir = working_dir_path
        else:
            target_dir = validate_path(directory, working_dir)

        if not target_dir.exists():
            return f"Error: Directory '{directory}' does not exist in '{working_dir}'"

        if not target_dir.is_dir():
            return f"Error: '{directory}' is not a directory"

        # Compile regex pattern
        flags = 0 if case_sensitive else re.IGNORECASE
        try:
            if is_regex:
                regex = re.compile(pattern, flags)
            else:
                regex = re.compile(re.escape(pattern), flags)
        except re.error as e:
            return f"Error: Invalid regex pattern '{pattern}': {str(e)}"

        # Excluded directories and files
        exclude_dirs = {".git", "__pycache__", ".venv", "node_modules", ".egg-info"}
        exclude_patterns = ["*.pyc", "*.pyo", "*.exe", "*.dll", "*.so", "*.dylib"]

        results = []
        files_searched = 0
        files_matched = 0
        total_matches = 0

        def is_binary(file_path: Path) -> bool:
            """Check if a file is binary by reading first 8192 bytes."""
            try:
                with open(file_path, "rb") as f:
                    chunk = f.read(8192)
                    return b"\x00" in chunk
            except Exception:
                return True

        def should_exclude(path: Path) -> bool:
            """Check if path should be excluded."""
            for part in path.parts:
                if part in exclude_dirs:
                    return True
            for pat in exclude_patterns:
                if fnmatch(path.name, pat):
                    return True
            return False

        # Recursively search files
        for file_path in target_dir.rglob(file_pattern):
            if total_matches >= max_results:
                break

            if not file_path.is_file():
                continue

            if should_exclude(file_path):
                continue

            if is_binary(file_path):
                continue

            files_searched += 1
            file_has_match = False

            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()

                for line_num, line in enumerate(lines, start=1):
                    if total_matches >= max_results:
                        break

                    match = regex.search(line)
                    if match:
                        if not file_has_match:
                            file_has_match = True
                            files_matched += 1
                            rel_path = file_path.relative_to(working_dir_path)
                            results.append(f"\n📄 {rel_path}")

                        total_matches += 1

                        # Add context lines before
                        if context_lines > 0:
                            start = max(0, line_num - 1 - context_lines)
                            for ctx_num in range(start, line_num - 1):
                                ctx_line = lines[ctx_num].rstrip()
                                results.append(f"   {ctx_num + 1}: {ctx_line}")

                        # Add the matching line with highlight
                        line_content = line.rstrip()
                        results.append(f"  >{line_num}: {line_content}")

                        # Add context lines after
                        if context_lines > 0:
                            end = min(len(lines), line_num + context_lines)
                            for ctx_num in range(line_num, end):
                                ctx_line = lines[ctx_num].rstrip()
                                results.append(f"   {ctx_num + 1}: {ctx_line}")

            except Exception:
                continue

        # Build summary
        summary = [f"🔍 Search results for '{pattern}' in '{directory}'"]
        summary.append(f"   Pattern type: {'regex' if is_regex else 'literal'}")
        summary.append(f"   Case sensitive: {case_sensitive}")
        summary.append(f"   File pattern: {file_pattern}")
        summary.append(f"\n📊 Found {total_matches} matches in {files_matched} files ({files_searched} files searched)")

        if total_matches >= max_results:
            summary.append(f"⚠️ Results truncated at {max_results} matches")

        if results:
            return "\n".join(summary + results)
        else:
            return "\n".join(summary) + "\n\n❌ No matches found."

    except ValueError as e:
        return f"Error: {str(e)}"
    except Exception as e:
        return f"Error during grep search: {str(e)}"
