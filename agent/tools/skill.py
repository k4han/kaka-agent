from langchain_core.tools import tool

from agent.instructions.skill_loader import load_skill_detail


@tool("Skill")
def skill(skill_name: str, working_dir: str = ".") -> str:
    """Load a specialized skill's detailed instructions by name.

    Searches for the skill in two locations (project-level first, then global):
    1. <working_dir>/.agent/skills/<skill_name>/SKILL.md
    2. ~/.kaka-agent/skills/<skill_name>/SKILL.md

    Use this when a task matches one of the available skills listed in context.
    Returns the full skill instructions including patterns, code examples, and best practices.
    """
    return load_skill_detail(skill_name, working_dir=working_dir)
