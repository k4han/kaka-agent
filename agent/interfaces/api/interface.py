"""API Interface - Shared FastAPI server for Dashboard, ACP, etc."""

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agent.config import settings
from agent.interfaces.base import BaseInterface
from agent.services.bot_manager import BotManager
from agent.services.registry import ServiceRegistry

logger = logging.getLogger(__name__)


@asynccontextmanager
async def global_lifespan(app: FastAPI):
    """Global lifespan for the shared API server.
    
    Handles agent-wide cleanup tasks when the server shuts down.
    """
    yield  # Application runs here

    # Cleanup logic moved from dashboard/app.py
    try:
        bot_manager = ServiceRegistry.get(BotManager)
        if bot_manager:
            checkpointers_to_close = bot_manager.get_all_checkpoints()
            closed = set()
            for cp in checkpointers_to_close:
                if id(cp) not in closed:
                    try:
                        await cp.aclose()
                        closed.add(id(cp))
                    except Exception:
                        pass
            if closed:
                logger.info(f"💾 Flushed & closed {len(closed)} checkpointer(s)")
    except Exception as e:
        logger.error(f"Error during global API shutdown cleanup: {e}")


class ApiInterface(BaseInterface):
    """Shared web API server interface running with FastAPI/Uvicorn.
    
    Other interfaces (like Dashboard, ACP) can mount their own routes to
    this central server instance.
    """

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        config_store=None,
    ):
        self.host = host or settings.dashboard.host
        self.port = port or settings.dashboard.port

        if config_store:
            self.host = host or config_store.get("dashboard.host", settings.dashboard.host)
            self.port = port or config_store.get("dashboard.port", settings.dashboard.port)

        # Create the shared FastAPI app instance
        self.app = FastAPI(
            title="Kaka-Agent API",
            description="Shared API server for Kaka-Agent interfaces",
            version="0.1.0",
            lifespan=global_lifespan,
        )

        # Base CORS setup
        self.app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

        self._server = None
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    async def start(self) -> None:
        """Start the shared uvicorn server."""
        if self._running:
            return

        try:
            import uvicorn
        except ImportError:
            raise ImportError("uvicorn is required. Install with: pip install uvicorn")

        config = uvicorn.Config(
            self.app,
            host=self.host,
            port=self.port,
            log_level="info",
        )
        self._server = uvicorn.Server(config)

        # Patch capture_signals to prevent Uvicorn from swallowing Ctrl+C / SIGINT
        import contextlib
        @contextlib.contextmanager
        def _noop_capture_signals():
            yield
        
        self._server.capture_signals = _noop_capture_signals

        logger.info(f"🚀 Starting Shared Server API at http://{self.host}:{self.port}")
        self._running = True

        try:
            # Uvicorn server.serve() handles shutdown signals automatically
            await self._server.serve()
        except (asyncio.CancelledError, KeyboardInterrupt):
            logger.info("API server task cancelled/interrupted.")
        finally:
            self._running = False
            self._server = None

    async def stop(self) -> None:
        """Stop the shared API server."""
        if not self._running or getattr(self, "_server", None) is None:
            return

        logger.info("Stopping Shared API server...")
        self._server.should_exit = True

        # Wait a bit for server to process shutdown
        for _ in range(20):
            if not self._running:
                break
            await asyncio.sleep(0.1)

        self._running = False
