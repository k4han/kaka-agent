"""Entry point: python -m agent"""
import sys

# Windows fix: psycopg async requires SelectorEventLoop, not ProactorEventLoop
if sys.platform == "win32":
    import asyncio
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from agent.interfaces.dashboard import run_dashboard

if __name__ == "__main__":
    run_dashboard()
