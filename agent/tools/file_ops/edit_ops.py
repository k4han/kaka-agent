"""File edit operations."""

from pathlib import Path

from pydantic import BaseModel, Field

from .utils import validate_path


class EditInput(BaseModel):
    file_path: str = Field(description="Path to the file relative to the working directory")
    target_content: str = Field(description="Exact content to find and replace. Must match exactly including whitespace.")
    replacement_content: str = Field(description="New content to replace the target with")
    allow_multiple: bool = Field(default=False, description="If True, replace all occurrences. If False, error if multiple matches found.")


class PatchFileInput(BaseModel):
    file_path: str = Field(description="Path to the file relative to the working directory")
    line_start: int = Field(description="Starting line number (1-based)")
    line_end: int = Field(description="Ending line number (inclusive, 1-based)")
    new_code: str = Field(description="New code to insert in place of the specified lines")


def edit_file(
    working_dir: str,
    file_path: str,
    target_content: str,
    replacement_content: str,
    allow_multiple: bool = False,
) -> str:
    """
    Edit a file by finding and replacing exact content.
    More robust than patch_file as it uses content matching instead of line numbers.
    
    Args:
        working_dir: Base working directory
        file_path: Path to the file relative to the working directory
        target_content: Exact content to find and replace (must match exactly)
        replacement_content: New content to replace the target with
        allow_multiple: If True, replace all occurrences. If False, error if multiple found.
        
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


def patch_file(
    working_dir: str,
    file_path: str,
    line_start: int,
    line_end: int,
    new_code: str,
) -> str:
    """
    Patch a file by replacing lines from line_start to line_end with new_code.
    
    Args:
        working_dir: Base working directory
        file_path: Path to the file relative to the working directory
        line_start: Starting line number (1-based)
        line_end: Ending line number (inclusive, 1-based)
        new_code: New code to insert in place of the specified lines
        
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
