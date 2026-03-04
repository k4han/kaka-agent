import logging
from typing import List, Callable, Optional

logger = logging.getLogger(__name__)

def get_default_tools(
    root_dir: str, 
    provider: Optional[str] = None, 
    model: Optional[str] = None,
    agent_factory: Optional[Callable] = None,
    graph_builder_factory: Optional[Callable] = None
) -> List:
    """Get default tools list

    Args:
        root_dir: Root directory for file management and bash
        provider: LLM provider to pass to TaskToolkit
        model: Model name to pass to TaskToolkit

    Returns:
        List of tools
    """
    tools = []

    # File management tools
    try:
        from agent.tools.file_ops import FileToolkit
        tools.extend(FileToolkit(working_dir=root_dir).get_tools())
    except ImportError as e:
        logger.warning("FileToolkit ImportError: %s", e)

    # Bash terminal tools
    try:
        from agent.tools.bash_tools import BashToolkit
        tools.extend(BashToolkit(working_dir=root_dir).get_tools())
    except ImportError as e:
        logger.warning("BashToolkit ImportError: %s", e)

    # Skill tools
    try:
        from agent.tools.skill import SkillToolkit
        tools.extend(SkillToolkit(working_dir=root_dir).get_tools())
    except ImportError as e:
        logger.warning("SkillToolkit ImportError: %s", e)

    # Web tools
    try:
        from agent.tools.web_tools import WebToolkit
        tools.extend(WebToolkit().get_tools())
    except ImportError as e:
        logger.warning("WebToolkit ImportError: %s", e)

    # Code execution tools
    try:
        from agent.tools.code import CodeExecutionToolkit
        tools.extend(CodeExecutionToolkit(working_dir=root_dir).get_tools())
    except ImportError as e:
        logger.warning("CodeExecutionToolkit ImportError: %s", e)

    # Task delegation tools (sub-agent uses same provider/model)
    try:
        from agent.tools.tasks import TaskToolkit
        tools.extend(TaskToolkit(
            provider=provider, 
            model=model, 
            root_dir=root_dir,
            agent_factory=agent_factory,
            graph_builder_factory=graph_builder_factory
        ).get_tools())
    except ImportError as e:
        logger.warning("TaskToolkit ImportError: %s", e)

    # Schedule tools (create/view/cancel cron jobs)
    try:
        from agent.tools.schedule import ScheduleToolkit
        tools.extend(ScheduleToolkit().get_tools())
    except ImportError as e:
        logger.warning("ScheduleToolkit ImportError: %s", e)

    return tools
