"""File write operations."""

from pathlib import Path

from pydantic import BaseModel, Field

from .utils import validate_path


class WriteFileInput(BaseModel):
    file_path: str = Field(description="Path to the file relative to the working directory")
    content: str = Field(description="Content to write to the file")


def write_file(working_dir: str, file_path: str, content: str) -> str:
    """
    Write content to a file within the working directory.
    Creates parent directories if they don't exist.
    
    Args:
        working_dir: Base working directory
        file_path: Path to the file relative to the working directory
        content: Content to write to the file
        
    Returns:
        Success message or error message
    """
    try:
        target_path = validate_path(file_path, working_dir)

        # Create parent directories if they don't exist
        target_path.parent.mkdir(parents=True, exist_ok=True)

        # Write the file
        with open(target_path, "w", encoding="utf-8") as file:
            file.write(content)

        file_size = target_path.stat().st_size
        return f"✓ Content written to '{file_path}' ({file_size:,} bytes) in '{working_dir}'"

    except ValueError as e:
        return f"Error: {str(e)}"
    except Exception as e:
        return f"Error writing file: {str(e)}"
