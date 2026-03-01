"""Dashboard Interface - Wraps FastAPI app for InterfaceRegistry"""

import asyncio
import logging
import sys
from typing import Optional

from agent.config import settings
from agent.interfaces.base import BaseInterface
from agent.dashboard.app import create_dashboard_app

logger = logging.getLogger(__name__)


class DashboardInterface(BaseInterface):
    """Giao diện Dashboard web chạy bằng FastAPI.
    
    Quản lý vòng đời của uvicorn server thay vì khởi chạy trực tiếp qua app.py
    """

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        working_dir: Optional[str] = None,
        config_store=None,
    ):
        self.host = host or settings.dashboard.host
        self.port = port or settings.dashboard.port
        
        if config_store:
            self.host = host or config_store.get("dashboard.host", settings.dashboard.host)
            self.port = port or config_store.get("dashboard.port", settings.dashboard.port)
        
        self.provider = provider
        self.model = model
        self.working_dir = working_dir or "."

        self.app = create_dashboard_app(
            provider=self.provider,
            model=self.model,
            working_dir=self.working_dir,
        )
        
        self._server = None
        self._running = False
        self._server_task = None

    @property
    def is_running(self) -> bool:
        return self._running

    async def start(self) -> None:
        """Start the uvicorn server for Dashboard."""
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
        
        logger.info(f"🚀 Starting Kaka-Agent Dashboard at http://{self.host}:{self.port}")
        self._running = True
        
        try:
            # Uvicorn server.serve() handle shutdown signals automatically
            await self._server.serve()
        except (asyncio.CancelledError, KeyboardInterrupt):
            logger.info("Dashboard server task cancelled/interrupted.")
        finally:
            self._running = False
            self._server = None

    async def stop(self) -> None:
        """Stop the dashboard server."""
        if not self._running or getattr(self, "_server", None) is None:
            return

        logger.info("Stopping Dashboard server...")
        self._server.should_exit = True
        
        # Đợi 1 chút để server xử lý shutdown
        for _ in range(20):
            if not self._running:
                break
            await asyncio.sleep(0.1)
                
        self._running = False
