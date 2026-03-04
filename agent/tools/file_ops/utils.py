"""Utility functions for file operations."""

from pathlib import Path


def validate_path(file_path: str, working_dir: str) -> Path:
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
