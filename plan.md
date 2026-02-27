# 🤖 Personal AI Agent — Cấu trúc thư mục (v2)

```
personal-agent/
│   config.py                          # App-level config (đọc từ .env)
│   __init__.py
│   __main__.py                        # Entry point: khởi động core → interfaces
│
├───core/                              # LangGraph agent core — không phụ thuộc bất kỳ interface nào
│   │   checkpointer.py                # Short-term memory (LangGraph checkpointer)
│   │   graph.py                       # Khởi tạo và compile graph
│   │   graph_types.py                 # TypedDict, enums dùng trong graph
│   │   __init__.py
│   │
│   ├───nodes/
│   │       llm_node.py                # Gọi LLM, xử lý response
│   │       tool_node.py               # Thực thi tool calls
│   │       memory_node.py             # Đọc/ghi long-term memory sau hội thoại
│   │       __init__.py
│   │
│   └───state/
│           agent_state.py             # AgentState schema
│           __init__.py
│
├───graphs/                            # Các graph preset khác nhau
│       default.py                     # Graph mặc định
│       research.py                    # Graph chuyên research (multi-step)
│
├───instructions/                      # Quản lý prompt & skills
│       prompts.py                     # System prompt builder
│       skill_loader.py                # Load skill từ file .md
│       __init__.py
│
├───prompts/                           # Prompt templates dạng markdown
│   └───subagents/
│           research-agent.md
│           _template.md
│
├───memory/                            # Memory layer (tách biệt 3 loại)
│   │   __init__.py
│   │
│   ├───short_term/                    # Đã có qua checkpointer.py trong core
│   │       README.md                  # Ghi chú: dùng core/checkpointer.py
│   │
│   ├───long_term/                     # Vector store — long-term memory
│   │       store.py                   # ChromaDB wrapper
│   │       retriever.py               # Query & ranking
│   │       __init__.py
│   │
│   └───user_profile/                  # Sở thích, thói quen người dùng
│           profile.py                 # CRUD user profile
│           __init__.py
│
├───rag/                               # Knowledge base & RAG
│   │   indexer.py                     # Đọc, chunk, embed tài liệu
│   │   retriever.py                   # Query knowledge base
│   │   __init__.py
│   │
│   └───documents/                     # File upload từ dashboard (gitignore)
│
├───providers/                         # LLM provider abstraction
│       factory.py                     # LiteLLM factory, switch model linh hoạt
│       __init__.py
│
├───tools/                             # Tools agent có thể dùng
│   │   bash.py
│   │   code.py
│   │   file.py
│   │   gmail.py
│   │   web.py                         # Tavily / Google Search
│   │   schedule.py                    # Tạo/hủy scheduled task
│   │   skill.py                       # Gọi sub-agent skill
│   │   loader.py                      # Auto-discover & register tools
│   │   __init__.py
│   │
│   └───tasks/                         # Long-running async tasks
│           base.py
│           loader.py
│           __init__.py
│
├───mcp/                               # Model Context Protocol integration
│   │   __init__.py
│   │   client.py                      # MCP client wrapper
│   └───servers/                       # Config các MCP server bên ngoài
│
├───services/                          # Business logic layer — shared across all interfaces
│   │   container.py                   # ServiceContainer: wire tất cả dependencies
│   │   event_bus.py                   # Async pub/sub (in-process, swap Redis sau)
│   │   bot_manager.py                 # Quản lý lifecycle bot (start/stop token)
│   │   config_store.py                # Lưu/đọc agent config (system prompt, model...)
│   │   secret_store.py                # Lưu API keys an toàn
│   │   auth.py                        # Xác thực người dùng
│   │   user_store.py                  # CRUD users
│   │   pairing.py                     # Ghép Telegram/Discord user với account
│   │   scheduler.py                   # APScheduler wrapper
│   │   scheduler_storage.py           # Persistent storage cho scheduled jobs
│   │   service_registry.py            # ← Singleton registry hiện tại (ServiceLocator)
│   │   interface_registry.py          # ← MỚI: Lifecycle registry (start/stop interfaces)
│   │   __init__.py
│
├───interfaces/                        # Tất cả interfaces đều bình đẳng, kế thừa BaseInterface
│   │   base.py                        # BaseInterface: start(), stop(), health_check()
│   │   __init__.py
│   │
│   ├───dashboard/                     # Web UI — management interface
│   │   │   app.py                     # FastAPI app
│   │   │   interface.py               # DashboardInterface(BaseInterface)
│   │   │   dependencies.py            # FastAPI DI
│   │   │   schemas.py                 # Pydantic request/response models
│   │   │   __init__.py
│   │   │
│   │   ├───routes/
│   │   │       auth.py
│   │   │       bots.py                # Bật/tắt interfaces qua InterfaceRegistry
│   │   │       config.py              # Config agent
│   │   │       events.py              # SSE stream events từ event_bus
│   │   │       pairing.py
│   │   │       schedules.py
│   │   │       conversations.py       # ← MỚI: lịch sử hội thoại
│   │   │       knowledge.py           # ← MỚI: upload/quản lý tài liệu RAG
│   │   │       tools.py               # ← MỚI: config từng tool
│   │   │       __init__.py
│   │   │
│   │   └───static/
│   │       │   index.html
│   │       ├───css/
│   │       │       style.css
│   │       └───js/
│   │               app.js
│   │
│   ├───messenger/                     # Chat platforms
│   │   │   base.py                    # BaseMessenger(BaseInterface)
│   │   │   formatter.py               # Format message vào/ra agent
│   │   │   __init__.py
│   │   │
│   │   ├───telegram/                  # aiogram 3.x
│   │   │       interface.py           # TelegramInterface(BaseMessenger)
│   │   │       bot.py                 # Bot + Dispatcher setup
│   │   │       middleware.py          # Auth, rate limit (aiogram Middleware)
│   │   │       routers/
│   │   │           commands.py        # /start, /help, /reset
│   │   │           messages.py        # Chat handler → gọi agent
│   │   │           callbacks.py       # Inline keyboard
│   │   │       __init__.py
│   │   │
│   │   └───discord/                   # discord.py
│   │           interface.py           # DiscordInterface(BaseMessenger)
│   │           bot.py
│   │           middleware.py
│   │           __init__.py
│   │
│   ├───api/                           # REST API cho external access / mobile client
│   │       interface.py               # ApiInterface(BaseInterface)
│   │       app.py                     # FastAPI app riêng
│   │       routes.py
│   │       schemas.py
│   │       __init__.py
│   │
│   ├───chatbot/                       # Web chat embed (widget)
│   │       interface.py               # ChatbotInterface(BaseInterface)
│   │       __init__.py
│   │
│   └───cli/                           # Terminal interface (dev/debug)
│           interface.py               # CliInterface(BaseInterface)
│           __init__.py
│
├───database/                          # DB layer
│   │   models.py                      # SQLAlchemy models
│   │   crud.py                        # CRUD operations
│   │   migrations/                    # Alembic migrations
│   │   __init__.py
│
└───utils/
        helpers.py
        logging.py
        sandbox.py                     # Code execution sandbox
        __init__.py
```

---

## 🔄 Luồng khởi động (`__main__.py`)

```python
async def main():
    # 1. Core services (bắt buộc, luôn chạy)
    container = ServiceContainer()
    await container.start()

    # 2. Load interface config
    cfg = container.config_store.get_startup_interfaces()

    # 3. Đăng ký interfaces theo config (tùy chọn, độc lập nhau)
    registry = container.interface_registry

    if cfg.dashboard.enabled:
        await registry.register("dashboard", DashboardInterface(container))

    if cfg.telegram.enabled:
        await registry.register("telegram", TelegramInterface(container))

    if cfg.discord.enabled:
        await registry.register("discord", DiscordInterface(container))

    if cfg.api.enabled:
        await registry.register("api", ApiInterface(container))

    # 4. Giữ app chạy, graceful shutdown khi nhận SIGTERM
    await container.run_forever()
    await registry.teardown_all()
```

---

## 📐 Interface hierarchy

```
BaseInterface (interfaces/base.py)
    │   start(), stop(), health_check(), is_running
    │
    ├── DashboardInterface     (interfaces/dashboard/interface.py)
    ├── ApiInterface           (interfaces/api/interface.py)
    ├── ChatbotInterface       (interfaces/chatbot/interface.py)
    ├── CliInterface           (interfaces/cli/interface.py)
    │
    └── BaseMessenger          (interfaces/messenger/base.py)
            │   send_message(), format_input(), format_output()
            │
            ├── TelegramInterface   (interfaces/messenger/telegram/interface.py)
            └── DiscordInterface    (interfaces/messenger/discord/interface.py)
```

---

## 🗂️ Services layer (shared, không phụ thuộc interface)

```
ServiceContainer (container.py)
    │
    ├── ServiceRegistry        # Singleton locator (hiện tại)
    ├── InterfaceRegistry      # Lifecycle manager (mới)
    ├── EventBus               # Pub/sub nội bộ
    ├── ConfigStore            # Agent config
    ├── SecretStore            # API keys
    ├── UserStore              # User data
    ├── AuthService
    ├── PairingService
    ├── BotManager             # Quản lý token bot
    └── Scheduler              # APScheduler
```

---

## 🔑 .env.example

```env
# LLM
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
OLLAMA_BASE_URL=http://localhost:11434
DEFAULT_MODEL=gpt-4o-mini

# Interfaces (bật/tắt khi startup)
DASHBOARD_ENABLED=true
DASHBOARD_PORT=8000
TELEGRAM_ENABLED=false
TELEGRAM_BOT_TOKEN=
DISCORD_ENABLED=false
DISCORD_BOT_TOKEN=
API_ENABLED=false
API_PORT=8001

# Tools
TAVILY_API_KEY=
GOOGLE_CREDENTIALS_PATH=./config/google_credentials.json
NOTION_API_KEY=

# Database
DATABASE_URL=sqlite:///./database/agent.db
CHROMA_PATH=./memory/long_term/chroma_db
```