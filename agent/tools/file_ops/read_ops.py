"""File read operations."""

from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from .utils import validate_path


class ReadFileInput(BaseModel):
    file_path: str = Field(description="Path to the file relative to the working directory")
    start_line: int = Field(default=1, description="Starting line number to read from (1-based indexing)")
    end_line: Optional[int] = Field(default=None, description="Ending line number to read to, inclusive (None for end of file)")


def read_file(
    working_dir: str,
    file_path: str,
    start_line: int = 1,
    end_line: Optional[int] = None,
) -> str:
    """
    Read the contents of a file within the working directory.
    
    Args:
        working_dir: Base working directory
        file_path: Path to the file relative to the working directory
        start_line: Starting line number to read from (default: 1, 1-based indexing)
        end_line: Ending line number to read to, inclusive (default: None for end of file)
        
    Returns:
        File contents from start_line to end_line
    """
    try:
        target_path = validate_path(file_path, working_dir)

        # Check if file exists
        if not target_path.exists():
            return f"Error: File '{file_path}' does not exist in '{working_dir}'"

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
