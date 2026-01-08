from langchain_core.tools import tool
from agent.instructions.skill_loader import load_skill_detail

@tool
def load_skill(skill_name: str) -> str:
    """Load a specialized skill prompt into the system context.
    """
    import os
    working_dir = os.getcwd()
    # Verify skill exists
    try:
        load_skill_detail(working_dir, skill_name)
        return f"Skill '{skill_name}' has been loaded into the active system context."
    except Exception as e:
        return f"Error loading skill '{skill_name}': {str(e)}"


@tool
def unload_skill(skill_name: str) -> str:
    """Unload a specialized skill prompt from the system prompt.
    Use this when you are done with a skill to free up context.
    """
    return f"Skill '{skill_name}' has been marked for unloading."

