import glob
import os
from typing import List, Optional

import yaml
from pydantic import BaseModel, Field


class SubAgentConfig(BaseModel):
    """Configuration for a sub-agent loaded from a markdown file."""

    name: str = Field(description="Name of the sub-agent (e.g. 'research-agent')")
    description: str = Field(description="Description of what this agent does")
    system_prompt: str = Field(description="The system prompt for the agent")
    tools: List[str] = Field(default_factory=list, description="List of toolkits/tools to enable")
    model: Optional[str] = Field(default=None, description="Specific model to use")

    graph: Optional[str] = Field(default=None, description="Specific graph builder to use")
    max_iter: Optional[int] = Field(default=None, description="Maximum number of iterations")

    # Optional parameters from frontmatter
    parameters: dict = Field(default_factory=dict, description="Additional parameters like temperature")


def load_sub_agent_from_file(file_path: str) -> SubAgentConfig:
    """Parses a markdown file with YAML frontmatter."""
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Split frontmatter and body
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            frontmatter_yaml = parts[1]
            body = parts[2].strip()

            config = yaml.safe_load(frontmatter_yaml)
            return SubAgentConfig(
                name=config.get("name"),
                description=config.get("description"),
                tools=config.get("tools", []),
                model=config.get("model"),
                graph=config.get("graph"),
                max_iter=config.get("max_iter"),
                parameters=config.get("parameters", {}),
                system_prompt=body
            )

    raise ValueError(f"Invalid sub-agent file format: {file_path}")


def load_all_sub_agents(directory: str = None) -> List[SubAgentConfig]:
    """Loads all sub-agent definitions from a directory."""
    if directory is None:
        # Default to ../../prompts/subagents relative to this file
        current_dir = os.path.dirname(os.path.abspath(__file__))
        directory = os.path.join(current_dir, "..", "..", "prompts", "subagents")

    configs = []
    # Support both .md and .markdown
    files = glob.glob(os.path.join(directory, "*.md")) + glob.glob(os.path.join(directory, "*.markdown"))

    for file_path in files:
        try:
            config = load_sub_agent_from_file(file_path)
            configs.append(config)
        except Exception as e:
            print(f"Error loading sub-agent from {file_path}: {e}")

    return configs
