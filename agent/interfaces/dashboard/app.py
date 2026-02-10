"""Dashboard App - FastAPI application for bot management dashboard"""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agent.services.auth import get_auth_service
from agent.services.bot_manager import BotStatus, get_bot_manager
from agent.services.config_store import get_config_store
from agent.services.event_bus import Event, get_event_bus
from agent.services.pairing import get_pairing_service
from agent.config import settings

# ===================== Pydantic Models =====================


class LoginRequest(BaseModel):
    """Login request."""
    password: str


class ChangePasswordRequest(BaseModel):
    """Change password request."""
    old_password: str
    new_password: str


class ConfigUpdateRequest(BaseModel):
    """Request model for config updates."""
    key: str
    value: Any


class BotActionResponse(BaseModel):
    """Response model for bot actions."""
    name: str
    status: str
    error: Optional[str] = None
    message: str


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    version: str


class ScheduleCreateRequest(BaseModel):
    """Request model for creating a schedule."""
    user_id: str = "dashboard"
    interface_type: str = "telegram"
    chat_id: str = ""
    task: str
    schedule_type: str  # "cron", "interval", "once"
    schedule_params: dict  # {"hour": 8, "minute": 0} / {"minutes": 30} / {"delay_minutes": 5}
    description: str = ""


# ===================== Auth Dependency =====================


async def require_auth(session_token: Optional[str] = Cookie(None)):
    """FastAPI dependency — require valid JWT session token."""
    if not session_token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    auth = get_auth_service()
    payload = auth.verify_token(session_token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    return payload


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

    # Get services
    config_store = get_config_store()
    bot_manager = get_bot_manager()

    # Static files directory
    static_dir = Path(__file__).parent / "static"

    # ===================== Helper Functions =====================

    async def _register_and_start_bot(name: str, token: str):
        """Register and start a bot."""
        try:
            if name == "telegram":
                from agent.interfaces.messenger.telegram import create_telegram_bot
                bot_manager.register(
                    name,
                    create_telegram_bot,
                    token=token,
                    provider=provider,
                    model=model,
                    working_dir=working_dir,
                )
            elif name == "discord":
                from agent.interfaces.messenger.discord import create_discord_bot
                bot_manager.register(
                    name,
                    create_discord_bot,
                    token=token,
                    provider=provider,
                    model=model,
                    working_dir=working_dir,
                )
            else:
                print(f"⚠️ Unknown bot type: {name}")
                return

            await bot_manager.start(name)
            print(f"✅ Bot '{name}' started automatically")
        except Exception as e:
            print(f"❌ Failed to auto-start bot '{name}': {e}")

    # ===================== Lifespan Handler =====================

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Lifespan context manager for startup/shutdown events."""
        # Startup: Start scheduler service
        from agent.services.scheduler import get_scheduler

        scheduler = get_scheduler()
        try:
            await scheduler.start()
            print("⏰ Scheduler service started")
        except Exception as e:
            print(f"⚠️ Failed to start scheduler: {e}")

        # Startup: Auto-start enabled bots
        bots_config = config_store.get("bots", {})

        for bot_name, bot_config in bots_config.items():
            if isinstance(bot_config, dict):
                enabled = bot_config.get("enabled", False)
                token = bot_config.get("token", "")

                if enabled and token:
                    print(f"🤖 Auto-starting {bot_name} bot...")
                    await _register_and_start_bot(bot_name, token)

        yield  # Application runs here

        # Collect checkpointers TRƯỚC khi stop bots (vì stop xóa instances)
        from agent.core.checkpointer import HybridSqliteSaver

        checkpointers_to_close: list = []
        for name, bot in list(bot_manager._bot_instances.items()):
            cp = getattr(getattr(bot, "_agent", None), "checkpointer", None)
            if cp and isinstance(cp, HybridSqliteSaver):
                checkpointers_to_close.append(cp)

        # Shutdown: Stop all bots
        await bot_manager.stop_all()
        print("👋 All bots stopped")

        # Shutdown: Stop scheduler
        try:
            await scheduler.stop()
            print("⏰ Scheduler service stopped")
        except Exception:
            pass

        # Close checkpointers — flush WAL → main DB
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

    # ===================== Auth API =====================

    @app.get("/api/auth/status")
    async def auth_status(session_token: Optional[str] = Cookie(None)):
        """Check current auth status (public — no auth required)."""
        auth = get_auth_service()
        authenticated = False
        if session_token:
            payload = auth.verify_token(session_token)
            authenticated = payload is not None
        return {
            "authenticated": authenticated,
            "must_change_password": auth.must_change_password if authenticated else False,
        }

    @app.post("/api/auth/login")
    async def login(request: LoginRequest, response: Response):
        """Login with password. Sets HttpOnly session cookie."""
        auth = get_auth_service()
        result = auth.login(request.password)

        if not result["ok"]:
            # Audit event
            event_bus = get_event_bus()
            await event_bus.publish(Event(
                type="audit",
                data={"action": "login_failed", "reason": result["error"]},
            ))
            raise HTTPException(status_code=401, detail=result["error"])

        # Set HttpOnly cookie
        response.set_cookie(
            key="session_token",
            value=result["token"],
            httponly=True,
            samesite="lax",
            max_age=settings.auth.session_expiry,
            path="/",
        )

        # Audit event
        event_bus = get_event_bus()
        await event_bus.publish(Event(
            type="audit",
            data={"action": "login_success"},
        ))

        return {
            "ok": True,
            "must_change_password": result["must_change_password"],
        }

    @app.post("/api/auth/change-password")
    async def change_password(
        request: ChangePasswordRequest,
        response: Response,
        _auth: dict = Depends(require_auth),
    ):
        """Change admin password. Requires valid session."""
        auth = get_auth_service()

        if len(request.new_password) < settings.auth.password_min_length:
            raise HTTPException(
                status_code=400,
                detail=f"Mật khẩu mới phải có ít nhất {settings.auth.password_min_length} ký tự",
            )

        if not auth.change_password(request.old_password, request.new_password):
            raise HTTPException(
                status_code=400, detail="Mật khẩu cũ không đúng"
            )

        # Issue new token after password change
        new_token = auth.create_token()
        response.set_cookie(
            key="session_token",
            value=new_token,
            httponly=True,
            samesite="lax",
            max_age=settings.auth.session_expiry,
            path="/",
        )

        # Audit event
        event_bus = get_event_bus()
        await event_bus.publish(Event(
            type="audit",
            data={"action": "password_changed"},
        ))

        return {"ok": True, "message": "Đã đổi mật khẩu thành công"}

    @app.post("/api/auth/logout")
    async def logout(response: Response):
        """Logout — xóa session cookie."""
        response.delete_cookie(key="session_token", path="/")
        return {"ok": True}

    # ===================== Config API =====================

    @app.get("/api/config", dependencies=[Depends(require_auth)])
    async def get_config():
        """Get all configuration."""
        return config_store.get_all()

    @app.post("/api/config", dependencies=[Depends(require_auth)])
    async def update_config(request: ConfigUpdateRequest):
        """Update a configuration value."""
        config_store.set(request.key, request.value)
        return {"status": "updated", "key": request.key}

    @app.get("/api/config/{key:path}", dependencies=[Depends(require_auth)])
    async def get_config_value(key: str):
        """Get a specific configuration value."""
        value = config_store.get(key)
        if value is None:
            raise HTTPException(status_code=404, detail=f"Config key '{key}' not found")
        return {"key": key, "value": value}

    # ===================== Bot Management API =====================

    @app.get("/api/bots", dependencies=[Depends(require_auth)])
    async def list_bots():
        """List all registered bots and their status."""
        bots = bot_manager.get_all_status()
        return {
            "bots": [info.to_dict() for info in bots.values()]
        }

    @app.get("/api/bots/{name}", dependencies=[Depends(require_auth)])
    async def get_bot_status(name: str):
        """Get status of a specific bot."""
        info = bot_manager.get_status(name)
        if not info:
            raise HTTPException(status_code=404, detail=f"Bot '{name}' not found")
        return info.to_dict()

    @app.post("/api/bots/{name}/start", response_model=BotActionResponse, dependencies=[Depends(require_auth)])
    async def start_bot(name: str):
        """Start a registered bot."""
        try:
            # Register bot if not already registered
            if name not in bot_manager.list_bots():
                token = config_store.get(f"bots.{name}.token", "")
                if not token:
                    raise HTTPException(
                        status_code=400,
                        detail=f"No token configured for bot '{name}'"
                    )

                # Register based on bot type
                if name == "telegram":
                    from agent.interfaces.messenger.telegram import create_telegram_bot
                    bot_manager.register(
                        name,
                        create_telegram_bot,
                        token=token,
                        provider=provider,
                        model=model,
                        working_dir=working_dir,
                    )
                elif name == "discord":
                    from agent.interfaces.messenger.discord import create_discord_bot
                    bot_manager.register(
                        name,
                        create_discord_bot,
                        token=token,
                        provider=provider,
                        model=model,
                        working_dir=working_dir,
                    )
                else:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Unknown bot type: {name}"
                    )

            info = await bot_manager.start(name)
            return BotActionResponse(
                name=name,
                status=info.status.value,
                error=info.error,
                message=f"Bot '{name}' started successfully" if info.status == BotStatus.RUNNING else "Failed to start bot"
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/bots/{name}/stop", response_model=BotActionResponse, dependencies=[Depends(require_auth)])
    async def stop_bot(name: str):
        """Stop a running bot."""
        try:
            info = await bot_manager.stop(name)
            return BotActionResponse(
                name=name,
                status=info.status.value,
                error=info.error,
                message=f"Bot '{name}' stopped"
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

    @app.post("/api/bots/{name}/restart", response_model=BotActionResponse, dependencies=[Depends(require_auth)])
    async def restart_bot(name: str):
        """Restart a bot."""
        try:
            info = await bot_manager.restart(name)
            return BotActionResponse(
                name=name,
                status=info.status.value,
                error=info.error,
                message=f"Bot '{name}' restarted"
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

    # ===================== Sessions API =====================

    @app.get("/api/sessions", dependencies=[Depends(require_auth)])
    async def list_sessions():
        """List active chat sessions."""
        # TODO: Implement session listing
        return {"sessions": []}

    # ===================== Schedule API =====================

    @app.get("/api/schedules", dependencies=[Depends(require_auth)])
    async def list_schedules(user_id: str | None = None, include_inactive: bool = False):
        """List scheduled tasks. Optionally filter by user_id."""
        from agent.services.scheduler import get_scheduler

        scheduler = get_scheduler()
        if not scheduler.is_started:
            return {"schedules": []}

        if user_id:
            jobs = await scheduler.list_jobs(user_id)
        else:
            jobs = await scheduler.list_all_jobs(include_inactive=include_inactive)

        return {"schedules": [job.to_dict() for job in jobs]}

    @app.get("/api/schedules/{job_id}", dependencies=[Depends(require_auth)])
    async def get_schedule(job_id: str):
        """Get a specific scheduled task."""
        from agent.services.scheduler import get_scheduler

        scheduler = get_scheduler()
        task = await scheduler._load_task(job_id)
        if not task:
            raise HTTPException(status_code=404, detail=f"Schedule '{job_id}' not found")
        return task.to_dict()

    @app.post("/api/schedules", dependencies=[Depends(require_auth)])
    async def create_schedule(request: ScheduleCreateRequest):
        """Create a new scheduled task."""
        from agent.services.scheduler import get_scheduler

        if not request.chat_id or not request.chat_id.strip():
            raise HTTPException(
                status_code=422,
                detail="chat_id is required — please select a paired user",
            )

        scheduler = get_scheduler()
        if not scheduler.is_started:
            raise HTTPException(status_code=503, detail="Scheduler not started")

        try:
            job_id = await scheduler.add_job(
                user_id=request.user_id,
                interface_type=request.interface_type,
                chat_id=request.chat_id,
                task=request.task,
                schedule_type=request.schedule_type,
                schedule_params=request.schedule_params,
                description=request.description,
            )
            return {"status": "created", "job_id": job_id}
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

    @app.patch("/api/schedules/{job_id}", dependencies=[Depends(require_auth)])
    async def toggle_schedule(job_id: str):
        """Toggle a schedule's active state (pause/resume)."""
        from agent.services.scheduler import get_scheduler

        scheduler = get_scheduler()
        task = await scheduler.toggle_job(job_id)
        if not task:
            raise HTTPException(status_code=404, detail=f"Schedule '{job_id}' not found")
        return {
            "status": "toggled",
            "job_id": job_id,
            "is_active": task.is_active,
        }

    @app.delete("/api/schedules/{job_id}", dependencies=[Depends(require_auth)])
    async def delete_schedule(job_id: str):
        """Delete a scheduled task (admin, no ownership check)."""
        from agent.services.scheduler import get_scheduler

        scheduler = get_scheduler()
        removed = await scheduler.force_remove_job(job_id)
        if not removed:
            raise HTTPException(status_code=404, detail=f"Schedule '{job_id}' not found")
        return {"status": "deleted", "job_id": job_id}

    # ===================== Server-Sent Events =====================

    @app.get("/api/events", dependencies=[Depends(require_auth)])
    async def sse_events():
        """SSE endpoint — streams real-time events to dashboard clients."""
        event_bus = get_event_bus()
        queue = await event_bus.subscribe()

        async def event_generator():
            try:
                # Send initial heartbeat
                yield "event: connected\ndata: {}\n\n"
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=30.0)
                        yield event.to_sse()
                    except asyncio.TimeoutError:
                        # Send keepalive ping every 30s
                        yield ": keepalive\n\n"
            except asyncio.CancelledError:
                pass
            finally:
                await event_bus.unsubscribe(queue)

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    # ===================== Channel Pairing API =====================

    @app.post("/api/pairing/{channel}/generate", dependencies=[Depends(require_auth)])
    async def generate_pair_code(channel: str):
        """Generate a 6-digit pair code for a channel."""
        if channel not in ("telegram", "discord"):
            raise HTTPException(status_code=400, detail=f"Unknown channel: {channel}")

        pairing = get_pairing_service()
        result = pairing.generate_code(channel)

        # Audit event
        event_bus = get_event_bus()
        await event_bus.publish(Event(
            type="audit",
            data={"action": "pair_code_generated", "channel": channel},
        ))

        return result

    @app.get("/api/pairing/{channel}/users", dependencies=[Depends(require_auth)])
    async def get_paired_users(channel: str):
        """Get list of paired users for a channel."""
        if channel not in ("telegram", "discord"):
            raise HTTPException(status_code=400, detail=f"Unknown channel: {channel}")

        pairing = get_pairing_service()
        users = pairing.get_paired_users(channel)
        return {"channel": channel, "users": users}

    @app.delete("/api/pairing/{channel}/{chat_id}", dependencies=[Depends(require_auth)])
    async def unpair_user(channel: str, chat_id: str):
        """Remove pairing for a user."""
        if channel not in ("telegram", "discord"):
            raise HTTPException(status_code=400, detail=f"Unknown channel: {channel}")

        pairing = get_pairing_service()
        removed = pairing.unpair(channel, chat_id)
        if not removed:
            raise HTTPException(
                status_code=404,
                detail=f"User {chat_id} not paired on {channel}",
            )

        # Audit event
        event_bus = get_event_bus()
        await event_bus.publish(Event(
            type="audit",
            data={
                "action": "user_unpaired",
                "channel": channel,
                "chat_id": chat_id,
            },
        ))

        return {"ok": True, "channel": channel, "chat_id": chat_id}

    @app.get("/api/pairing/{channel}/code", dependencies=[Depends(require_auth)])
    async def get_active_pair_code(channel: str):
        """Get the currently active pair code for a channel (if any)."""
        if channel not in ("telegram", "discord"):
            raise HTTPException(status_code=400, detail=f"Unknown channel: {channel}")

        pairing = get_pairing_service()
        active = pairing.get_active_code(channel)
        return {"channel": channel, "active_code": active}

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
    config_store = get_config_store()

    
    if host is None:
        host = config_store.get("dashboard.host", settings.dashboard.host)
    if port is None:
        port = config_store.get("dashboard.port", settings.dashboard.port)

    print(f"🚀 Starting Kaka-Agent Dashboard at http://{host}:{port}")
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_dashboard()
