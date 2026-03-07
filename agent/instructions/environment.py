"""Environment context — Provides runtime environment information for system prompt."""

import platform
from datetime import datetime
from zoneinfo import ZoneInfo


def get_static_context() -> str:
    """Static information — called once at init."""
    return (
        "\n## ENVIRONMENT:\n"
        f"- OS: {platform.system()} {platform.release()} ({platform.machine()})\n"
        f"- Python: {platform.python_version()}\n"
    )


def get_dynamic_context(timezone: str = "Asia/Ho_Chi_Minh") -> str:
    """Dynamic information — called on each LLM call."""
    now = datetime.now(ZoneInfo(timezone))
    return (
        "\n## CURRENT CONTEXT:\n"
        f"- Time: {now.strftime('%Y-%m-%d %H:%M:%S %Z')} ({now.strftime('%A')})\n"
    )
