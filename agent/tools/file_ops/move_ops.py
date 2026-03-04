"""File move operations."""

from pathlib import Path

from pydantic import BaseModel, Field

from .utils import validate_path


class MoveFileInput(BaseModel):
    source_path: str = Field(description="Source file path relative to working directory")
    destination_path: str = Field(description="Destination file path relative to working directory")


class RenameFileInput(BaseModel):
    file_path: str = Field(description="File path relative to working directory")
    new_name: str = Field(description="New name for the file")


def move_file(
    working_dir: str,
    source_path: str,
    destination_path: str,
) -> str:
    """
    Move a file within the working directory.
    
    Args:
        working_dir: Base working directory
        source_path: Source file path relative to working directory
        destination_path: Destination file path relative to working directory
        
    Returns:
        Success message or error message
    """
    try:
        source_path_abs = validate_path(source_path, working_dir)
        destination_path_abs = (Path(working_dir).resolve() / destination_path).resolve()

        # Validate destination is within working directory
        try:
            destination_path_abs.relative_to(Path(working_dir).resolve())
        except ValueError:
            return f"Error: Destination '{destination_path}' is outside the working directory"

        # Check if source exists
        if not source_path_abs.exists():
            return f"Error: Source file '{source_path}' does not exist"

        if not source_path_abs.is_file():
            return f"Error: Source '{source_path}' is not a file"

        # Create parent directories for destination if needed
        destination_path_abs.parent.mkdir(parents=True, exist_ok=True)

        # Move the file
        source_path_abs.rename(destination_path_abs)

        return f"✓ Moved '{source_path}' → '{destination_path}'"

    except ValueError as e:
        return f"Error: {str(e)}"
    except Exception as e:
        return f"Error moving file: {str(e)}"


def rename_file(working_dir: str, file_path: str, new_name: str) -> str:
    """
    Rename a file within the working directory.
    
    Args:
        working_dir: Base working directory
        file_path: File path relative to working directory
        new_name: New name for the file
        
    Returns:
        Success message or error message
    """
    try:
        source_path_abs = validate_path(file_path, working_dir)
        destination_path_abs = source_path_abs.parent / new_name

        # Validate destination is within working directory
        try:
            destination_path_abs.relative_to(Path(working_dir).resolve())
        except ValueError:
            return f"Error: New name '{new_name}' would place file outside working directory"

        # Check if source exists
        if not source_path_abs.exists():
            return f"Error: File '{file_path}' does not exist"

        if not source_path_abs.is_file():
            return f"Error: '{file_path}' is not a file"

        # Rename the file
        source_path_abs.rename(destination_path_abs)

        return f"✓ Renamed '{file_path}' → '{new_name}'"

    except ValueError as e:
        return f"Error: {str(e)}"
    except Exception as e:
        return f"Error renaming file: {str(e)}"
