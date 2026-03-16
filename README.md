# Kaka-Agent - LangGraph AI Agent

🤖 AI Agent được xây dựng trên LangGraph với khả năng thực thi file, terminal, web search và skill system.

## ✨ Tính năng

- 📁 **File Management** - Đọc, ghi, sửa, xóa file và thư mục
- 💻 **Terminal/Bash** - Thực thi lệnh shell với session management
- 🌐 **Web Tools** - Fetch nội dung web và tìm kiếm với DuckDuckGo
- 🧩 **Skill System** - Tải và sử dụng các skill tùy chỉnh từ `~/.kaka-agent/skill/`
- 🔌 **Multi-Provider** - Hỗ trợ nhiều LLM providers (ZAI, OpenRouter, Google, MegaLLM)
- 🖥️ **Web Dashboard** - Quản lý bots và config qua giao diện web
- 📱 **Messenger Bots** - Tích hợp Telegram và Discord


## Cài đặt

```bash
# Cài đặt package
pip install -e .

# Hoặc với development dependencies
pip install -e ".[dev]"
```

## Sử dụng

### 1. Command Line Interface (CLI)

```bash
# Chạy agent với provider mặc định
agent

# Chạy với provider cụ thể
agent --provider openrouter --model gpt-4

# Chạy với working directory
agent --working-dir /path/to/project
```

```python
from agent.interfaces import CLI

cli = CLI(provider="zai", working_dir="./project")
cli.run()
```

### 2. Chatbot (Gradio/Streamlit)

```python
from agent.interfaces import Chatbot

# Chatbot đơn giản
bot = Chatbot(provider="zai", working_dir="./project")

# Chat
response = bot.chat("Hello!")

# Stream chat
for chunk in bot.chat_stream("Create a hello.py file"):
    print(chunk)

# Tạo Gradio interface
bot.create_gradio_interface().launch()
```

### 3. REST API (FastAPI)

```python
from agent.interfaces.api import create_app, run_server

# Tạo FastAPI app
app = create_app(provider="zai", working_dir="./project")

# Chạy server
run_server(host="0.0.0.0", port=8000)
```

**API Endpoints:**
- `GET /health` - Health check
- `POST /chat` - Chat với agent
- `GET /sessions` - Liệt kê sessions
- `DELETE /sessions/{thread_id}` - Xóa session

### 5. Web Dashboard

```bash
# Khởi chạy dashboard tại http://localhost:8000
uv run python -m agent.interfaces.dashboard.app
```

Dashboard cung cấp:
- **Bot Cards** - Xem trạng thái và điều khiển Telegram/Discord bots
- **Config Panel** - Cấu hình bot tokens và provider settings
- **API** - RESTful API để quản lý bots

### 6. Telegram Bot

```python
from agent.interfaces.messenger import TelegramBot

# Tạo bot
bot = TelegramBot(token="YOUR_BOT_TOKEN")

# Khởi chạy (blocking)
import asyncio
asyncio.run(bot.start())
```

Hoặc config qua Dashboard và nhấn Start.

### 7. Python API (Core)

```python
from agent import create_agent
from langchain_core.messages import HumanMessage

# Tạo agent
agent = create_agent(
    provider="zai",
    model="glm-4.5-flash",
    root_dir="/path/to/project"
)

# Chạy agent
config = {"configurable": {"thread_id": "1"}}

for event in agent.stream(
    {
        "messages": [HumanMessage(content="Tạo file hello.py")],
        "working_dir": "/path/to/project"
    },
    config=config,
    stream_mode="values"
):
    event["messages"][-1].pretty_print()
```

## Cấu hình

Tạo file `.env` hoặc đặt biến môi trường:

```env
# API Keys
ZAI_API_KEY=your_key
OPENROUTER_API_KEY=your_key
MEGALLM_API_KEY=your_key
GOOGLE_API_KEY=your_key

# Defaults (optional)
DEFAULT_PROVIDER=zai
DEFAULT_MODEL=glm-4.5-flash
RECURSION_LIMIT=100
```

## Providers được hỗ trợ

| Provider | Models |
|----------|--------|
| `zai` | glm-4.5-flash, glm-4.6 |
| `openrouter` | grok-4.1-fast, claude-3.5-sonnet |
| `megallm` | qwen3-next-80b |
| `google` | gemini-2.5-flash, gemini-2.5-pro |

## Tools

### FileToolkit
- `read_file` - Đọc nội dung file
- `write_file` - Ghi file mới
- `edit_file` - Chỉnh sửa file (tìm và thay thế)
- `list_dir` - Liệt kê thư mục
- `create_directory` - Tạo thư mục
- `move_file` - Di chuyển/đổi tên file
- `delete_file` - Xóa file
- `search_files` - Tìm kiếm file theo pattern

### BashToolkit
- `bash` - Thực thi lệnh bash
- `bash_background` - Chạy lệnh nền
- `kill_process` - Dừng tiến trình

### WebToolkit
- `webfetch` - Fetch nội dung từ URL, chuyển HTML sang Markdown
- `websearch` - Tìm kiếm web với DuckDuckGo

### Skill System
- `load_skill` - Tải skill từ `~/.kaka-agent/skill/<skill_name>/SKILL.md`

## Skill System

Skill là các tập hợp prompt và hướng dẫn được lưu tại `~/.kaka-agent/skill/`. Mỗi skill là một thư mục chứa file `SKILL.md`.

```
~/.kaka-agent/skill/
├── vercel-deploy/
│   └── SKILL.md
├── typescript-expert/
│   └── SKILL.md
└── ...
```

Sử dụng trong agent:
```
Agent: Bạn muốn load skill nào?
User: Load skill vercel-deploy
Agent: [Gọi tool load_skill("vercel-deploy")]
```

## Cấu trúc Project

```
agent/
├── __init__.py              # Package exports
├── __main__.py              # python -m agent
├── config.py                # Settings management
│
├── core/                    # Core logic
│   ├── graph.py             # LangGraph workflow
│   ├── state/               # State definitions
│   │   └── agent_state.py
│   └── nodes/               # Graph nodes
│       ├── llm_node.py
│       └── tool_node.py
│
├── interfaces/              # Presentation layer
│   ├── base.py              # Base interface class
│   ├── cli.py               # Command Line Interface
│   ├── chatbot.py           # Chatbot (Gradio/Streamlit)
│   └── api.py               # FastAPI REST API
│
├── providers/               # LLM providers
│   └── factory.py
│
├── tools/                   # Agent tools
│   ├── bash.py              # Terminal tools
│   ├── file.py              # File operations
│   ├── web.py               # Web fetch & search
│   └── skill.py             # Skill loader
│
├── mcp/                     # MCP (Model Context Protocol) support
│
├── memory/                  # Memory/persistence
│   ├── base.py
│   └── in_memory.py
│
├── instructions/            # System prompts & skill loader
│   ├── prompts.py
│   └── skill_loader.py
│
└── utils/                   # Utilities
    ├── logging.py
    └── helpers.py
```

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    Interfaces Layer                         │
│  ┌─────────┐  ┌──────────┐  ┌─────────┐                     │
│  │   CLI   │  │ Chatbot  │  │   API   │                     │
│  └────┬────┘  └────┬─────┘  └────┬────┘                     │
│       │            │             │                          │
│       └────────────┼─────────────┘                          │
│                    ▼                                        │
│            ┌──────────────┐                                 │
│            │ BaseInterface│                                 │
│            └──────┬───────┘                                 │
└───────────────────┼─────────────────────────────────────────┘
                    ▼
┌─────────────────────────────────────────────────────────────┐
│                     Core Layer                              │
│  ┌─────────────────────────────────────────────────────┐    │
│  │                  Graph (LangGraph)                  │    │
│  │  ┌──────────┐              ┌───────────┐            │    │
│  │  │ LLM Node │◄────────────►│ Tool Node │            │    │
│  │  └──────────┘              └───────────┘            │    │
│  └─────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
                    ▼
┌─────────────────────────────────────────────────────────────┐
│                  Support Layers                             │
│  ┌───────────┐  ┌───────┐  ┌────────┐  ┌────────────┐       │
│  │ Providers │  │ Tools │  │ Memory │  │Instructions│       │
│  └───────────┘  └───────┘  └────────┘  └────────────┘       │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐    │
│  │                    Tool Types                       │    │
│  │  ┌──────┐  ┌──────┐  ┌─────┐  ┌───────┐             │    │
│  │  │ File │  │ Bash │  │ Web │  │ Skill │             │    │
│  │  └──────┘  └──────┘  └─────┘  └───────┘             │    │
│  └─────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
```

## Dependencies

- `langchain-core` >= 0.3.0
- `langgraph` >= 0.2.0
- `langchain-openai` >= 0.2.0
- `langchain-nvidia-ai-endpoints` >= 0.3.12
- `langchain-google-genai` >= 2.0.0
- `langchain-community` >= 0.3.0
- `langchain-litellm` >= 0.3.5
- `requests` >= 2.31.0
- `beautifulsoup4` >= 4.12.0
- `markdownify` >= 1.2.2
- `python-dotenv` >= 1.0.0
- `pydantic-settings` >= 2.0.0

## License

MIT
