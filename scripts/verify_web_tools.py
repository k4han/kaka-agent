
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
    except Exception as e:
        print(f"Exception Single Search: {e}")

    print("\nTesting websearch with list of queries...")
    try:
        res = tools["websearch"].func(query=["python", "rust"], num_results=1)
        if "=== Search results for 'python' ===" in res and "=== Search results for 'rust' ===" in res:
            print("Success: List Search")
        else:
            print(f"Failed List Search: {res[:500]}")
    except Exception as e:
        print(f"Exception List Search: {e}")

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
            print("Success: List Fetch")
        else:
            print(f"Failed List Fetch: {res[:500]}")
    except Exception as e:
        print(f"Exception List Fetch: {e}")

if __name__ == "__main__":
    test_web_tools()
