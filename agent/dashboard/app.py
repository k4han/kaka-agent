"""Dashboard App - FastAPI application for bot management dashboard"""

import asyncio
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from agent.config import settings
from agent.services.bot_manager import BotManager
from agent.services.config_store import ConfigStore
from agent.services.registry import ServiceRegistry

from .dependencies import require_auth
from .schemas import HealthResponse

# ===================== Dashboard App Factory =====================


def create_dashboard_app(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    working_dir: Optional[str] = None,
) -> FastAPI:
    """Create FastAPI dashboard application.

    Args:
        provider: Default LLM provider
        model: Default model name
        working_dir: Working directory

    Returns:
        FastAPI application
    """
    # Resolve working directory
    if working_dir is None:
        working_dir = str(Path.home() / "kaka-agent")

    # Get services (already initialized by __main__.py composition root)
    ServiceRegistry.get(ConfigStore)
    bot_manager = ServiceRegistry.get(BotManager)

    # Static files directory
    static_dir = Path(__file__).parent / "static"

    # Helper Functions can be removed as they are now handled by InterfaceRegistry

    # ===================== Lifespan Handler =====================

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Lifespan context manager for startup/shutdown events."""
        yield  # Application runs here

        # Collect checkpointers TRƯỚC khi stop bots (vì stop xóa instances)
        # Sử dụng public API thay vì truy cập private attributes
        checkpointers_to_close = bot_manager.get_all_checkpoints()

        # Trả lại trách nhiệm tắt các bot cho bot_manager và interface_registry
        # Tắt checkpointers
        closed = set()
        for cp in checkpointers_to_close:
            if id(cp) not in closed:
                try:
                    await cp.aclose()
                    closed.add(id(cp))
                except Exception:
                    pass
        if closed:
            print(f"💾 Flushed & closed {len(closed)} checkpointer(s)")

    # Create app with lifespan
    app = FastAPI(
        title="Kaka-Agent Dashboard",
        description="Web dashboard for managing AI agent and messenger bots",
        version="0.1.0",
        lifespan=lifespan,
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Mount static files if directory exists
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    # ===================== Health & Root =====================

    @app.get("/", response_class=HTMLResponse)
    async def root():
        """Serve dashboard HTML."""
        index_file = static_dir / "index.html"
        if index_file.exists():
            return FileResponse(index_file)
        return HTMLResponse(
            content="<h1>Dashboard</h1><p>Static files not found. Place index.html in static/</p>",
            status_code=200
        )

    @app.get("/health", response_model=HealthResponse)
    async def health():
        """Health check endpoint."""
        return HealthResponse(status="ok", version="0.1.0")

    # ===================== Sessions API (placeholder) =====================

    @app.get("/api/sessions", dependencies=[Depends(require_auth)])
    async def list_sessions():
        """List active chat sessions."""
        # TODO: Implement session listing
        return {"sessions": []}

    # ===================== Include Routers =====================

    from .routes import auth, bots, config, events, pairing, schedules

    # Configure bot routes with app context
    bots.configure(provider=provider, model=model, working_dir=working_dir)

    app.include_router(auth.router, prefix="/api/auth")
    app.include_router(config.router, prefix="/api/config", dependencies=[Depends(require_auth)])
    app.include_router(bots.router, prefix="/api/bots", dependencies=[Depends(require_auth)])
    app.include_router(schedules.router, prefix="/api/schedules", dependencies=[Depends(require_auth)])
    app.include_router(pairing.router, prefix="/api/pairing", dependencies=[Depends(require_auth)])
    app.include_router(events.router, prefix="/api/events", dependencies=[Depends(require_auth)])

    return app


def run_dashboard(
    host: Optional[str] = None,
    port: Optional[int] = None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    working_dir: Optional[str] = None,
):
    """Run the dashboard server.

    Args:
        host: Server host
        port: Server port
        provider: Default LLM provider
        model: Default model
        working_dir: Working directory
    """
    try:
        import uvicorn
    except ImportError:
        raise ImportError("uvicorn is required. Install with: pip install uvicorn")

    app = create_dashboard_app(
        provider=provider,
        model=model,
        working_dir=working_dir,
    )

    # Resolve host/port: argument > config.yaml > defaults in settings
    config_store = ServiceRegistry.get(ConfigStore)


    if host is None:
        host = config_store.get("dashboard.host", settings.dashboard.host)
    if port is None:
        port = config_store.get("dashboard.port", settings.dashboard.port)

    print(f"🚀 Starting Kaka-Agent Dashboard at http://{host}:{port}")

    # Windows: psycopg async yêu cầu SelectorEventLoop, không thể dùng ProactorEventLoop.
    # uvicorn.run() mặc định tạo ProactorEventLoop trên Windows, nên cần chạy thủ công
    # qua asyncio.run() với loop_factory để force SelectorEventLoop.
    if sys.platform == "win32":
        config = uvicorn.Config(app, host=host, port=port)
        server = uvicorn.Server(config)
        asyncio.run(
            server.serve(),
            loop_factory=asyncio.SelectorEventLoop,
        )
    else:
        uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_dashboard()
