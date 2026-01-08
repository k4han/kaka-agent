import re
from pathlib import Path


def load_skills(working_dir: str) -> str:
    """Đọc tất cả SKILL.md từ .skills/<tên skill>/SKILL.md và trích xuất name, description."""
    skills_dir = Path(working_dir) / ".skills"
    import os
    skills_dir = Path(os.getcwd()) / ".skills"
    skills_info = []

    if not skills_dir.exists():
        return ""

    for skill_folder in sorted(skills_dir.iterdir()):
        if skill_folder.is_dir():
            skill_file = skill_folder / "SKILL.md"
            if skill_file.exists():
                content = skill_file.read_text(encoding="utf-8")

                # Parse YAML frontmatter
                match = re.search(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
                if match:
                    frontmatter = match.group(1)
                    name = re.search(r"^name:\s*(.+)$", frontmatter, re.MULTILINE)
                    desc = re.search(r"^description:\s*(.+)$", frontmatter, re.MULTILINE)

                    if name and desc:
                        skills_info.append(
                            f"- **{name.group(1).strip()}**: {desc.group(1).strip()}"
                        )

    if skills_info:
        return "\n## AVAILABLE SKILLS:\n" + "\n".join(skills_info) + "\n"
    return ""


def load_skill_detail(working_dir: str, skill_name: str) -> str:
    """Đọc chi tiết một skill từ .skills/<skill_name>/SKILL.md.

    Args:
        working_dir: Thư mục làm việc chứa folder .skills
        skill_name: Tên folder của skill (e.g., "web-test", "pdf-processing")

    Returns:
        Markdown string với format: # Skill: <name>\n\n<content>
    """
    skills_dir = Path(working_dir) / ".skills"
    skill_path = skills_dir / skill_name / "SKILL.md"

    if not skills_dir.exists():
        return f"# Error\n\n.skills folder not found in {working_dir}"

    if not skill_path.exists():
        available = [f.name for f in skills_dir.iterdir() if f.is_dir() and (f / "SKILL.md").exists()]
        return f"# Error\n\nSkill '{skill_name}' not found.\n\n**Available skills:** {', '.join(available) or 'None'}"

    try:
        content = skill_path.read_text(encoding="utf-8")

        # Extract name from frontmatter and remove frontmatter from content
        match = re.search(r"^---\s*\n(.*?)\n---\s*\n?", content, re.DOTALL)
        if match:
            frontmatter = match.group(1)
            name_match = re.search(r"^name:\s*(.+)$", frontmatter, re.MULTILINE)
            name = name_match.group(1).strip() if name_match else skill_name
            # Remove frontmatter from content
            content = content[match.end():].strip()
        else:
            name = skill_name

        return f"# Skill: {name}\n\n{content}"
    except Exception as e:
        return f"# Error\n\nError reading skill '{skill_name}': {str(e)}"


def list_available_skills(working_dir: str) -> list[dict]:
    """Liệt kê tất cả skills với thông tin chi tiết.

    Args:
        working_dir: Thư mục làm việc chứa folder .skills

    Returns:
        List các dict chứa thông tin skill: {folder, name, description}
    """
    skills_dir = Path(working_dir) / ".skills"
    skills = []

    if not skills_dir.exists():
        return skills

    for skill_folder in sorted(skills_dir.iterdir()):
        if skill_folder.is_dir():
            skill_file = skill_folder / "SKILL.md"
            if skill_file.exists():
                content = skill_file.read_text(encoding="utf-8")

                match = re.search(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
                if match:
                    frontmatter = match.group(1)
                    name = re.search(r"^name:\s*(.+)$", frontmatter, re.MULTILINE)
                    desc = re.search(r"^description:\s*(.+)$", frontmatter, re.MULTILINE)

                    skills.append({
                        "folder": skill_folder.name,
                        "name": name.group(1).strip() if name else skill_folder.name,
                        "description": desc.group(1).strip() if desc else "",
                    })

    return skills


