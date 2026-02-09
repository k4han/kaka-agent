from langchain.agents import create_agent
from langchain_core.tools import tool

from agent.providers import create_llm
from agent.tools.web import WebToolkit


@tool
def task(name: str, task_description: str) -> str:
    """Delegate repetitive or complex web-related tasks to a sub-agent.
    
    Use this tool when you need to:
    - Research multiple websites or gather information from various sources
    - Perform multi-step web operations (search → fetch → analyze)
    - Handle tasks that require browsing, searching, and summarizing web content
    - Execute autonomous web workflows without step-by-step guidance
    
    Args:
        name: A short descriptive name for the task (e.g., "research AI news", "compare products")
        task_description: Detailed description of what needs to be done. Be specific about:
            - What information to find
            - Which websites or sources to check
            - What format the result should be in
    
    Returns:
        The result from the sub-agent after completing the web task.
    
    Examples:
        - task("research AI", "Search for the latest AI news this week and summarize top 3 stories")
        - task("fetch docs", "Go to langchain.com and extract the quickstart guide")
        - task("compare prices", "Find and compare prices of iPhone 15 from 3 different stores")
    """
    llm = create_llm(
        provider="zai",
        model="glm-4.7-flash"
    )
    agent = create_agent(
        model=llm,
        system_prompt="you are helpful assistant",
        tools=WebToolkit().get_tools()
    )
    r = agent.invoke(
        {
            "messages": [
                {"role": "user", "content": task_description}
            ]
        }
    )
    print(r)
    return r.get("messages")[-1].content
