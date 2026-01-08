c# Agent - LangGraph AI Agent

🤖 AI Agent được xây dựng trên LangGraph với khả năng thực thi file và terminal.

## Cài đặt

```bash
# Từ thư mục src/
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

### 4. Python API (Core)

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

## Cấu trúc Project

```
src/agent/
├── __init__.py              # Package exports
├── __main__.py              # python -m agent
├── config.py                # Settings management
│
├── core/                    # Core logic (độc lập UI)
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
│   └── file.py              # File operations
│
├── memory/                  # Memory/persistence
│   ├── base.py
│   └── in_memory.py
│
├── instructions/            # System prompts
│   └── prompts.py
│
└── utils/                   # Utilities
    ├── logging.py
    └── helpers.py
```

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    Interfaces Layer                     │
│  ┌─────────┐  ┌──────────┐  ┌─────────┐                 │
│  │   CLI   │  │ Chatbot  │  │   API   │                 │
│  └────┬────┘  └────┬─────┘  └────┬────┘                 │
│       │            │             │                      │
│       └────────────┼─────────────┘                      │
│                    ▼                                    │
│            ┌──────────────┐                             │
│            │ BaseInterface│                             │
│            └──────┬───────┘                             │
└───────────────────┼─────────────────────────────────────┘
                    ▼
┌─────────────────────────────────────────────────────────┐
│                     Core Layer                          │
│  ┌─────────────────────────────────────────────────┐    │
│  │                  Graph (LangGraph)              │    │
│  │  ┌──────────┐              ┌───────────┐        │    │
│  │  │ LLM Node │◄────────────►│ Tool Node │        │    │
│  │  └──────────┘              └───────────┘        │    │
│  └─────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────┘
                    ▼
┌─────────────────────────────────────────────────────────┐
│                  Support Layers                         │
│  ┌───────────┐  ┌───────┐  ┌────────┐  ┌────────────┐   │
│  │ Providers │  │ Tools │  │ Memory │  │Instructions│   │
│  └───────────┘  └───────┘  └────────┘  └────────────┘   │
└─────────────────────────────────────────────────────────┘
```

## License

MIT
