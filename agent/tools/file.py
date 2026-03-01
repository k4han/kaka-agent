import re
from fnmatch import fnmatch
from pathlib import Path
from typing import List, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field


def _validate_path(file_path: str, working_dir: str) -> Path:
    """
    Validate that the file path is within the working directory.
    Returns the absolute path if valid, raises ValueError otherwise.
    """
    # Create working directory if it doesn't exist
    working_dir_path = Path(working_dir).resolve()
    working_dir_path.mkdir(parents=True, exist_ok=True)

    # Resolve the file path
    target_path = (working_dir_path / file_path).resolve()

    # Check if the resolved path is within working directory
    try:
        target_path.relative_to(working_dir_path)
    except ValueError:
        raise ValueError(
            f"Access denied: '{file_path}' is outside the working directory '{working_dir}'. "
            f"Only files within '{working_dir}' are allowed."
        )

    return target_path


# ===================== Pydantic Input Schemas =====================

class ReadFileInput(BaseModel):
    file_path: str = Field(description="Path to the file relative to the working directory")
    start_line: int = Field(default=1, description="Starting line number to read from (1-based indexing)")
    end_line: Optional[int] = Field(default=None, description="Ending line number to read to, inclusive (None for end of file)")


class WriteFileInput(BaseModel):
    file_path: str = Field(description="Path to the file relative to the working directory")
    content: str = Field(description="Content to write to the file")


class PatchFileInput(BaseModel):
    file_path: str = Field(description="Path to the file relative to the working directory")
    line_start: int = Field(description="Starting line number (1-based)")
    line_end: int = Field(description="Ending line number (inclusive, 1-based)")
    new_code: str = Field(description="New code to insert in place of the specified lines")


class EditInput(BaseModel):
    file_path: str = Field(description="Path to the file relative to the working directory")
    target_content: str = Field(description="Exact content to find and replace. Must match exactly including whitespace.")
    replacement_content: str = Field(description="New content to replace the target with")
    allow_multiple: bool = Field(default=False, description="If True, replace all occurrences. If False, error if multiple matches found.")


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


# ===================== FileToolkit Class =====================

class FileToolkit:
    """
    Toolkit for file management with a fixed working directory.
    
    Provides tools for:
    - Reading and writing files
    - Editing files
    - Listing directory contents
    - Getting directory tree structure
    - Searching files with grep
    
    Usage:
        toolkit = FileToolkit(working_dir="/path/to/project")
        tools = toolkit.get_tools()
    """

    def __init__(self, working_dir: str):
        """
        Initialize FileToolkit with working directory.
        
        Args:
            working_dir: Default working directory for all file operations
        """
        self.working_dir = working_dir

    def _read_file(
        self,
        file_path: str,
        start_line: int = 1,
        end_line: Optional[int] = None,
    ) -> str:
        """
        Read the contents of a file within the working directory.
        
        Args:
            file_path: Path to the file relative to the working directory
            start_line: Starting line number to read from (default: 1, 1-based indexing)
            end_line: Ending line number to read to, inclusive (default: None for end of file)
            
        Returns:
            File contents from start_line to end_line
        """
        try:
            target_path = _validate_path(file_path, self.working_dir)

            # Check if file exists
            if not target_path.exists():
                return f"Error: File '{file_path}' does not exist in '{self.working_dir}'"

            if not target_path.is_file():
                return f"Error: '{file_path}' is not a file"

            # Validate start_line
            if start_line < 1:
                return f"Error: start_line must be positive (got {start_line})"

            # Validate end_line
            if end_line is not None and end_line < 1:
                return f"Error: end_line must be positive or None (got {end_line})"

            if end_line is not None and end_line < start_line:
                return f"Error: end_line ({end_line}) must be >= start_line ({start_line})"

            # Read all lines from the file
            with open(target_path, "r", encoding="utf-8") as file:
                lines = file.readlines()

            total_lines = len(lines)

            # Check if start_line is beyond file length
            if start_line > total_lines:
                return f"⚠️ WARNING: start_line ({start_line}) is beyond file length ({total_lines} lines). No content to read."

            # Determine actual end_line
            actual_end_line = end_line if end_line is not None else total_lines

            # Adjust end_line if it exceeds total lines
            if actual_end_line > total_lines:
                actual_end_line = total_lines

            # Extract the requested lines (convert to 0-based indexing)
            selected_lines = lines[start_line - 1 : actual_end_line]
            content = "".join(selected_lines)

            # Build response with metadata
            lines_read = len(selected_lines)

            if end_line and actual_end_line < total_lines:
                return (
                    f"📄 Read lines {start_line}-{actual_end_line} from '{file_path}' ({lines_read} lines)\n"
                    f"Total lines: {total_lines} | Remaining: {total_lines - actual_end_line} lines\n\n"
                    f"{content}"
                )
            else:
                return content

        except ValueError as e:
            return f"Error: {str(e)}"
        except UnicodeDecodeError:
            return (
                f"Error: '{file_path}' appears to be a binary file and cannot be read as text"
            )
        except Exception as e:
            return f"Error reading file: {str(e)}"

    def _write_file(self, file_path: str, content: str) -> str:
        """
        Write content to a file within the working directory.
        Creates parent directories if they don't exist.
        
        Args:
            file_path: Path to the file relative to the working directory
            content: Content to write to the file
            
        Returns:
            Success message or error message
        """
        try:
            target_path = _validate_path(file_path, self.working_dir)

            # Create parent directories if they don't exist
            target_path.parent.mkdir(parents=True, exist_ok=True)

            # Write the file
            with open(target_path, "w", encoding="utf-8") as file:
                file.write(content)

            file_size = target_path.stat().st_size
            return f"✓ Content written to '{file_path}' ({file_size:,} bytes) in '{self.working_dir}'"

        except ValueError as e:
            return f"Error: {str(e)}"
        except Exception as e:
            return f"Error writing file: {str(e)}"

    def _patch_file(
        self,
        file_path: str,
        line_start: int,
        line_end: int,
        new_code: str,
    ) -> str:
        """
        Patch a file by replacing lines from line_start to line_end with new_code.
        
        Args:
            file_path: Path to the file relative to the working directory
            line_start: Starting line number (1-based)
            line_end: Ending line number (inclusive, 1-based)
            new_code: New code to insert in place of the specified lines
            
        Returns:
            Success message or error message
        """
        try:
            target_path = _validate_path(file_path, self.working_dir)

            # Check if file exists
            if not target_path.exists():
                return f"Error: File '{file_path}' does not exist in '{self.working_dir}'"

            if not target_path.is_file():
                return f"Error: '{file_path}' is not a file"

            # Read with newline="" to preserve original line endings
            with open(target_path, "r", encoding="utf-8", newline="") as file:
                lines = file.readlines()

            # Validate line numbers
            total_lines = len(lines)
            if line_start < 1 or line_end > total_lines or line_start > line_end:
                return (
                    f"Error: Invalid line range ({line_start}-{line_end}) for file with "
                    f"{total_lines} lines"
                )

            # Replace specified lines
            new_code_lines = new_code.splitlines(keepends=True)
            updated_lines = lines[: line_start - 1] + new_code_lines + lines[line_end:]

            # Write back to file
            with open(target_path, "w", encoding="utf-8") as file:
                file.writelines(updated_lines)

            return (
                f"✓ Patched '{file_path}': replaced lines {line_start}-{line_end} "
                f"with {len(new_code_lines)} new lines"
            )

        except ValueError as e:
            return f"Error: {str(e)}"
        except Exception as e:
            return f"Error patching file: {str(e)}"

    def _edit(
        self,
        file_path: str,
        target_content: str,
        replacement_content: str,
        allow_multiple: bool = False,
    ) -> str:
        """
        Edit a file by finding and replacing exact content.
        More robust than patch_file as it uses content matching instead of line numbers.
        
        Args:
            file_path: Path to the file relative to the working directory
            target_content: Exact content to find and replace (must match exactly)
            replacement_content: New content to replace the target with
            allow_multiple: If True, replace all occurrences. If False, error if multiple found.
            
        Returns:
            Success message or error message
        """
        try:
            target_path = _validate_path(file_path, self.working_dir)

            # Check if file exists
            if not target_path.exists():
                return f"Error: File '{file_path}' does not exist in '{self.working_dir}'"

            if not target_path.is_file():
                return f"Error: '{file_path}' is not a file"

            # Read file content
            with open(target_path, "r", encoding="utf-8") as file:
                content = file.read()

            # Count occurrences
            occurrences = content.count(target_content)

            if occurrences == 0:
                # Try to provide helpful context
                lines = content.split('\n')
                target_first_line = target_content.split('\n')[0].strip()

                # Search for similar content
                similar_lines = []
                for i, line in enumerate(lines, 1):
                    if target_first_line[:30] in line or line.strip()[:30] in target_first_line:
                        similar_lines.append(f"  Line {i}: {line.strip()[:80]}")

                msg = f"Error: Target content not found in '{file_path}'."
                if similar_lines:
                    msg += "\n\nPossible similar lines:\n" + "\n".join(similar_lines[:5])
                msg += f"\n\nTarget content (first 100 chars): {repr(target_content[:100])}"
                return msg

            if occurrences > 1 and not allow_multiple:
                # Find line numbers of occurrences for helpful error
                lines = content.split('\n')
                occurrence_lines = []
                search_pos = 0
                for _ in range(min(occurrences, 5)):
                    pos = content.find(target_content, search_pos)
                    if pos == -1:
                        break
                    line_num = content[:pos].count('\n') + 1
                    occurrence_lines.append(str(line_num))
                    search_pos = pos + 1

                return (
                    f"Error: Found {occurrences} occurrences of target content in '{file_path}'.\n"
                    f"Occurrences at lines: {', '.join(occurrence_lines)}{'...' if occurrences > 5 else ''}\n"
                    f"Set allow_multiple=True to replace all, or make target_content more specific."
                )

            # Perform replacement
            new_content = content.replace(target_content, replacement_content)

            # Write back to file
            with open(target_path, "w", encoding="utf-8") as file:
                file.write(new_content)

            # Calculate stats
            target_lines = target_content.count('\n') + 1
            replacement_lines = replacement_content.count('\n') + 1

            if occurrences == 1:
                return (
                    f"✓ Edited '{file_path}': replaced {target_lines} lines with {replacement_lines} lines"
                )
            else:
                return (
                    f"✓ Edited '{file_path}': replaced {occurrences} occurrences "
                    f"({target_lines} → {replacement_lines} lines each)"
                )

        except ValueError as e:
            return f"Error: {str(e)}"
        except Exception as e:
            return f"Error editing file: {str(e)}"

    def _ls(
        self,
        directory: str = ".",
        pattern: str = "*",
    ) -> str:
        """
        List files and directories within the working directory.
        
        Args:
            directory: Subdirectory path relative to working directory (default: "." for root)
            pattern: Glob pattern to filter files (default: "*" for all files)
            
        Returns:
            Formatted list of files and directories with sizes and types
        """
        try:
            working_dir_path = Path(self.working_dir).resolve()
            working_dir_path.mkdir(parents=True, exist_ok=True)

            # Validate the directory path
            if directory == ".":
                target_dir = working_dir_path
            else:
                target_dir = _validate_path(directory, self.working_dir)

            # Check if directory exists
            if not target_dir.exists():
                return f"Error: Directory '{directory}' does not exist in '{self.working_dir}'"

            if not target_dir.is_dir():
                return f"Error: '{directory}' is not a directory"

            # Get all matching files
            matches = list(target_dir.glob(pattern))

            if not matches:
                return f"No files found matching pattern '{pattern}' in '{directory}'"

            # Sort: directories first, then files, both alphabetically
            matches.sort(key=lambda p: (not p.is_dir(), p.name.lower()))

            # Build the output
            result = [f"📁 Listing '{directory}' in '{self.working_dir}' (pattern: '{pattern}'):\n"]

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

    def _glob(
        self,
        pattern: str,
        directory: str = ".",
    ) -> str:
        """
        Find files and directories matching a glob pattern.
        
        Args:
            pattern: Glob pattern to filter files (e.g., '**/*.py')
            directory: Subdirectory path relative to working directory (default: "." for root)
            
        Returns:
            Formatted list of matching files and directories
        """
        try:
            working_dir_path = Path(self.working_dir).resolve()
            working_dir_path.mkdir(parents=True, exist_ok=True)

            # Validate the directory path
            if directory == ".":
                target_dir = working_dir_path
            else:
                target_dir = _validate_path(directory, self.working_dir)

            # Check if directory exists
            if not target_dir.exists():
                return f"Error: Directory '{directory}' does not exist in '{self.working_dir}'"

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

    def _get_tree_structure(self, directory: str = ".", max_depth: int = 3) -> str:
        """
        Get the directory tree structure starting from a directory within working_dir.
        
        Args:
            directory: Subdirectory path relative to working directory (default: "." for root)
            max_depth: Maximum depth to traverse (default: 3)
            
        Returns:
            Directory tree structure as a string
        """
        try:
            working_dir_path = Path(self.working_dir).resolve()
            working_dir_path.mkdir(parents=True, exist_ok=True)

            # Validate the directory path
            if directory == ".":
                target_path = working_dir_path
            else:
                target_path = _validate_path(directory, self.working_dir)

            if not target_path.exists():
                return f"Error: Directory '{directory}' does not exist in '{self.working_dir}'"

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

    def _grep(
        self,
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
            working_dir_path = Path(self.working_dir).resolve()
            working_dir_path.mkdir(parents=True, exist_ok=True)

            # Validate the directory path
            if directory == ".":
                target_dir = working_dir_path
            else:
                target_dir = _validate_path(directory, self.working_dir)

            if not target_dir.exists():
                return f"Error: Directory '{directory}' does not exist in '{self.working_dir}'"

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

    def get_tools(self) -> List[StructuredTool]:
        """
        Return list of tools for use with LangChain.
        
        Returns:
            List of StructuredTool
        """
        return [
            StructuredTool.from_function(
                func=self._read_file,
                name="read",
                description=f"Read the contents of a file in working directory: {self.working_dir}",
                args_schema=ReadFileInput,
            ),
            StructuredTool.from_function(
                func=self._write_file,
                name="write",
                description=f"Write content to a file in working directory: {self.working_dir}. Creates parent directories if needed.",
                args_schema=WriteFileInput,
            ),
            # StructuredTool.from_function(
            #     func=self._patch_file,
            #     name="patch",
            #     description=f"Patch a file by replacing specific lines with new code in working directory: {self.working_dir}",
            #     args_schema=PatchFileInput,
            # ),
            StructuredTool.from_function(
                func=self._ls,
                name="ls",
                description=f"List files and directories in working directory: {self.working_dir}",
                args_schema=ListDirectoryInput,
            ),
            StructuredTool.from_function(
                func=self._glob,
                name="glob",
                description=f"Find files and directories matching a glob pattern (e.g. '**/*.py') in working directory: {self.working_dir}",
                args_schema=GlobInput,
            ),
            StructuredTool.from_function(
                func=self._get_tree_structure,
                name="get_tree_structure",
                description=f"Get the directory tree structure in working directory: {self.working_dir}",
                args_schema=TreeInput,
            ),
            StructuredTool.from_function(
                func=self._grep,
                name="grep",
                description=f"Search for a string or regex pattern across files in working directory: {self.working_dir}",
                args_schema=GrepInput,
            ),
            StructuredTool.from_function(
                func=self._edit,
                name="edit",
                description=f"Edit a file by finding and replacing exact content. More robust than patch - uses content matching instead of line numbers. Working directory: {self.working_dir}",
                args_schema=EditInput,
            ),
        ]
