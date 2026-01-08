from langchain_core.tools import tool
from agent.instructions.skill_loader import load_skill_detail

@tool
def load_skill(skill_name: str) -> str:
    """Load a specialized skill prompt.
    """
    import os
    working_dir = os.getcwd()
    return load_skill_detail(working_dir, skill_name)

