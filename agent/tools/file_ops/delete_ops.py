"""File delete operations."""

import shutil
from pathlib import Path

from pydantic import BaseModel, Field

from .utils import validate_path


class DeleteFileInput(BaseModel):
    file_path: str = Field(description="Path to the file relative to the working directory")


class DeleteDirectoryInput(BaseModel):
    directory: str = Field(default=".", description="Directory path relative to working directory")
    recursive: bool = Field(default=False, description="If True, delete directory recursively")


def delete_file(working_dir: str, file_path: str) -> str:
    """
    Delete a file within the working directory.
    
    Args:
        working_dir: Base working directory
        file_path: Path to the file relative to the working directory
        
    Returns:
        Success message or error message
    """
    try:
        target_path = validate_path(file_path, working_dir)

        # Check if file exists
        if not target_path.exists():
            return f"Error: File '{file_path}' does not exist in '{working_dir}'"

        if not target_path.is_file():
            return f"Error: '{file_path}' is not a file"

        # Delete the file
        target_path.unlink()

        return f"✓ Deleted file '{file_path}'"

    except ValueError as e:
        return f"Error: {str(e)}"
    except Exception as e:
        return f"Error deleting file: {str(e)}"


def delete_directory(
    working_dir: str,
    directory: str = ".",
    recursive: bool = False,
) -> str:
    """
    Delete a directory within the working directory.
    
    Args:
        working_dir: Base working directory
        directory: Directory path relative to working directory (default: "." for root)
        recursive: If True, delete directory recursively
        
    Returns:
        Success message or error message
    """
    try:
        working_dir_path = Path(working_dir).resolve()
        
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

        # Safety check: prevent deleting working directory itself
        if target_dir == working_dir_path and not recursive:
            return "Error: Cannot delete working directory itself. Use recursive=True to override."

        # Delete the directory
        if recursive:
            shutil.rmtree(target_dir)
        else:
            target_dir.rmdir()

        return f"✓ Deleted directory '{directory}'"

    except ValueError as e:
        return f"Error: {str(e)}"
    except Exception as e:
        return f"Error deleting directory: {str(e)}"
