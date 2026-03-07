import re
from pathlib import Path
from typing import Optional


def _get_skills_dirs(working_dir: Optional[str] = None) -> list[Path]:
    """Trả về danh sách thư mục skills theo thứ tự ưu tiên (project > global).

    - Global: ~/.kaka-agent/skills/
    - Project: <working_dir>/.agent/skills/

    Returns:
        List[Path] — project dir trước (ưu tiên cao hơn), global dir sau.
    """
    dirs = []
    # Project-level skills (ưu tiên cao hơn — đặt trước)
    if working_dir:
        project_dir = Path(working_dir) / ".agent" / "skills"
        dirs.append(project_dir)
    # Global skills
    dirs.append(Path.home() / ".kaka-agent" / "skills")
    return dirs


def _parse_frontmatter(content: str) -> dict:
    """Parse YAML frontmatter from SKILL.md content.

    Returns:
        Dict with keys: name, description, content (content after frontmatter)
    """
    match = re.search(r"^---\s*\n(.*?)\n---\s*\n?", content, re.DOTALL)
    if not match:
        return {"name": None, "description": None, "content": content}

    frontmatter = match.group(1)
    name_match = re.search(r"^name:\s*(.+)$", frontmatter, re.MULTILINE)
    desc_match = re.search(r"^description:\s*(.+)$", frontmatter, re.MULTILINE)

    return {
        "name": name_match.group(1).strip() if name_match else None,
        "description": desc_match.group(1).strip() if desc_match else None,
        "content": content[match.end():].strip(),
    }


def _scan_skills(working_dir: Optional[str] = None) -> dict[str, dict]:
    """Quét tất cả skills từ cả 2 nguồn, project-level override global cùng folder name.

    Returns:
        Dict keyed by folder name → {folder, name, description, path}
    """
    skills: dict[str, dict] = {}
    dirs = _get_skills_dirs(working_dir)

    # Scan in reverse: global first, project second → project overrides global
    for skills_dir in reversed(dirs):
        if not skills_dir.exists():
            continue
        for skill_folder in sorted(skills_dir.iterdir()):
            if not skill_folder.is_dir():
                continue
            skill_file = skill_folder / "SKILL.md"
            if not skill_file.exists():
                continue

            content = skill_file.read_text(encoding="utf-8")
            meta = _parse_frontmatter(content)

            if meta["name"] and meta["description"]:
                skills[skill_folder.name] = {
                    "folder": skill_folder.name,
                    "name": meta["name"],
                    "description": meta["description"],
                    "path": skill_file,
                }

    return skills


def load_skills(working_dir: Optional[str] = None) -> str:
    """Đọc tất cả SKILL.md và trích xuất name + description thành summary string.

    Quét cả 2 nguồn:
    - ~/.kaka-agent/skills/<skill>/SKILL.md (global)
    - <working_dir>/.agent/skills/<skill>/SKILL.md (project — override global)

    Returns:
        Markdown string liệt kê available skills, hoặc "" nếu không có skill.
    """
    skills = _scan_skills(working_dir)

    if not skills:
        return ""

    lines = [
        f"- `{s['folder']}` — **{s['name']}**: {s['description']}"
        for s in skills.values()
    ]
    return (
        "\n## AVAILABLE SKILLS (load via `Skill` tool, NOT callable directly):\n\n"
        + "\n".join(lines)
        + "\n"
    )


def load_skill_detail(skill_name: str, working_dir: Optional[str] = None) -> str:
    """Read detail of one skill, prioritizing project-level first, then global.

    Args:
        skill_name: Skill folder name (e.g., "web-test", "pdf-processing")
        working_dir: Working directory to find project-level skills

    Returns:
        Markdown string with format: # Skill: <name>\n\n<content>
    """
    dirs = _get_skills_dirs(working_dir)

    # Find skill in priority order: project-level first, then global
    for skills_dir in dirs:
        skill_path = skills_dir / skill_name / "SKILL.md"
        if skill_path.exists():
            try:
                content = skill_path.read_text(encoding="utf-8")
                meta = _parse_frontmatter(content)
                name = meta["name"] or skill_name
                return f"# Skill: {name}\n\n{meta['content']}"
            except Exception as e:
                return f"# Error\n\nError reading skill '{skill_name}': {str(e)}"

    # Not found → list available skills
    all_skills = _scan_skills(working_dir)
    available = ", ".join(all_skills.keys()) or "None"
    return f"# Error\n\nSkill '{skill_name}' not found.\n\n**Available skills:** {available}"


def list_available_skills(working_dir: Optional[str] = None) -> list[dict]:
    """List all skills with detailed information.

    Returns:
        List of dicts containing skill info: {folder, name, description}
    """
    skills = _scan_skills(working_dir)
    return [
        {"folder": s["folder"], "name": s["name"], "description": s["description"]}
        for s in skills.values()
    ]
