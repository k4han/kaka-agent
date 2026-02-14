
import sys
import os
import logging

# Adjust path to import agent modules
sys.path.append(os.getcwd())

# Configure logging
logging.basicConfig(level=logging.INFO)

from agent.tools.web import WebToolkit

def test_web_tools():
    toolkit = WebToolkit()
    tools = {t.name: t for t in toolkit.get_tools()}
    
    print("Testing websearch with single query...")
    try:
        res = tools["websearch"].func(query="python", num_results=1)
        if "Search results" in res:
            print("Success: Single Search")
        else:
            print(f"Failed Single Search: {res[:500]}")
            # If we can access the raw response, that would be great, but we can't easily here.
            # We can try to modify _websearch to return raw html for debugging, but better to trust the logs?
            # Or print what IS returned.
            print(f"Full response: {res}")
            
    except Exception as e:
        print(f"Exception Single Search: {e}")

    print("\nTesting webfetch with single URL...")
    try:
        # Use a reliable URL
        res = tools["webfetch"].func(url="https://example.com")
        if "Example Domain" in res:
            print("Success: Single Fetch")
        else:
            print(f"Failed Single Fetch: {res[:500]}")
    except Exception as e:
        print(f"Exception Single Fetch: {e}")

    print("\nTesting webfetch with list of URLs...")
    try:
        res = tools["webfetch"].func(url=["https://example.com", "https://www.google.com"])
        if "=== Content from https://example.com ===" in res:
             # Check if content is actually there
             if "Example Domain" in res:
                 print("Success: List Fetch")
             else:
                 print(f"Failed List Fetch (Content missing): {res[:500]}")
        else:
            print(f"Failed List Fetch: {res[:500]}")
    except Exception as e:
        print(f"Exception List Fetch: {e}")

if __name__ == "__main__":
    test_web_tools()
