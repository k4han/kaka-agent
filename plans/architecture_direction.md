# Hướng phát triển kiến trúc Kaka-Agent

> Tổng hợp từ phân tích codebase hiện tại, tài liệu LangGraph (2026), và thảo luận thiết kế.
> Bổ sung cho `architecture_restructure.md` — tập trung vào **hướng đi chiến lược** thay vì chi tiết refactor.

---

## 1. Kiến trúc tổng quan hiện tại

```
┌─────────────────────────────────────────────────────────┐
│                    Interfaces Layer                      │
│  ┌───────────┐  ┌──────────┐  ┌─────────┐  ┌────────┐  │
│  │ Dashboard  │  │ Telegram │  │ Discord │  │  ACP   │  │
│  │ (FastAPI)  │  │ (aiogram)│  │(discord │  │(IDE)   │  │
│  │           │  │          │  │  .py)   │  │        │  │
│  └─────┬─────┘  └────┬─────┘  └────┬────┘  └───┬────┘  │
│        │     BaseInterface / BaseMessengerBot    │       │
└────────┼──────────────┼─────────────┼────────────┼──────┘
         ▼              ▼             ▼            ▼
┌─────────────────────────────────────────────────────────┐
│              AgentFacade (Boundary Layer)                │
│  chat() | stream_chat() | clear_history() | memory      │
│  ⚠ Mỗi interface tạo Facade riêng → N compiled graphs   │
└────────────────────────┬────────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────────┐
│                 LangGraph Core                          │
│  StateGraph → llm_call ↔ tool_node → END                │
│  + Checkpointer (SQLite/Postgres) + RuntimeContext      │
└─────────────────────────────────────────────────────────┘
         │
┌────────▼────────────────────────────────────────────────┐
│              Services Layer (DI Container)               │
│  BotManager | ConfigStore | SecretStore | EventBus      │
│  AuthService | Scheduler | UserStore | PairingService   │
│  ServiceRegistry (singleton pattern)                    │
└─────────────────────────────────────────────────────────┘
```

### Cái đã làm đúng

| Pattern | Vị trí | Đánh giá |
|---------|--------|----------|
| AgentFacade boundary | `core/facade.py` | Outer layers không import LangChain types trực tiếp |
| BaseInterface → BaseMessengerBot | `interfaces/` | Abstraction 2 tầng rõ ràng |
| ServiceRegistry + Container | `services/` | DI, khởi tạo theo thứ tự dependency |
| BotManager | `services/bot_manager.py` | Quản lý lifecycle tập trung |
| EventBus | `services/event_bus.py` | Decouple giao tiếp giữa services |
| RuntimeContext | `core/runtime_context.py` | Inject runtime info vào nodes |
| ACP Interface | `interfaces/acp/` | IDE connectivity chuẩn protocol |
| Graph builder pattern | `graphs/default.py` | Cho phép swap graph topology |

### Vấn đề cần giải quyết

| Vấn đề | Ảnh hưởng |
|---------|-----------|
| Mỗi interface tạo `AgentFacade` riêng → duplicate compiled graphs, tools, checkpointer | Tốn memory, không share thread cross-platform |
| Tools được bake vào lúc compile → không thể thay đổi theo interface | Telegram có tools không cần cho ACP và ngược lại |
| System prompt cố định theo `AgentType` enum | Không đủ linh hoạt cho mỗi interface |
| Graph topology cứng 1 kiểu | Một số interface có thể cần workflow khác |

---

## 2. LangGraph patterns áp dụng

> Nguồn: https://docs.langchain.com/oss/python/langgraph/workflows-agents.md
> và https://docs.langchain.com/oss/python/langchain/multi-agent/index.md

### 2.1 Workflow vs Agent patterns

| Pattern | Mô tả | Dùng khi |
|---------|--------|----------|
| **Prompt chaining** | LLM call nối tiếp, mỗi bước xử lý output bước trước | Task xác định, chia thành bước nhỏ (translate → verify) |
| **Parallelization** | Nhiều LLM call chạy đồng thời, aggregate kết quả | Cần tốc độ, subtasks độc lập |
| **Routing** | Classify input → route tới handler phù hợp | Phân loại intent rõ ràng |
| **Orchestrator-Worker** | Chia task → spawn workers → tổng hợp | Task phức tạp, số subtask không biết trước |
| **Evaluator-Optimizer** | Generate → evaluate → feedback loop | Cần đạt criteria cụ thể, iteration |
| **Agent (tool loop)** | LLM gọi tools trong vòng lặp đến khi xong | Task mở, cần reasoning + tool use |

### 2.2 Multi-agent patterns

| Pattern | Distributed dev | Parallelization | Multi-hop | Direct user interaction |
|---------|:-:|:-:|:-:|:-:|
| **Subagents** | +++++ | +++++ | +++++ | + |
| **Handoffs** | - | - | +++++ | +++++ |
| **Skills** | +++++ | +++ | +++++ | +++++ |
| **Router** | +++ | +++++ | - | +++ |

### 2.3 Pattern được chọn cho Kaka-Agent

**Skills pattern + RuntimeContext mở rộng** là hướng chính:
- 1 compiled graph duy nhất cho majority of interfaces
- Khác biệt giữa interfaces xử lý qua RuntimeContext (prompt, tools filter)
- Chỉ tạo graph riêng khi topology thực sự khác

**Lý do chọn Skills thay vì các pattern khác:**
- **Không phải Subagents**: vì ta không cần LLM quyết định dùng interface nào — interface type đã biết trước
- **Không phải Handoffs**: vì không cần dynamic chuyển quyền giữa agents
- **Không phải Router**: vì routing không dựa trên nội dung message mà dựa trên interface type (đã xác định)
- **Skills**: 1 agent, load prompt/tools on-demand theo interface — đơn giản, hiệu quả nhất

---

## 3. Kiến trúc Shared Facade với RuntimeContext

### 3.1 Nguyên tắc

```
Khác biệt giữa interfaces    → Giải pháp                         → Cần compile graph riêng?
─────────────────────────────────────────────────────────────────────────────────────────────
Chỉ khác system prompt        → RuntimeContext + prompt override   → KHÔNG
Khác bộ tools                 → RuntimeContext + active_tools      → KHÔNG
Khác cả graph topology        → Separate graph_builder             → CÓ
```

> Ước tính 80-90% cases rơi vào 2 dòng đầu → chỉ cần 1 compiled graph.

### 3.2 Mở rộng RuntimeContext

```python
# agent/core/runtime_context.py

from typing import Optional
from typing_extensions import TypedDict


class InterfaceProfile(TypedDict, total=False):
    """Cấu hình riêng cho mỗi interface, truyền qua RuntimeContext."""
    interface_type: str            # "acp", "telegram", "discord", "dashboard"
    active_tools: list[str]        # ["bash", "file_read", "web_search"] — filter tools
    system_prompt_override: Optional[str]  # Override prompt, None = dùng default


class AgentRuntimeContext(TypedDict, total=False):
    """Runtime context truyền vào LangGraph nodes qua context= parameter."""
    # Existing
    working_dir: str
    provider: Optional[str]
    model: Optional[str]
    # New — interface profile
    interface_type: str
    active_tools: list[str]
    system_prompt_override: Optional[str]
```

### 3.3 Predefined Interface Profiles

```python
# agent/interfaces/profiles.py

from agent.core.runtime_context import InterfaceProfile


ACP_PROFILE = InterfaceProfile(
    interface_type="acp",
    active_tools=[
        "bash", "file_read", "file_write", "file_search",
        "code_analysis", "web_search", "task_delegate",
    ],
    system_prompt_override=None,  # Dùng default coding prompt
)

TELEGRAM_PROFILE = InterfaceProfile(
    interface_type="telegram",
    active_tools=[
        "web_search", "scheduler", "reminder", "weather",
        "gmail_read", "gmail_send",
    ],
    system_prompt_override=(
        "Bạn là trợ lý cá nhân qua Telegram. "
        "Trả lời ngắn gọn, rõ ràng. "
        "Hỗ trợ lên lịch, tìm kiếm, email. "
        "Không thực thi code trừ khi được yêu cầu."
    ),
)

DISCORD_PROFILE = InterfaceProfile(
    interface_type="discord",
    active_tools=[
        "web_search", "image_gen", "code_run",
    ],
    system_prompt_override=(
        "Bạn là bot Discord. Sử dụng emoji khi phù hợp. "
        "Trả lời ngắn, tương tác vui vẻ."
    ),
)

DASHBOARD_PROFILE = InterfaceProfile(
    interface_type="dashboard",
    active_tools=[],  # Empty = tất cả tools
    system_prompt_override=None,
)
```

### 3.4 LLM Node đọc profile từ RuntimeContext

```python
# agent/core/nodes/llm_node.py (cập nhật)

def create_llm_call(all_tools, system_prompt=None, agent_type=AgentType.CODING):
    """Tạo llm_call node. Tools được filter động theo RuntimeContext."""

    all_tools_by_name = {t.name: t for t in all_tools}

    def llm_call(state: AgentState, context: AgentRuntimeContext):
        # 1. Resolve tools — filter theo active_tools trong context
        active_tools_names = context.get("active_tools", [])
        if active_tools_names:
            tools = [all_tools_by_name[name] for name in active_tools_names
                     if name in all_tools_by_name]
        else:
            tools = all_tools  # Empty list = tất cả

        # 2. Resolve system prompt — override > parameter > template
        prompt = (
            context.get("system_prompt_override")
            or system_prompt
            or get_prompt_template(agent_type)
        )

        # 3. Get LLM + bind tools
        llm = get_llm(
            provider=context.get("provider"),
            model=context.get("model"),
        )
        llm_with_tools = llm.bind_tools(tools) if tools else llm

        # 4. Build messages
        messages = [SystemMessage(content=prompt)] + state["messages"]
        response = llm_with_tools.invoke(messages)

        return {"messages": [response]}

    return llm_call
```

### 3.5 AgentFacade — Shared instance, interface truyền profile khi gọi

```python
# agent/core/facade.py (cập nhật concept)

class AgentFacade:
    def __init__(self, ...):
        # Init ALL tools (superset) — filter xảy ra runtime trong llm_node
        self.tools = get_all_tools(working_dir, ...)

        # Compile 1 graph duy nhất với tất cả tools
        self.agent = create_agent(
            llm=None,
            tools=self.tools,
            agent_type=self.agent_type,
        )

    async def chat(
        self,
        message: str,
        thread_id: str,
        interface_profile: InterfaceProfile = None,  # MỚI
        **kwargs,
    ) -> str:
        profile = interface_profile or DASHBOARD_PROFILE
        context = self._build_context(profile, **kwargs)

        result = await self.agent.ainvoke(
            {"messages": [HumanMessage(content=message)]},
            config=self.get_runnable_config(thread_id, **kwargs),
            context=context,
        )
        return result["messages"][-1].content

    def _build_context(self, profile: InterfaceProfile, **kwargs) -> AgentRuntimeContext:
        return {
            "working_dir": kwargs.get("cwd") or self.working_dir,
            "provider": kwargs.get("provider") or self.default_provider,
            "model": kwargs.get("model") or self.default_model,
            "interface_type": profile.get("interface_type", "default"),
            "active_tools": profile.get("active_tools", []),
            "system_prompt_override": profile.get("system_prompt_override"),
        }
```

### 3.6 AgentRuntimeProvider — Enforce shared Facade

```python
# agent/services/agent_runtime.py (cập nhật concept)

class AgentRuntimeProvider:
    """1 shared Facade cho tất cả interfaces.
    Chỉ tạo Facade riêng khi graph topology thực sự khác.
    """

    def __init__(self, config_store: ConfigStore):
        self._config_store = config_store
        self._default_facade: Optional[AgentFacade] = None
        self._custom_facades: Dict[str, AgentFacade] = {}  # Chỉ cho custom graph

    def get_facade(self, interface_type: str = "default") -> AgentFacade:
        # Kiểm tra xem interface cần custom graph topology không
        custom_builder = CUSTOM_GRAPH_BUILDERS.get(interface_type)
        if custom_builder:
            if interface_type not in self._custom_facades:
                provider, model, working_dir = self._get_defaults()
                self._custom_facades[interface_type] = AgentFacade(
                    provider=provider,
                    model=model,
                    working_dir=working_dir,
                    graph_builder=custom_builder,
                )
            return self._custom_facades[interface_type]

        # Default: shared facade
        if not self._default_facade:
            provider, model, working_dir = self._get_defaults()
            self._default_facade = AgentFacade(
                provider=provider,
                model=model,
                working_dir=working_dir,
            )
        return self._default_facade

    def get_default_facade(self) -> AgentFacade:
        return self.get_facade()
```

### 3.7 BaseMessengerBot sử dụng shared Facade + profile

```python
# agent/interfaces/messenger/base.py (cập nhật concept)

class BaseMessengerBot(BaseInterface):
    def __init__(self, bot_name, facade: AgentFacade, profile: InterfaceProfile, ...):
        self._bot_name = bot_name
        self.facade = facade  # INJECTED, không tự tạo
        self.profile = profile
        ...

    async def process_message(self, message: str, user_id: str, **metadata) -> str:
        return await self.facade.chat(
            message,
            thread_id=user_id,
            interface_profile=self.profile,  # Truyền profile
            **metadata,
        )
```

---

## 4. Khi nào cần graph topology riêng (Subgraph approach)

Một số interface có thể cần workflow hoàn toàn khác. Ví dụ:

| Interface | Topology | Lý do |
|-----------|----------|-------|
| ACP (IDE) | `llm_call ↔ tool_node` (standard agent loop) | Coding agent cần tool loop linh hoạt |
| Telegram | `llm_call ↔ tool_node` (same) | Personal assistant, same pattern |
| Research workflow | `orchestrator → workers → synthesizer` | Report generation cần chia subtasks |
| Code review | `analyze → evaluate → suggest → human_review` | Pipeline cố định, cần evaluator |

### LangGraph Subgraph cho custom topology

```python
# agent/graphs/research.py

def research_graph_builder(llm=None, tools=None, **kwargs) -> CompiledStateGraph:
    """Graph builder cho research workflow — Orchestrator-Worker pattern."""

    builder = StateGraph(ResearchState)

    builder.add_node("orchestrator", orchestrator_node)
    builder.add_node("researcher", researcher_node)
    builder.add_node("synthesizer", synthesizer_node)

    builder.add_edge(START, "orchestrator")
    builder.add_conditional_edges("orchestrator", assign_workers, ["researcher"])
    builder.add_edge("researcher", "synthesizer")
    builder.add_edge("synthesizer", END)

    return builder.compile(checkpointer=kwargs.get("checkpointer"))


# Đăng ký
CUSTOM_GRAPH_BUILDERS: Dict[str, GraphBuilder] = {
    "research": research_graph_builder,
    # "code_review": code_review_graph_builder,
}
```

### Subgraph persistence

Theo docs LangGraph, 3 chế độ persistence cho subgraph:

| Mode | `checkpointer=` | Behavior | Dùng khi |
|------|-----------------|----------|----------|
| **Per-invocation** (default) | `None` | Mỗi lần gọi bắt đầu fresh, inherit parent checkpointer | Hầu hết cases, subagent xử lý request độc lập |
| **Per-thread** | `True` | State tích lũy qua các lần gọi trên cùng thread | Subagent cần nhớ context qua nhiều lượt |
| **Stateless** | `False` | Không checkpoint, chạy như function call | Performance, không cần pause/resume |

> **Khuyến nghị**: Dùng per-invocation (default) cho hầu hết subgraphs. Chỉ dùng per-thread khi subagent thực sự cần multi-turn memory.

---

## 5. Multi-Interface Architecture

### 5.1 Interface channels — mỗi cái phục vụ đúng use case

```
┌──────────────────────────────────────────────────────────┐
│                   External Interfaces                     │
│                                                          │
│  IDE (Zed/JetBrains)     Messenger          Dashboard    │
│      │                     │                    │        │
│  ACP Proxy            Telegram/Discord     Web Client    │
│  (stdio JSON-RPC)     (long-polling/WS)   (REST+SSE)    │
│      │                     │                    │        │
│  ┌────────┐          ┌──────────┐        ┌──────────┐   │
│  │  ACP   │          │Messenger │        │  REST    │   │
│  │Interface│          │Interface │        │  API     │   │
│  └───┬────┘          └────┬─────┘        └────┬─────┘   │
└──────┼────────────────────┼───────────────────┼─────────┘
       │                    │                   │
       │  InterfaceProfile  │  InterfaceProfile │  InterfaceProfile
       ▼                    ▼                   ▼
┌──────────────────────────────────────────────────────────┐
│           AgentFacade (Shared Boundary Layer)             │
│  1 compiled graph + ALL tools (superset)                 │
│  Tools filtered at runtime via RuntimeContext             │
│  chat() / stream_chat() / memory / inject                │
└──────────────────────┬───────────────────────────────────┘
                       │
┌──────────────────────▼───────────────────────────────────┐
│              LangGraph Core                               │
│  StateGraph: START → llm_call ↔ tool_node → END          │
│  llm_call reads RuntimeContext → filter tools + prompt    │
│  + Checkpointer + context_schema=AgentRuntimeContext      │
└──────────────────────────────────────────────────────────┘
                       │
┌──────────────────────▼───────────────────────────────────┐
│              Services (DI Container)                      │
│  AgentRuntimeProvider (shared facade)                    │
│  BotManager | EventBus | Scheduler | ConfigStore         │
│  SecretStore | Auth | UserStore | PairingService         │
└──────────────────────────────────────────────────────────┘
```

### 5.2 ACP — IDE Connector (không phải universal API)

ACP (Agent Client Protocol) được thiết kế cho **IDE workflow**:
- Spawn process, stdio JSON-RPC
- Coding-specific UX: diffs, file edits, workspace context
- Request-response + streaming
- Mỗi session gắn với workspace/project

**ACP KHÔNG thay thế internal API cho Telegram/Discord/Dashboard vì:**
- Messenger bots cần real-time push (notification, scheduler result) — ACP không có server-push model cho non-IDE
- Thread model khác: ACP session = workspace, Telegram thread = user chat
- Telegram/Discord không cần coding UX (diffs, file edits)

**Kiến trúc ACP hiện tại (giữ nguyên):**
```
IDE (Zed/JetBrains)
  │ spawn subprocess
  ▼
acp/proxy.py (stdio JSON-RPC)  ──HTTP──►  ACPInterface (FastAPI routes)
                                                │
                                          AgentFacade + ACP_PROFILE
```

### 5.3 Transport vs Protocol (cải thiện)

Hiện tại `BaseMessengerBot` vừa lo transport (kết nối Telegram/Discord) vừa lo protocol (format, streaming). Nên tách:

```python
# Transport: chỉ lo nhận/gửi raw message
class Transport(ABC):
    async def send(self, chat_id: str, content: str) -> None: ...
    async def send_chunked(self, chat_id: str, chunks: AsyncGenerator) -> None: ...
    async def start(self) -> None: ...
    async def stop(self) -> None: ...

# Protocol: lo format, chunking, streaming strategy
class MessageProtocol(ABC):
    async def deliver(self, transport: Transport, chat_id: str,
                      stream: AsyncGenerator) -> None: ...
    def format_response(self, text: str) -> str: ...

# Platform-specific
class TelegramTransport(Transport): ...
class TelegramProtocol(MessageProtocol):
    """4096 char limit, HTML formatting, edit-based streaming"""

class DiscordTransport(Transport): ...
class DiscordProtocol(MessageProtocol):
    """2000 char limit, Markdown formatting, embed support"""
```

**Lợi ích**: Thêm platform mới (Slack, Zalo, WhatsApp) chỉ cần viết Transport + Protocol, không copy logic xử lý stream.

---

## 6. Cải tiến bổ sung

### 6.1 ThreadManager — Cross-platform conversation continuity

```python
class ThreadManager:
    """Quản lý thread thống nhất across all platforms."""

    def get_or_create(
        self, user_id: str, platform: str, channel_id: str
    ) -> Thread:
        """1 user có nhiều threads, mỗi thread gắn platform + channel."""
        ...

    def list_threads(self, user_id: str) -> list[Thread]:
        """Dashboard hiển thị tất cả conversations across platforms."""
        ...

    def get_thread(self, thread_id: str) -> Thread:
        """Get thread by ID — dùng cho cross-platform continuity."""
        ...
```

**Use case**: User xem lại conversation từ Telegram trên Dashboard, hoặc tiếp tục chat từ Discord sang CLI.

### 6.2 EventBus-driven notifications

Thay vì scheduler gọi thẳng `bot.send_notification()`:

```python
# Scheduler publishes event
await event_bus.publish(Event("task_completed", {
    "user_id": "123",
    "result": "...",
    "notify_platforms": ["telegram", "dashboard"],
}))

# Mỗi interface tự subscribe và gửi theo cách riêng
# Telegram: send message (HTML formatted)
# Dashboard: WebSocket push
# Discord: DM (embed formatted)
```

### 6.3 ACP Adapter Layer

Tách logic translate LangGraph events → ACP JSON-RPC format ra khỏi interface code:

```python
class ACPEventAdapter:
    """Translate LangGraph stream events → ACP protocol events."""

    def translate_values_event(self, event: dict) -> list[ACPEvent]: ...
    def translate_messages_event(self, event: tuple) -> list[ACPEvent]: ...
    def extract_tool_calls(self, msg: AIMessage) -> list[dict]: ...
    def extract_tool_result(self, msg: ToolMessage) -> dict: ...
```

---

## 7. LangGraph API Style: Graph API vs Functional API

| | Graph API (StateGraph) | Functional API (@entrypoint/@task) |
|---|---|---|
| **Ưu điểm** | Trực quan qua visualization, rõ topology, tốt cho LangGraph Studio/Platform | Pythonic, dễ viết/test, linh hoạt cho logic phức tạp |
| **Nhược điểm** | Verbose, khó refactor khi graph lớn | Khó visualize, ít tooling support |
| **Phù hợp** | Deploy lên Platform, team nhiều người, cần debug visual | Solo dev, iterate nhanh |

**Quyết định**: Tiếp tục dùng **Graph API** vì:
- Tooling tốt hơn (LangGraph Studio, visualization)
- Project đã dùng Graph API, migration không cần thiết
- Graph builder pattern đã có sẵn, extensible

---

## 8. Tham chiếu tài liệu

| Tài liệu | URL | Nội dung chính |
|-----------|-----|----------------|
| Workflows & Agents | https://docs.langchain.com/oss/python/langgraph/workflows-agents.md | 6 patterns: chaining, parallelization, routing, orchestrator-worker, evaluator-optimizer, agent |
| Multi-agent patterns | https://docs.langchain.com/oss/python/langchain/multi-agent/index.md | Subagents, Handoffs, Skills, Router + performance comparison |
| Subgraphs | https://docs.langchain.com/oss/python/langgraph/use-subgraphs.md | Subgraph communication, persistence modes, streaming |
| Thinking in LangGraph | https://docs.langchain.com/oss/python/langgraph/thinking-in-langgraph.md | 5-step process: nodes → state → build → wire → test |
| ACP Protocol | https://agentclientprotocol.com/get-started/introduction.md | IDE-agent protocol, stdio JSON-RPC, local/remote |
| Persistence | https://docs.langchain.com/oss/python/langgraph/persistence.md | Checkpointer, threads, durable execution |

---

## 9. Thứ tự triển khai đề xuất

### Phase 0: Chuẩn bị (không breaking changes)

1. Tạo `InterfaceProfile` dataclass + predefined profiles
2. Mở rộng `AgentRuntimeContext` thêm interface fields
3. Viết tests cho runtime context flow

### Phase 1: Shared Facade (core change)

1. Cập nhật `llm_node.py` — đọc `active_tools` + `system_prompt_override` từ context
2. Cập nhật `tool_node.py` — filter tools theo context
3. Cập nhật `AgentFacade.chat()` / `stream_chat()` — nhận `interface_profile` param
4. Cập nhật `AgentRuntimeProvider` — shared facade logic
5. Test: 1 facade, gọi với profiles khác nhau → verify tools + prompt khác

### Phase 2: Interface migration

1. `BaseMessengerBot` — inject facade + profile thay vì tự tạo
2. `TelegramBot` — dùng `TELEGRAM_PROFILE`
3. `DiscordBot` — dùng `DISCORD_PROFILE`
4. `ACPInterface` — dùng `ACP_PROFILE`
5. `DashboardInterface` — dùng `DASHBOARD_PROFILE`

### Phase 3: Enhancements

1. Transport/Protocol split cho messenger bots
2. ThreadManager cho cross-platform continuity
3. EventBus-driven notifications
4. ACP adapter layer

### Phase 4: Advanced patterns (khi cần)

1. Custom graph builders cho specific workflows
2. Subgraph composition
3. Human-in-the-loop (interrupt)
4. Evaluator-optimizer loops
