# Kế hoạch cải thiện kiến trúc dự án Kaka-Agent

## 📋 Tóm tắt phân tích

### Các vấn đề kiến trúc hiện tại

| Layer | Vấn đề | Mức độ |
|-------|---------|---------|
| **Core Layer** | AgentFacade làm quá nhiều việc (368 dòng) | Cao |
| **Core Layer** | Graph logic quá đơn giản, thiếu extensibility | Trung bình |
| **Core Layer** | Checkpointer 16KB trong 1 file | Trung bình |
| **Services Layer** | BotManager 454 dòng, quá phức tạp | Cao |
| **Services Layer** | ServiceRegistry dùng singleton pattern, khó test | Cao |
| **Tools Layer** | Load tất cả tools cùng lúc, không lazy loading | Trung bình |
| **Tools Layer** | Không thể add/remove tools sau khi khởi tạo Facade | Cao |
| **Providers Layer** | Factory 557 dòng, quá lớn | Trung bình |
| **Providers Layer** | Hardcoded specs, khó mở rộng | Trung bình |
| **Interfaces Layer** | ACP Interface 730 dòng, quá lớn | Cao |
| **Config Layer** | Phân tán giữa settings, ConfigStore, SecretStore | Trung bình |

---

## 🎯 Mục tiêu thiết kế lại

1. **Single Responsibility** - Mỗi class/module chỉ làm một việc
2. **Dependency Injection** - Thay thế singleton bằng DI
3. **Lazy Loading** - Load tools/providers khi cần
4. **Plugin Architecture** - Dễ dàng thêm mới components
5. **Testability** - Dễ dàng viết unit tests
6. **Separation of Concerns** - Tách biệt rõ ràng các layer

---

## 🏗️ Thiết kế lại từng Layer

### 1. Core Layer

#### Hiện tại:
```
agent/core/
├── __init__.py
├── facade.py         # 368 dòng - QUÁ LỚN
├── graph.py         # 74 dòng - quá đơn giản
├── graph_types.py   # 325 dòng
├── checkpointer.py  # 15,660 dòng - QUÁ LỚN
├── llm_cache.py     # 1,686 dòng
├── runtime_context.py
├── nodes/
│   ├── llm_node.py
│   └── tool_node.py
└── state/
    └── agent_state.py
```

#### Đề xuất:
```
agent/core/
├── __init__.py
│
├── agent.py                    # ĐỔI TÊN: create_agent() chính
├── agent_builder.py           # MỚI: Builder pattern cho agent
├── agent_config.py            # MỚI: Config dataclass cho agent
│
├── runtime/
│   ├── __init__.py
│   ├── context.py             # ĐỔI TÊN: runtime_context.py
│   └── checkpoint.py          # TÁCH: từ checkpointer.py
│
├── graph/
│   ├── __init__.py
│   ├── builder.py             # Graph builder interface
│   ├── default.py            # Default implementation
│   ├── nodes/
│   │   ├── __init__.py
│   │   ├── base.py            # Base node class
│   │   ├── llm.py
│   │   └── tool.py
│   └── state/
│       ├── __init__.py
│       └── agent_state.py
│
├── llm/
│   ├── __init__.py
│   ├── cache.py               # TÁCH: llm_cache.py
│   └── factory.py             # MỚI: LLM factory
│
└── facade/
    ├── __init__.py
    ├── interface.py          # MỚI: Abstract facade interface
    ├── default.py            # MỚI: Default implementation
    └── async_adapter.py      # MỚI: Async wrapper
```

#### Chi tiết thay đổi:

**a) AgentBuilder (MỚI)**
```python
# Mới: Cho phép cấu hình linh hoạt
class AgentBuilder:
    def __init__(self):
        self._tools: List[BaseTool] = []
        self._llm: BaseChatModel = None
        self._system_prompt: str = None
        self._checkpointer = None
    
    def with_tools(self, tools: List[BaseTool]) -> "AgentBuilder":
        self._tools = tools
        return self
    
    def with_llm(self, llm: BaseChatModel) -> "AgentBuilder":
        self._llm = llm
        return self
    
    def with_checkpointer(self, checkpointer) -> "AgentBuilder":
        self._checkpointer = checkpointer
        return self
    
    def build(self) -> CompiledStateGraph:
        # Build graph với config
```

**b) Facade Interface (MỚI)**
```python
# Mới: Abstract interface cho facade
class AgentBackend(Protocol):
    async def chat(self, message: str, thread_id: str, **kwargs) -> str: ...
    async def stream(self, message: str, thread_id: str, **kwargs) -> AsyncGenerator: ...
    async def clear_history(self, thread_id: str) -> bool: ...

class AgentFacade:
    def __init__(self, backend: AgentBackend):
        self._backend = backend
```

---

### 2. Services Layer

#### Hiện tại:
```
agent/services/
├── __init__.py
├── container.py          # 92 dòng
├── registry.py           # Singleton registry - KHÓ TEST
├── bot_manager.py       # 454 dòng - QUÁ LỚN
├── event_bus.py         # 2,251 dòng
├── config_store.py      # 9,744 dòng
├── secret_store.py      # 6,644 dòng
├── user_store.py        # 11,028 dòng
├── auth.py              # 4,787 dòng
├── pairing.py           # 6,623 dòng
├── scheduler.py         # 18,069 dòng
├── scheduler_storage.py # 17,164 dòng
└── agent_runtime.py     # 2,648 dòng
```

#### Đề xuất:
```
agent/services/
├── __init__.py
│
├── container.py              # Giữ nguyên - DI container
├── container_v2.py          # MỚI: Thay thế bằng DI thuần
│
├── registry/
│   ├── __init__.py
│   ├── base.py               # MỚI: Protocol/Interface
│   └── service_locator.py    # MỚI: Thay thế registry.py
│
├── lifecycle/
│   ├── __init__.py
│   ├── interface_registry.py # MỚI: Tách từ InterfaceRegistry
│   └── bot_lifecycle.py     # MỚI: Tách từ bot_manager
│
├── storage/
│   ├── __init__.py
│   ├── config_store.py      # Giữ nguyên
│   ├── secret_store.py      # Giữ nguyên
│   ├── user_store.py        # Giữ nguyên
│   └── scheduler_storage.py # Giữ nguyên
│
├── auth/
│   ├── __init__.py
│   ├── auth_service.py      # Giữ nguyên
│   ├── pairing_service.py  # Giữ nguyên
│   └── session.py           # MỚI: Session management
│
├── scheduler/
│   ├── __init__.py
│   ├── scheduler.py         # Giữ nguyên
│   ├── job.py               # MỚI: Job definitions
│   └── trigger.py          # MỚI: Trigger types
│
├── messaging/
│   ├── __init__.py
│   ├── event_bus.py        # Giữ nguyên
│   ├── events.py           # MỚI: Event definitions
│   └── pub_sub.py          # MỚI: Pub/Sub abstraction
│
└── agent/
    ├── __init__.py
    └── runtime.py          # ĐỔI TÊN: agent_runtime.py
```

#### Chi tiết thay đổi:

**a) Service Locator thay thế ServiceRegistry**
```python
# Mới: Protocol-based, dễ mock
class ServiceContainer(Protocol):
    def get_config_store(self) -> ConfigStore: ...
    def get_secret_store(self) -> SecretStore: ...

# Thay thế singleton
class AppContainer:
    def __init__(self, config: AppConfig):
        self._config_store = ConfigStore(config)
        self._secret_store = SecretStore()
        ...
    
    def get_config_store(self) -> ConfigStore:
        return self._config_store
```

**b) BotLifecycle tách biệt**
```python
# Mới: Tách BotManager thành nhiều class nhỏ
class BotRegistry:
    """Registry các bot factories"""
    def register(self, name: str, factory: BotFactory): ...
    def get(self, name: str) -> BotFactory: ...

class BotLifecycle:
    """Quản lý lifecycle của một bot"""
    async def start(self, name: str): ...
    async def stop(self, name: str): ...
    async def restart(self, name: str): ...

class BotManager:
    """Coordination layer"""
    def __init__(
        self,
        registry: BotRegistry,
        lifecycle: BotLifecycle,
        event_bus: EventBus
    ):
```

---

### 3. Tools Layer

#### Hiện tại:
```
agent/tools/
├── __init__.py
├── loader.py              # Load tất cả tools - KHÔNG LAZY
├── code.py                # 14,001 dòng
├── gmail.py               # 6,761 dòng
├── schedule.py            # 11,661 dòng
├── skill.py               # 1,933 dòng
├── bash_tools/
├── file_ops/
├── tasks/
└── web_tools/
```

#### Đề xuất:
```
agent/tools/
├── __init__.py
│
├── registry.py            # MỚI: Tool registry với lazy loading
├── base.py                # MỚI: BaseToolkit abstract class
├── config.py              # MỚI: Tool config
│
├── toolkits/
│   ├── __init__.py
│   ├── base.py            # MỚI: Abstract toolkit
│   ├── file.py            # ĐỔI TÊN: file_ops
│   ├── bash.py            # ĐỔI TÊN: bash_tools
│   ├── web.py             # ĐỔI TÊN: web_tools
│   ├── task.py            # ĐỔI TÊN: tasks
│   ├── schedule.py        # Giữ nguyên
│   ├── skill.py           # Giữ nguyên
│   └── code.py            # Giữ nguyên
│
├── loader.py              # Cập nhật: dùng registry
└── loader_async.py        # MỚI: Async tool loader
```

#### Chi tiết thay đổi:

**a) Tool Registry với Lazy Loading**
```python
# Mới: Lazy loading tools
class ToolRegistry:
    def __init__(self):
        self._toolkits: Dict[str, Type[BaseToolkit]] = {}
        self._instances: Dict[str, BaseToolkit] = {}
        self._enabled: Set[str] = set()
    
    def register(self, name: str, toolkit_class: Type[BaseToolkit]):
        """Đăng ký toolkit class (không instantiate)"""
        self._toolkits[name] = toolkit_class
    
    def enable(self, name: str):
        """Enable một toolkit (lazy instantiate)"""
        self._enabled.add(name)
        if name not in self._instances:
            self._instances[name] = self._toolkits[name]()
    
    def get_tools(self, names: List[str] = None) -> List[BaseTool]:
        """Get tools từ enabled toolkits"""
        tools = []
        for name in (names or self._enabled):
            if name in self._instances:
                tools.extend(self._instances[name].get_tools())
        return tools
```

**b) Dynamic Tool Addition**
```python
# Mới: Add/remove tools sau khi agent đã build
class DynamicAgentBuilder(AgentBuilder):
    def add_toolkit(self, toolkit: BaseToolkit) -> "DynamicAgentBuilder":
        self._tools.extend(toolkit.get_tools())
        return self
    
    def remove_toolkit(self, toolkit_name: str) -> "DynamicAgentBuilder":
        # Remove tools by name pattern
        return self
    
    def rebuild(self):
        """Rebuild agent với tools mới"""
```

---

### 4. Providers Layer

#### Hiện tại:
```
agent/providers/
├── __init__.py
└── factory.py    # 557 dòng - QUÁ LỚN
```

#### Đề xuất:
```
agent/providers/
├── __init__.py
│
├── base.py               # MỚI: Provider abstract class/Protocol
├── registry.py           # MỚI: Provider registry
├── factory.py            # Cập nhật: dùng registry
│
├── specs/
│   ├── __init__.py
│   ├── base.py           # MỚI: ProviderSpec base
│   ├── builtin.py        # MỚI: Builtin providers
│   └── custom.py         # MỚI: Custom provider support
│
├── impl/
│   ├── __init__.py
│   ├── openai.py         # MỚI: OpenAI-compatible
│   ├── google.py         # MỚI: Google Gemini
│   ├── litellm.py        # MỚI: LiteLLM wrapper
│   └── anthropic.py     # MỚI: Anthropic
│
└── config.py             # MỚI: Provider config models
```

#### Chi tiết thay đổi:

**a) Provider Registry**
```python
# Mới: Extensible provider system
class ProviderSpec(BaseModel):
    provider_id: str
    display_name: str
    default_model: str
    models: List[str]
    base_url: Optional[str]
    factory: Optional[Callable]  # Optional custom factory

class ProviderRegistry:
    def __init__(self):
        self._specs: Dict[str, ProviderSpec] = {}
        self._factories: Dict[str, Callable] = {}
    
    def register(self, spec: ProviderSpec):
        self._specs[spec.provider_id] = spec
    
    def get(self, provider_id: str) -> ProviderSpec:
        return self._specs[provider_id]
    
    def create_llm(self, provider_id: str, model: str) -> BaseChatModel:
        spec = self._specs[provider_id]
        factory = self._factories.get(provider_id, default_factory)
        return factory(model, spec.config)
```

---

### 5. Interfaces Layer

#### Hiện tại:
```
agent/interfaces/
├── __init__.py
├── base.py               # 803 dòng
├── acp/
│   └── interface.py      # 730 dòng - QUÁ LỚN
├── api/
├── chatbot/
├── cli/
└── messenger/
    ├── base.py
    ├── telegram/
    └── discord/
```

#### Đề xuất:
```
agent/interfaces/
├── __init__.py
│
├── base.py               # Cập nhật: Interface protocol rõ ràng
│
├── http/
│   ├── __init__.py
│   ├── server.py         # MỚI: HTTP server abstraction
│   ├── router.py         # MỚI: Router abstraction
│   ├── middleware.py     # MỚI: Middleware abstraction
│   └── app.py           # ĐỔI TÊN: api/interface.py
│       (FastAPI app chính)
│
├── protocol/
│   ├── __init__.py
│   ├── acp/
│   │   ├── __init__.py
│   │   ├── protocol.py  # MỚI: ACP protocol handler
│   │   ├── session.py   # MỚI: Session management
│   │   └── routes.py   # TÁCH: từ interface.py
│   │
│   └── ws.py            # MỚI: WebSocket support
│
├── messenger/
│   ├── __init__.py
│   ├── base.py
│   ├── protocol.py      # MỚI: Messenger protocol abstraction
│   ├── telegram/
│   └── discord/
│
├── chat/
│   ├── __init__.py
│   ├── base.py
│   └── gradio.py        # Chatbot interface
│
└── cli/
    └── interface.py
```

#### Chi tiết thay đổi:

**a) ACP Protocol Handler (Tách từ 730 dòng)**
```python
# Mới: Tách ACP thành nhiều module nhỏ
class ACPProtocol:
    """ACP protocol handler - session management"""
    def create_session(self, cwd: str) -> ACPSession: ...
    def get_session(self, session_id: str) -> ACPSession: ...

class ACPSession:
    """Một ACP session"""
    def __init__(self, session_id: str, cwd: str):
        self._id = session_id
        self._cwd = cwd
        self._model = None
        self._provider = None
    
    async def prompt(self, text: str) -> AsyncGenerator[ProtocolEvent]: ...

class ACPRouter:
    """FastAPI routes cho ACP"""
    def __init__(self, protocol: ACPProtocol):
        self._protocol = protocol
    
    def register(self, app: FastAPI):
        app.add_api_route("/acp/sessions", self.create_session)
        ...
```

---

### 6. Dashboard

#### Hiện tại:
```
agent/dashboard/
├── app.py
├── interface.py
├── dependencies.py
├── schemas.py
├── routes/
│   ├── auth.py
│   ├── bots.py
│   ├── chat.py
│   ├── config.py
│   ├── events.py
│   ├── pairing.py
│   ├── providers.py
│   └── schedules.py
└── static/
    ├── index.html      # 53,908 chars - QUÁ LỚN
    ├── css/style.css
    └── js/app.js       # 45,919 chars
```

#### Đề xuất:
```
agent/dashboard/
├── __init__.py
│
├── app.py              # FastAPI app chính
├── config.py           # MỚI: Dashboard config
├── state.py           # MỚI: Dashboard state management
│
├── ui/
│   ├── __init__.py
│   ├── handler.py     # MỚI: UI event handlers
│   └── components.py  # MỚI: Reusable components
│
├── routes/
│   ├── __init__.py
│   ├── base.py        # MỚI: Base route handler
│   ├── auth.py
│   ├── bots.py
│   ├── chat.py
│   ├── config.py
│   ├── events.py
│   ├── pairing.py
│   ├── providers.py
│   └── schedules.py
│
└── static/            # Giữ nguyên nhưng nên extract ra riêng
    ├── index.html     # Nên tách thành template
    ├── css/
    └── js/
```

**Lưu ý**: Static files nên được serve từ một package riêng hoặc build process riêng.

---

### 7. Config Layer

#### Hiện tại:
- `agent/config.py` - Settings defaults
- `ConfigStore` - Runtime config từ YAML
- `SecretStore` - Sensitive data

#### Đề xuất:
```
agent/config/
├── __init__.py
│
├── settings.py         # Base settings (từ agent/config.py)
├── defaults.py         # Default values
│
├── models/
│   ├── __init__.py
│   ├── agent.py        # Agent config
│   ├── provider.py     # Provider config
│   ├── bot.py          # Bot config
│   ├── dashboard.py    # Dashboard config
│   └── scheduler.py    # Scheduler config
│
├── loader.py           # MỚI: Config loader abstraction
├── validator.py        # MỚI: Config validation
│
└── sources/
    ├── __init__.py
    ├── env.py          # Environment variables
    ├── yaml.py         # YAML file
    ├── secret.py       # Secret store
    └── merge.py        # MỚI: Merge strategies
```

---

## 📁 Cấu trúc thư mục mới đề xuất

```
kaka-agent/
├── .env.example
├── pyproject.toml
├── uv.lock
├── README.md
│
├── src/
│   └── kaka_agent/           # Package chính
│       ├── __init__.py
│       ├── __main__.py
│       │
│       ├── config/           # Cấu hình
│       │
│       ├── core/             # Agent Core
│       │   ├── agent.py
│       │   ├── agent_builder.py
│       │   ├── runtime/
│       │   ├── graph/
│       │   └── llm/
│       │
│       ├── services/         # Services Layer
│       │   ├── container.py
│       │   ├── registry/
│       │   ├── lifecycle/
│       │   ├── storage/
│       │   ├── auth/
│       │   ├── scheduler/
│       │   └── messaging/
│       │
│       ├── tools/            # Tools Layer
│       │   ├── registry.py
│       │   ├── base.py
│       │   └── toolkits/
│       │
│       ├── providers/        # Providers Layer
│       │   ├── base.py
│       │   ├── registry.py
│       │   ├── specs/
│       │   └── impl/
│       │
│       ├── interfaces/       # Interfaces Layer
│       │   ├── base.py
│       │   ├── http/
│       │   ├── protocol/
│       │   ├── messenger/
│       │   ├── chat/
│       │   └── cli/
│       │
│       ├── dashboard/        # Dashboard (giữ nguyên)
│       │   ├── app.py
│       │   ├── routes/
│       │   └── static/
│       │
│       └── utils/            # Utilities
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
│
├── docs/
│
└── scripts/
```

---

## 🔄 Kế hoạch Migration

### Phase 1: Foundation (Tuần 1-2)
1. Tạo `src/kaka_agent/` package structure
2. Di chuyển config layer
3. Thiết kế lại Service Container với DI

### Phase 2: Core (Tuần 3-4)
1. Tách AgentFacade thành các class nhỏ hơn
2. Implement AgentBuilder
3. Tách Checkpointer

### Phase 3: Tools (Tuần 5)
1. Implement ToolRegistry với lazy loading
2. Update Tools để implement BaseToolkit

### Phase 4: Providers (Tuần 6)
1. Tách ProviderFactory thành registry
2. Implement plugin system cho providers

### Phase 5: Interfaces (Tuần 7-8)
1. Tách ACP Interface thành modules nhỏ
2. Refactor other interfaces

### Phase 6: Integration (Tuần 9)
1. Tích hợp tất cả components
2. Tests và bug fixes

---

## ⚠️ Lưu ý Migration

1. **Backward Compatibility**: Giữ cùng API entry points
2. **Gradual Migration**: Di chuyển từng layer một
3. **Feature Flags**: Cho phép bật/tắt new architecture
4. **Testing**: Viết tests cho từng module mới
5. **Documentation**: Cập nhật docs cho mỗi thay đổi

---

## ✅ Kết luận

Việc tái cấu trúc sẽ mang lại:

| Benefit | Impact |
|---------|--------|
| Dễ maintain | Cao |
| Dễ test | Cao |
| Dễ extend | Cao |
| Lazy loading | Trung bình |
| Better performance | Trung bình |
| Plugin architecture | Cao |

**Khuyến nghị**: Thực hiện tuần tự theo từng phase, giữ backward compatibility trong suốt quá trình migration.
