# Kaka-Agent - LangGraph AI Agent

🤖 An AI Agent built on LangGraph with support for file operations, terminal execution, web search, and a skill system.

## ✨ Features

- 📁 **File Management** - Read, write, edit, and delete files and directories
- 💻 **Terminal/Bash** - Execute shell commands with session management
- 🌐 **Web Tools** - Fetch web content and search with DuckDuckGo
- 🧩 **Skill System** - Load and use custom skills from `~/.kaka-agent/skill/`
- 🔌 **Multi-Provider** - Supports multiple LLM providers (ZAI, OpenRouter, Google, MegaLLM)
- 🖥️ **Web Dashboard** - Manage bots and configuration through a web interface
- 📱 **Messenger Bots** - Integrates with Telegram and Discord


## Installation
```bash
# Install dependencies
uv sync
```

## Usage

### 1. Start the Agent

```bash
# Run the agent with the default provider
agent
```



### REST API (FastAPI)


**API Endpoints:**
- `GET /health` - Health check
- `POST /chat` - Chat with the agent
- `GET /sessions` - List sessions
- `DELETE /sessions/{thread_id}` - Delete a session

### 5. Web Dashboard

```bash
# Start the dashboard at http://localhost:8000
uv run python -m agent.interfaces.dashboard.app
```

The dashboard provides:
- **Bot Cards** - View status and control Telegram/Discord bots
- **Config Panel** - Configure bot tokens and provider settings
- **API** - RESTful API for bot management



## Configuration

Create a `.env` file or set environment variables:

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

## Supported Providers

| Provider | Models |
|----------|--------|
| `zai` | glm-4.5-flash, glm-4.6 |
| `openrouter` | grok-4.1-fast, claude-3.5-sonnet |
| `megallm` | qwen3-next-80b |
| `google` | gemini-2.5-flash, gemini-2.5-pro |

## Tools

### FileToolkit
- `read_file` - Read file contents
- `write_file` - Write a new file
- `edit_file` - Edit file content (find and replace)
- `list_dir` - List directory contents
- `create_directory` - Create a directory
- `move_file` - Move/rename a file
- `delete_file` - Delete a file
- `search_files` - Search files by pattern

### BashToolkit
- `bash` - Execute bash commands
- `bash_background` - Run background commands
- `kill_process` - Stop a process

### WebToolkit
- `webfetch` - Fetch content from a URL and convert HTML to Markdown
- `websearch` - Search the web with DuckDuckGo

### Skill System
- `load_skill` - Load a skill from `~/.kaka-agent/skill/<skill_name>/SKILL.md`

## Skill System

Skills are sets of prompts and instructions stored in `~/.kaka-agent/skill/`. Each skill is a directory containing a `SKILL.md` file.

```
~/.kaka-agent/skill/
├── vercel-deploy/
│   └── SKILL.md
├── typescript-expert/
│   └── SKILL.md
└── ...
```

Usage in the agent:
```
Agent: Which skill would you like to load?
User: Load skill vercel-deploy
Agent: [Call tool load_skill("vercel-deploy")]
```
