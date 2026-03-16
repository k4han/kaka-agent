"""Dashboard Interface - Wraps FastAPI app for InterfaceRegistry"""

import asyncio
import logging
from typing import Optional

from agent.core.facade import AgentFacade
from agent.interfaces.base import BaseInterface

logger = logging.getLogger(__name__)


class DashboardInterface(BaseInterface):
    """Web Dashboard interface running with FastAPI.

    Registers routes and static files to a shared FastAPI app instance.
    """

    def __init__(
        self,
        app,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        working_dir: Optional[str] = None,
        facade: Optional[AgentFacade] = None,
        interface_profile: Optional[dict] = None,
    ):
        """
        Args:
            app: The shared FastAPI app instance from ApiInterface.
            provider: Default LLM provider
            model: Default model name
            working_dir: Working directory
        """
        self.app = app
        self.provider = provider
        self.model = model
        self.working_dir = working_dir or "."
        self.chat_facade = facade or AgentFacade(
            provider=self.provider,
            model=self.model,
            working_dir=self.working_dir,
        )
        self.interface_profile = interface_profile

        # Mount dashboard routes and static files onto the shared app
        from agent.dashboard.app import setup_dashboard_routes
        setup_dashboard_routes(
            app=self.app,
            provider=self.provider,
            model=self.model,
            working_dir=self.working_dir,
            chat_facade=self.chat_facade,
            interface_profile=self.interface_profile,
        )

        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    async def start(self) -> None:
        """Start the Dashboard interface lifecycle."""
        if self._running:
            return

        logger.info("Dashboard interface started — routes mounted")
        self._running = True

        # Keep alive (registry expects a long-running coroutine)
        try:
            while self._running:
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            pass

    async def stop(self) -> None:
        """Stop the dashboard interface."""
        logger.info("Stopping Dashboard interface...")
        self._running = False
