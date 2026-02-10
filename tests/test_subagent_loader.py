import sys
from pathlib import Path

# Add project root to sys.path
sys.path.append("c:\\Kh4n_C\\CODE_C\\kaka-agent")

from agent.tools.tasks.base import TaskToolkit

def test_loader():
    print("Testing TaskToolkit sub-agent loading...")
    toolkit = TaskToolkit(root_dir=".")
    
    # Check if subagents dictionary is populated
    if "research-agent" in toolkit.subagents:
        print("[PASS] research-agent loaded successfully.")
        agent = toolkit.subagents["research-agent"]
        print(f"  - Description: {agent.description}")
        print(f"  - Tools: {agent.tools}")
    else:
        print("[FAIL] research-agent NOT found in toolkit.subagents.")
        print(f"Found agents: {list(toolkit.subagents.keys())}")

    # Check tool description
    tools = toolkit.get_tools()
    delegate_tool = tools[0]
    description = delegate_tool.description
    
    if "research-agent" in description and "Used to research" in description:
        print("[PASS] Delegate tool description updated correctly.")
    else:
        print("[FAIL] Delegate tool description missing sub-agent info.")
        print("Description snippet:", description[:200])

if __name__ == "__main__":
    test_loader()
