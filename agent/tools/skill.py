from typing import List

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from agent.instructions.skill_loader import load_skill_detail
from agent.utils.runtime_context import resolve_working_dir


class SkillInput(BaseModel):
    skill_name: str = Field(description="Name of the skill to load")


class SkillToolkit:
    """Toolkit for loading specialized skill instructions.

    Captures ``working_dir`` at construction time so the LLM only needs
    to provide the skill name.

    Usage:
        toolkit = SkillToolkit(working_dir="/path/to/project")
        tools = toolkit.get_tools()
    """

    def __init__(self, working_dir: str = "."):
        self.working_dir = working_dir

    def _load_skill(self, skill_name: str, config=None) -> str:
        """Load a specialized skill's detailed instructions by name.

        Use this when a task matches one of the available skills listed in context.
        Returns the full skill instructions including patterns, code examples,
        and best practices.
        """
        resolved_working_dir = resolve_working_dir(config=config, fallback=self.working_dir)
        return load_skill_detail(skill_name, working_dir=resolved_working_dir)

    def get_tools(self) -> List[StructuredTool]:
        """Return list of tools for use with LangChain."""
        return [
            StructuredTool.from_function(
                func=self._load_skill,
                name="Skill",
                description=(
                    "Load a specialized skill's detailed instructions by name. "
                    "Use this when a task matches one of the available skills "
                    "listed in context. Returns the full skill instructions "
                    "including patterns, code examples, and best practices."
                ),
                args_schema=SkillInput,
            ),
        ]
