"""Interface Registry — Manages lifecycle of interfaces (Dashboard, Telegram, Discord)."""

import asyncio
import logging
from typing import Dict, Optional

from agent.interfaces.base import BaseInterface

logger = logging.getLogger(__name__)


class InterfaceRegistry:
    """Manages external interfaces like Dashboard, Telegram chat, Discord."""

    def __init__(self):
        self._interfaces: Dict[str, BaseInterface] = {}
        # Track asyncio tasks from interfaces
        self._tasks: Dict[str, asyncio.Task] = {}

    async def register(self, name: str, interface: BaseInterface, auto_start: bool = True) -> None:
        """Register a new interface.

        Args:
            name: Identifier name (e.g., 'dashboard', 'telegram')
            interface: Instance of class extending BaseInterface
            auto_start: Automatically call start() after successful registration
        """
        if name in self._interfaces:
            logger.warning("Accidentally overwriting interface: %s", name)

        self._interfaces[name] = interface
        logger.info("Registered interface: %s", name)

        if auto_start:
            await self.start(name)

    async def start(self, name: str) -> None:
        """Start an interface."""
        if name not in self._interfaces:
            logger.error("Interface not found: %s", name)
            return

        interface = self._interfaces[name]
        if interface.is_running:
            logger.debug("Interface %s is already running.", name)
            return

        logger.info("Starting interface %s...", name)
        try:
            # Create separate task to run interface (especially useful for Dashboard - uvicorn / Telegram polling)
            task = asyncio.create_task(interface.start())
            self._tasks[name] = task
        except Exception as e:
            logger.error("Error starting %s: %s", name, e)

    async def stop(self, name: str) -> None:
        """Stop an interface."""
        if name not in self._interfaces:
            return

        interface = self._interfaces[name]
        task = self._tasks.get(name)
        if not interface.is_running and (task is None or task.done()):
            if task is not None:
                self._tasks.pop(name, None)
            return

        logger.info("Stopping interface %s...", name)
        try:
            await interface.stop()
        except Exception as e:
            logger.error("Error stopping %s: %s", name, e)
        finally:
            # Always clean task state even if interface.stop() failed.
            task = self._tasks.get(name)
            if task is not None:
                if not task.done():
                    # Give interface task a moment to finish graceful shutdown
                    # before forcing cancellation (important for uvicorn lifespan).
                    try:
                        await asyncio.wait_for(asyncio.shield(task), timeout=2.0)
                    except asyncio.TimeoutError:
                        task.cancel()
                        try:
                            await task
                        except asyncio.CancelledError:
                            pass
                        except Exception as e:
                            logger.warning("Unexpected error while cancelling task for %s: %s", name, e)
                    except asyncio.CancelledError:
                        pass
                    except Exception as e:
                        logger.warning("Unexpected error while waiting task shutdown for %s: %s", name, e)
                self._tasks.pop(name, None)

    def get(self, name: str) -> Optional[BaseInterface]:
        """Get an interface by name."""
        return self._interfaces.get(name)

    async def teardown_all(self) -> None:
        """Stop all modules on application shutdown."""
        logger.info("Teardown: Closing all interfaces...")
        # Create list of stop tasks
        interface_names = list(self._interfaces.keys())
        stop_tasks = [self.stop(name) for name in interface_names]
        if stop_tasks:
            results = await asyncio.gather(*stop_tasks, return_exceptions=True)
            for name, result in zip(interface_names, results):
                if isinstance(result, Exception):
                    logger.error("Teardown failed for interface %s: %s", name, result)
        self._interfaces.clear()
        self._tasks.clear()
        logger.info("Teardown complete.")

    def health_check(self) -> Dict[str, dict]:
        """Report health status of all interfaces."""
        return {
            name: (interface.health_check() if hasattr(interface, 'health_check') else {"status": "ok" if interface.is_running else "stopped"})
            for name, interface in self._interfaces.items()
        }
