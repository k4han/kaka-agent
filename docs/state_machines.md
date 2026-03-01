# Sơ Đồ State Machine — Kaka-Agent

Tài liệu mô tả các state machine cho từng thành phần chính trong dự án.

---

## 1. Application Lifecycle (`__main__.py`)

Vòng đời khởi động và tắt ứng dụng.

```mermaid
stateDiagram-v2
    [*] --> Initializing : asyncio.run(main())

    Initializing --> InitServices : init_services(agent_factory)
    InitServices --> ConfigureWorkDir : Chuyển working directory
    ConfigureWorkDir --> StartScheduler : scheduler.start()
    StartScheduler --> RegisterInterfaces : Đăng ký Dashboard, Bots

    RegisterInterfaces --> Running : asyncio.sleep(3600) loop
    Running --> Running : Chờ signal / KeyboardInterrupt

    Running --> GracefulShutdown : Ctrl+C / SIGINT / SIGTERM
    GracefulShutdown --> StopInterfaces : interface_registry.teardown_all()
    StopInterfaces --> StopBots : bot_manager.stop_all()
    StopBots --> StopScheduler : scheduler.stop()
    StopScheduler --> CloseCheckpointers : Flush & close checkpointers
    CloseCheckpointers --> CloseTerminalSessions : session_manager.close_all_sessions()
    CloseTerminalSessions --> [*] : Bye!
```

---

## 2. Agent Graph — LangGraph Workflow (`graphs/default.py`)

Topology: `START → llm_call ↔ tool_node → END`

```mermaid
stateDiagram-v2
    [*] --> llm_call : START (HumanMessage)

    llm_call --> tool_node : should_continue = có tool_calls
    llm_call --> [*] : should_continue = không có tool_calls (END)

    tool_node --> llm_call : Trả kết quả tool về LLM

    note right of llm_call
        LLM nhận messages + working_dir,
        trả về AIMessage (có hoặc không tool_calls)
    end note

    note right of tool_node
        Thực thi tool được LLM yêu cầu,
        trả về ToolMessage
    end note
```

### Stream Event Classification (`AgentFacade.classify_stream_event`)

```mermaid
stateDiagram-v2
    [*] --> CheckMessageType

    CheckMessageType --> ToolCall : AIMessage + có tool_calls
    CheckMessageType --> Final : AIMessage + không tool_calls
    CheckMessageType --> ToolResult : ToolMessage
    CheckMessageType --> Other : HumanMessage / unknown

    ToolCall --> [*] : ("tool_call", [tool_names])
    Final --> [*] : ("final", [])
    ToolResult --> [*] : ("tool_result", [tool_name])
    Other --> [*] : ("other", [])
```

---

## 3. BotManager (`services/bot_manager.py`)

Quản lý vòng đời của messenger bots (Telegram, Discord).

### BotStatus Enum

```
STOPPED → STARTING → RUNNING → STOPPING → STOPPED
                 ↘ ERROR
```

### State Machine chi tiết

```mermaid
stateDiagram-v2
    [*] --> Unregistered

    Unregistered --> Registered : register(name, factory)
    Registered --> Starting : start(name)

    Starting --> Running : bot ready sau 2s (hoạt động ổn định)
    Starting --> Error : bot crash trong 2s đầu / timeout (30s)

    Running --> Stopping : stop(name)
    Running --> Error : Exception trong _run_bot()

    Stopping --> Stopped : bot.stop() hoàn tất + cancel task
    Stopping --> Error : Timeout / Exception

    Error --> Starting : restart(name) hoặc start(name)
    Stopped --> Starting : start(name)

    Running --> Stopping : stop_all()

    note right of Running
        _run_bot() chờ bot ready via asyncio.Event
        (chờ 2s để đảm bảo không crash).
        Chỉ quản lý vòng đời độc lập,
        không auto-register vào InterfaceRegistry.
    end note
```

---

## 4. SchedulerService (`services/scheduler.py`)

Quản lý scheduled tasks với APScheduler + TaskStorage persistence.

### Service Lifecycle

```mermaid
stateDiagram-v2
    [*] --> NotStarted

    NotStarted --> Starting : start()
    Starting --> InitStorage : storage.start()
    InitStorage --> StartAPScheduler : APScheduler.start()
    StartAPScheduler --> RestoreJobs : _restore_jobs()
    RestoreJobs --> Running : Sẵn sàng nhận jobs

    Running --> Stopping : stop()
    Stopping --> ShutdownAPScheduler : APScheduler.shutdown()
    ShutdownAPScheduler --> StopStorage : storage.stop()
    StopStorage --> Stopped : is_started = False
    Stopped --> [*]
```

### Scheduled Job Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Created : add_job()

    Created --> Active : Lưu vào TaskStorage + đăng ký APScheduler
    Active --> Executing : APScheduler trigger (_execute_job)
    
    Executing --> Active : Job hoàn thành thành công
    Executing --> Active : Bị Timeout (>300s) hoặc Lỗi
    Executing --> Removed : (nếu là Once job) sau khi hoàn thành/lỗi

    Active --> Paused : toggle_job() (is_active=False)
    Paused --> Active : toggle_job() (is_active=True)

    Active --> Removed : remove_job() / force_remove_job()
    Paused --> Removed : force_remove_job()
    Removed --> [*]

    note right of Executing
        1. Lấy task từ storage
        2. asyncio.wait_for(agent.chat(...), 300s)
        3. Gửi notification qua notifier
        (Hủy nếu quá 5 phút)
    end note
```

---

## 5. InterfaceRegistry (`runtime/interface_registry.py`)

Quản lý vòng đời các giao diện (Dashboard, Telegram, Discord).

```mermaid
stateDiagram-v2
    [*] --> Empty : InterfaceRegistry()

    Empty --> HasInterfaces : register(name, interface)

    state HasInterfaces {
        [*] --> InterfaceStopped

        InterfaceStopped --> InterfaceStarting : start(name)
        InterfaceStarting --> InterfaceRunning : asyncio.create_task(interface.start())
        InterfaceStarting --> InterfaceStopped : Exception

        InterfaceRunning --> InterfaceStopping : stop(name)
        InterfaceStopping --> InterfaceStopped : interface.stop() + task.cancel()
    }

    HasInterfaces --> Empty : teardown_all()
```

### BaseInterface Contract

```mermaid
stateDiagram-v2
    [*] --> Stopped : is_running = False

    Stopped --> Running : start()
    Running --> Stopped : stop()

    Running --> HealthOK : health_check() → "ok"
    Stopped --> HealthStopped : health_check() → "stopped"
```

---

## 6. PairingService (`services/pairing.py`)

Flow liên kết kênh liên lạc (Telegram/Discord) với dashboard.

```mermaid
stateDiagram-v2
    [*] --> NoPairCode

    NoPairCode --> CodeGenerated : generate_code(channel)

    CodeGenerated --> Verifying : User gửi /pair <code>
    Verifying --> PairSuccess : verify_code() ✓ (code đúng + chưa expired)
    Verifying --> PairFailed : Code sai hoặc hết hạn

    PairSuccess --> Paired : _save_paired_user()
    PairFailed --> NoPairCode : Code bị xóa nếu expired
    PairFailed --> CodeGenerated : Code vẫn còn active

    CodeGenerated --> Expired : TTL hết (5 phút)
    Expired --> NoPairCode : _cleanup_expired()

    Paired --> Unpaired : unpair(channel, chat_id)
    Unpaired --> NoPairCode

    note right of CodeGenerated
        Code 6 số, lưu in-memory
        TTL = code_ttl_seconds (mặc định 300s)
    end note

    note right of Paired
        Paired user lưu persistent
        trong SecretStore (SQLite)
    end note
```

---

## 7. AuthService (`services/auth.py`)

Xác thực dashboard qua JWT token.

### Login Flow

```mermaid
stateDiagram-v2
    [*] --> CheckRateLimit : login(username, password)

    CheckRateLimit --> Locked : Quá nhiều lần thử
    CheckRateLimit --> RecordAttempt : Được phép thử

    Locked --> [*] : {ok: false, error: "locked", locked_until: N}

    RecordAttempt --> VerifyPassword : user_store.verify_password()
    VerifyPassword --> LoginFailed : Password sai
    VerifyPassword --> LoginSuccess : Password đúng

    LoginFailed --> [*] : {ok: false, error: "sai mật khẩu"}

    LoginSuccess --> ClearAttempts : Xóa login_attempts
    ClearAttempts --> CreateToken : create_token(user_id, username, role)
    CreateToken --> [*] : {ok: true, token: "JWT...", must_change_password: bool}
```

### Rate Limiting

```mermaid
stateDiagram-v2
    [*] --> Unlocked : _locked_until = 0

    Unlocked --> Unlocked : login attempt (count < max)
    Unlocked --> LockedOut : attempts >= max_login_attempts

    LockedOut --> Unlocked : lockout_duration hết hạn
    LockedOut --> LockedOut : Thử login khi đang locked
```

---

## 8. Terminal Session — BashToolkit (`tools/bash.py`)

Quản lý các phiên terminal cho agent.

```mermaid
stateDiagram-v2
    [*] --> NoSession

    NoSession --> SessionCreated : create_session(working_dir)
    NoSession --> SessionCreated : execute_command() (auto-create)

    SessionCreated --> Running : subprocess.Popen (PowerShell/bash)

    Running --> Executing : execute_command(session_id, command)
    Executing --> Running : Output trả về (stdout/stderr)
    Executing --> Running : Timeout → trả output hiện có

    Running --> ReadingOutput : get_session_output()
    ReadingOutput --> Running : Trả output từ queue

    Running --> Closing : close_session(session_id)
    Closing --> Closed : Kill process + child processes

    Running --> Closed : close_all_sessions()
    Closed --> [*]

    note right of Running
        Mỗi session có:
        - subprocess.Popen process
        - output_queue (stdout)
        - error_queue (stderr)
        - reader threads
    end note
```

---

## 9. Service Container — Thứ Tự Khởi Tạo (`services/container.py`)

```mermaid
stateDiagram-v2
    [*] --> CheckExisting : init_services()

    CheckExisting --> AlreadyInit : ServiceRegistry.has(EventBus) = True
    AlreadyInit --> [*] : Skip

    CheckExisting --> Layer0 : Chưa init

    Layer0 --> EventBus_Init : EventBus()
    EventBus_Init --> ConfigStore_Init : ConfigStore()
    ConfigStore_Init --> SecretStore_Init : SecretStore(db_path)

    SecretStore_Init --> WireStores : config↔secret late-binding
    WireStores --> Migration : secret_store.start(migrate_data)
    Migration --> ReloadConfig : config_store.load()

    ReloadConfig --> Layer1 : UserStore, AuthService, PairingService

    Layer1 --> Layer2 : InterfaceRegistry, BotManager, Scheduler
    Layer2 --> Register : ServiceRegistry.register(all)
    Register --> [*] : Container initialized
```

---

## 10. EventBus — Pub/Sub (`services/event_bus.py`)

```mermaid
stateDiagram-v2
    [*] --> Idle : EventBus()

    Idle --> HasSubscribers : subscribe()

    state HasSubscribers {
        [*] --> Waiting

        Waiting --> Broadcasting : publish(event)
        Broadcasting --> Waiting : Event đẩy vào tất cả queues
        Broadcasting --> CleanupDead : Queue bị full → remove subscriber
        CleanupDead --> Waiting
    }

    HasSubscribers --> Idle : unsubscribe(all)

    note right of HasSubscribers
        Mỗi SSE connection = 1 subscriber
        Queue maxsize = 100
        Dead subscribers tự cleanup
    end note
```

---

## Tổng Quan Kiến Trúc — Luồng Tương Tác

```mermaid
flowchart TB
    User([User]) --> Interface["Interface\n(Dashboard/Telegram/Discord/CLI)"]
    Interface --> |"register/start"| IR["InterfaceRegistry"]
    Interface --> |"message"| Facade["AgentFacade"]
    Facade --> |"invoke/stream"| Graph["Agent Graph\n(llm_call ↔ tool_node)"]
    Graph --> |"tool calls"| Tools["Tools\n(Bash/File/Web/Code/...)"]

    Dashboard["Dashboard"] --> |"login"| Auth["AuthService"]
    Dashboard --> |"pair"| Pairing["PairingService"]
    Dashboard --> |"bot control"| BotMgr["BotManager"]
    Dashboard --> |"schedule"| Scheduler["SchedulerService"]

    BotMgr --> |"status events"| EB["EventBus"]
    Scheduler --> |"schedule events"| EB
    EB --> |"SSE stream"| Dashboard

    Scheduler --> |"execute job"| Facade
    BotMgr --> |"manage bots"| IR

    subgraph Persistence
        CP["Checkpointer\n(SQLite/Postgres)"]
        SS["SecretStore"]
        CS["ConfigStore"]
        TS["TaskStorage"]
    end

    Graph --> CP
    Auth --> SS
    Pairing --> SS
    Scheduler --> TS
```
