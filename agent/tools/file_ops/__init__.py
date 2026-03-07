"""File operations toolkit.

This package provides file management tools including:
- Read/write operations
- Edit/patch operations
- Delete operations
- Move/rename operations
- List/search operations
"""

from langchain_core.tools import StructuredTool

from .delete_ops import (
    DeleteDirectoryInput,
    DeleteFileInput,
    delete_directory,
    delete_file,
)
from .edit_ops import EditInput, PatchFileInput, edit_file, patch_file
from .list_ops import (
    GlobInput,
    ListDirectoryInput,
    TreeInput,
    get_tree_structure,
    glob_files,
    list_directory,
)
from .move_ops import MoveFileInput, RenameFileInput, move_file, rename_file
from .read_ops import ReadFileInput, read_file
from .search_ops import GrepInput, grep_search
from .write_ops import WriteFileInput, write_file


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

    def get_tools(self) -> list[StructuredTool]:
        """
        Return list of tools for use with LangChain.

        Returns:
            List of StructuredTool
        """
        return [
            StructuredTool.from_function(
                func=lambda **kwargs: read_file(self.working_dir, **kwargs),
                name="read",
                description="Read the contents of a file",
                args_schema=ReadFileInput,
            ),
            StructuredTool.from_function(
                func=lambda **kwargs: write_file(self.working_dir, **kwargs),
                name="write",
                description="Write content to a file. Creates parent directories if needed.",
                args_schema=WriteFileInput,
            ),
            StructuredTool.from_function(
                func=lambda **kwargs: edit_file(self.working_dir, **kwargs),
                name="edit",
                description=f"Edit a file by finding and replacing exact content. More robust than patch - uses content matching instead of line numbers. Working directory: {self.working_dir}",
                args_schema=EditInput,
            ),
            StructuredTool.from_function(
                func=lambda **kwargs: patch_file(self.working_dir, **kwargs),
                name="patch",
                description="Patch a file by replacing specific lines with new code",
                args_schema=PatchFileInput,
            ),
            StructuredTool.from_function(
                func=lambda **kwargs: delete_file(self.working_dir, **kwargs),
                name="delete_file",
                description="Delete a file",
                args_schema=DeleteFileInput,
            ),
            # StructuredTool.from_function(
            #     func=lambda **kwargs: move_file(self.working_dir, **kwargs),
            #     name="move_file",
            #     description=f"Move a file within working directory: {self.working_dir}",
            #     args_schema=MoveFileInput,
            # ),
            # StructuredTool.from_function(
            #     func=lambda **kwargs: rename_file(self.working_dir, **kwargs),
            #     name="rename_file",
            #     description=f"Rename a file",
            #     args_schema=RenameFileInput,
            # ),
            StructuredTool.from_function(
                func=lambda **kwargs: list_directory(self.working_dir, **kwargs),
                name="ls",
                description="List files and directories",
                args_schema=ListDirectoryInput,
            ),
            StructuredTool.from_function(
                func=lambda **kwargs: glob_files(self.working_dir, **kwargs),
                name="glob",
                description="Find files and directories matching a glob pattern (e.g. '**/*.py')",
                args_schema=GlobInput,
            ),
            StructuredTool.from_function(
                func=lambda **kwargs: get_tree_structure(self.working_dir, **kwargs),
                name="get_tree_structure",
                description="Get the directory tree structure",
                args_schema=TreeInput,
            ),
            StructuredTool.from_function(
                func=lambda **kwargs: grep_search(self.working_dir, **kwargs),
                name="grep",
                description="Search for a string or regex pattern across files",
                args_schema=GrepInput,
            ),
        ]


__all__ = [
    "FileToolkit",
    "read_file",
    "write_file",
    "edit_file",
    "patch_file",
    "delete_file",
    "delete_directory",
    "move_file",
    "rename_file",
    "list_directory",
    "glob_files",
    "get_tree_structure",
    "grep_search",
]
