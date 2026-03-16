# Architecture

## Current State
- Package: `agent/` (NOT src/ layout)
- Entry point: `agent/__main__.py`
- Build system: Hatchling + uv
- Framework: LangGraph (Graph API / StateGraph)

## Layer Structure
```
interfaces/ → services/ → core/ → providers/
     ↓            ↓         ↓
   tools/    runtime/   instructions/
```

## Key Patterns
- AgentFacade: boundary between core graph and outer layers
- ServiceRegistry: singleton service locator (BEING REPLACED with ServiceProvider)
- BaseInterface → BaseMessengerBot: 2-level interface abstraction
- GraphBuilder registry: allows swapping graph topology
- RuntimeContext: request-scoped context via LangGraph context_schema
- LLM resolved at runtime in nodes (not at compile time)

## Refactoring Direction
- Replace ServiceRegistry with instance-based ServiceProvider
- Add InterfaceProfile for per-interface customization (tools, prompts)
- Shared AgentFacade (1 compiled graph) with dynamic tool filtering
- ToolRegistry with lazy loading
- Split large files (ACP 730 lines, BotManager 454, ProviderFactory 557)
