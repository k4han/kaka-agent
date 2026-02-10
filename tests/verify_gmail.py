
import asyncio
import os
import sys
from pathlib import Path

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agent.config import settings
from agent.tools.gmail import GmailToolkit
from agent.tools.tasks.base import TaskToolkit


async def verify_gmail_toolkit():
    print(">>> Verifying GmailToolkit setup...")
    print(f"Credentials path: {settings.gmail.credentials_path}")
    print(f"Token path: {settings.gmail.token_path}")

    # Check for credentials
    if not os.path.exists(settings.gmail.credentials_path):
        print(f"[ERROR] Credentials file NOT found at {settings.gmail.credentials_path}")
        print("Please place your 'credentials.json' (OAuth Client ID) there.")
        print("You can download it from: https://console.cloud.google.com/apis/credentials")
        return

    toolkit = GmailToolkit()
    
    print("\n>>> Attempting Authentication & Fetching Unread Emails...")
    print("If this is the first time, a browser window should open (or a link will be printed) to log in.")
    
    # This will trigger _authenticate()
    result = toolkit.list_unread_emails(limit=3)
    
    print("\n>>> Result from Gmail:")
    print(result)

    if "Error" not in result and "No unread" not in result:
        print("\n[SUCCESS] Successfully authenticated and fetched emails!")
    elif "No unread" in result:
         print("\n[SUCCESS] Authenticated, but no unread emails found.")
    else:
        print("\n[FAIL] Authentication or fetch failed.")


async def verify_delegation_support():
    print("\n>>> Verifying Delegation Support...")
    task_toolkit = TaskToolkit()
    try:
        tools = task_toolkit._resolve_tools(["gmail"])
        gmail_tool_names = [t.name for t in tools]
        print(f"Resolved 'gmail' toolkit to: {gmail_tool_names}")
    except Exception as e:
        print(f"[FAIL] Error during resolution: {e}")

async def main():
    await verify_gmail_toolkit()
    await verify_delegation_support()

if __name__ == "__main__":
    asyncio.run(main())
