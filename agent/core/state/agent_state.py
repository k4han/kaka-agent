from langgraph.graph import MessagesState


class AgentState(MessagesState):
    """State cho agent workflow"""

    working_dir: str
    active_skills: list[str]
