"""Dashboard App - FastAPI application for bot management dashboard"""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agent.services.bot_manager import BotStatus, get_bot_manager
from agent.services.config_store import get_config_store


# ===================== Pydantic Models =====================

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
        
        # Shutdown: Stop all bots
        await bot_manager.stop_all()
        print("👋 All bots stopped")
    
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
    
    # ===================== Config API =====================
    
    @app.get("/api/config")
    async def get_config():
        """Get all configuration."""
        return config_store.get_all()
    
    @app.post("/api/config")
    async def update_config(request: ConfigUpdateRequest):
        """Update a configuration value."""
        config_store.set(request.key, request.value)
        return {"status": "updated", "key": request.key}
    
    @app.get("/api/config/{key:path}")
    async def get_config_value(key: str):
        """Get a specific configuration value."""
        value = config_store.get(key)
        if value is None:
            raise HTTPException(status_code=404, detail=f"Config key '{key}' not found")
        return {"key": key, "value": value}
    
    # ===================== Bot Management API =====================
    
    @app.get("/api/bots")
    async def list_bots():
        """List all registered bots and their status."""
        bots = bot_manager.get_all_status()
        return {
            "bots": [info.to_dict() for info in bots.values()]
        }
    
    @app.get("/api/bots/{name}")
    async def get_bot_status(name: str):
        """Get status of a specific bot."""
        info = bot_manager.get_status(name)
        if not info:
            raise HTTPException(status_code=404, detail=f"Bot '{name}' not found")
        return info.to_dict()
    
    @app.post("/api/bots/{name}/start", response_model=BotActionResponse)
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
                message=f"Bot '{name}' started successfully" if info.status == BotStatus.RUNNING else f"Failed to start bot"
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.post("/api/bots/{name}/stop", response_model=BotActionResponse)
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
    
    @app.post("/api/bots/{name}/restart", response_model=BotActionResponse)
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
    
    @app.get("/api/sessions")
    async def list_sessions():
        """List active chat sessions."""
        # TODO: Implement session listing
        return {"sessions": []}
    
    return app


def run_dashboard(
    host: str = "0.0.0.0",
    port: int = 8000,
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
    
    print(f"🚀 Starting Kaka-Agent Dashboard at http://{host}:{port}")
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_dashboard()
