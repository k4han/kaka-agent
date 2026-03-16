"""Dashboard App - FastAPI application for bot management dashboard"""

import asyncio
import sys
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from agent.config import settings
from agent.services.config_store import ConfigStore
from agent.services.provider import services

from .dependencies import require_auth
from .schemas import HealthResponse

# ===================== Dashboard App Factory =====================


def setup_dashboard_routes(
    app: FastAPI,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    working_dir: Optional[str] = None,
    chat_facade=None,
    interface_profile: Optional[dict] = None,
) -> None:
    """Setup dashboard routes and static files on an existing FastAPI app.

    Args:
        app: The FastAPI application to mount routes onto.
        provider: Default LLM provider
        model: Default model name
        working_dir: Working directory
        chat_facade: Shared AgentFacade instance for dashboard chat
    """
    # Resolve working directory
    if working_dir is None:
        working_dir = str(Path.home() / "kaka-agent")

    # Static files directory
    static_dir = Path(__file__).parent / "static"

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

    from .routes import auth, bots, chat, config, events, pairing, providers, schedules

    # Configure bot routes with app context
    bots.configure(provider=provider, model=model, working_dir=working_dir)
    chat.configure(chat_facade, interface_profile=interface_profile)

    app.include_router(auth.router, prefix="/api/auth")
    app.include_router(config.router, prefix="/api/config", dependencies=[Depends(require_auth)])
    app.include_router(providers.router, prefix="/api/providers", dependencies=[Depends(require_auth)])
    app.include_router(bots.router, prefix="/api/bots", dependencies=[Depends(require_auth)])
    app.include_router(chat.router, prefix="/api/chat", dependencies=[Depends(require_auth)])
    app.include_router(schedules.router, prefix="/api/schedules", dependencies=[Depends(require_auth)])
    app.include_router(pairing.router, prefix="/api/pairing", dependencies=[Depends(require_auth)])
    app.include_router(events.router, prefix="/api/events", dependencies=[Depends(require_auth)])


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

    from agent.dashboard.interface import DashboardInterface
    from agent.interfaces.api.interface import ApiInterface

    # Khởi tạo ApiInterface thay cho FastAPI trực tiếp
    api_interface = ApiInterface(host=host, port=port)

    # Khởi tạo DashboardInterface và gắn routes vào
    dashboard = DashboardInterface(
        app=api_interface.app,
        provider=provider,
        model=model,
        working_dir=working_dir,
    )

    # Resolve host/port: argument > config.yaml > defaults in settings
    config_store = services.get(ConfigStore)


    if host is None:
        host = config_store.get("dashboard.host", settings.dashboard.host)
    if port is None:
        port = config_store.get("dashboard.port", settings.dashboard.port)

    print(f"🚀 Starting Kaka-Agent Dashboard at http://{host}:{port}")

    # Windows: psycopg async yêu cầu SelectorEventLoop, không thể dùng ProactorEventLoop.
    # uvicorn.run() mặc định tạo ProactorEventLoop trên Windows, nên cần chạy thủ công
    # qua asyncio.run() với loop_factory để force SelectorEventLoop.
    if sys.platform == "win32":
        config = uvicorn.Config(api_interface.app, host=api_interface.host, port=api_interface.port)
        server = uvicorn.Server(config)
        asyncio.run(
            server.serve(),
            loop_factory=asyncio.SelectorEventLoop,
        )
    else:
        uvicorn.run(api_interface.app, host=api_interface.host, port=api_interface.port)


if __name__ == "__main__":
    run_dashboard()
