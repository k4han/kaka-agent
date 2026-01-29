from langchain_core.tools import tool

from agent.instructions.skill_loader import load_skill_detail


@tool
def load_skill(skill_name: str) -> str:
    """Load a specialized skill prompt from ~/.kaka-agent/skill/<skill_name>/SKILL.md
    """
    return load_skill_detail(skill_name)
