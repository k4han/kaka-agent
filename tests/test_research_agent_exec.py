import asyncio
import sys
import os

# Add project root to path
sys.path.append(os.getcwd())

from agent.tools.tasks.base import TaskToolkit

async def test_research_agent():
    print("Initializing TaskToolkit...")
    # Initialize with a provider/model that works in your env, or relies on defaults/env vars
    # Assuming config.py or env vars (OPENAI_API_KEY etc) handles auth
    toolkit = TaskToolkit(root_dir=".")
    
    tools = toolkit.get_tools()
    delegate_tool = tools[0]
    
    print(f"Testing Delegate Tool: {delegate_tool.name}")
    
    # 1. Define the input
    task_name = "test_nobel_physics_2024"
    task_description = "Find out who won the 2024 Nobel Prize in Physics and briefly explain why."
    subagent_name = "research-agent"
    
    print(f"\n--- invoking delegate info ---\nTask: {task_name}\nPrompt: {task_description}\nSub-agent: {subagent_name}\n")
    
    try:
        # The tool is async, but StructuredTool wraps it. 
        # We can call the underlying coroutine directly for testing or use the tool's run method if sync, 
        # but since _delegate is async, we should call it directly or via ainvoke if wrapped.
        # TaskToolkit._delegate is the coroutine.
        
        result = await toolkit._delegate(
            task_name=task_name,
            task_description=task_description,
            subagent_name=subagent_name
        )
        
        print("\n--- Result ---\n")
        print(result)
        
    except Exception as e:
        print(f"\n[ERROR] Execution failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(test_research_agent())
