
import asyncio
import os
import sys

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agent.tools.tasks.base import TaskToolkit
from agent.config import settings

# Ensure we use a provider that supports tool calling if possible, 
# or just rely on the default configuration.
# For this test, we assume the environment is set up for the default provider.

async def test_gmail_delegation():
    print(">>> Testing Gmail Sub-agent Delegation...")
    
    toolkit = TaskToolkit()
    
    # Simulate the main agent calling the delegate tool
    print("Delegating task: 'List my top 2 unread emails and summarize them'")
    
    try:
        result = await toolkit._delegate(
            task_name="check_email_test",
            task_description="List my top 2 unread emails and summarize them.",
            toolkits=["gmail"]
        )
        
        print("\n>>> Sub-agent Result:")
        print(result)
        
        if "Subject:" in result or "No unread" in result:
            print("\n[SUCCESS] Sub-agent successfully interacted with Gmail.")
        else:
            print("\n[WARN] Result format unexpected (check output above).")
            
    except Exception as e:
        print(f"\n[FAIL] Delegation failed: {e}")

if __name__ == "__main__":
    asyncio.run(test_gmail_delegation())
