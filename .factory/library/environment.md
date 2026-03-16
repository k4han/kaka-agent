# Environment

## Runtime
- Python: managed by uv (.python-version file)
- Package manager: uv
- Platform: Windows (primary dev), but code supports Linux too
- Virtual env: .venv/

## Commands
- Install: `uv sync`
- Test: `.venv\Scripts\python.exe -m pytest tests/ --tb=short -q`
- Lint: `.venv\Scripts\python.exe -m ruff check agent/ tests/`
- Run: `.venv\Scripts\python.exe -m agent`

## Test Baseline
- 152 tests passing (as of refactor start)
- Framework: pytest + pytest-asyncio
- Heavy use of unittest.mock (MagicMock, AsyncMock, patch)
- No conftest.py — fixtures inline per test file
- ServiceRegistry.reset() used in test cleanup

## Key Dependencies
- langgraph >= 0.2.0
- langchain-core >= 0.3.0
- fastapi >= 0.109.0
- aiogram >= 3.4.0 (Telegram)
- discord.py >= 2.3.0
- agent-client-protocol >= 0.8.1
- pydantic-settings >= 2.0.0
