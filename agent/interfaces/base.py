"""Base interface class"""

from abc import ABC, abstractmethod


class BaseInterface(ABC):
    """Base class for all agent interfaces.

    Lifecycle contract for all external interfaces (Telegram, Discord, Dashboard, API, CLI).
    Does not contain LLM/Agent logic (AgentFacade).
    """

    @property
    @abstractmethod
    def is_running(self) -> bool:
        """Check if interface is running"""
        pass

    @abstractmethod
    async def start(self) -> None:
        """Start the interface"""
        pass

    @abstractmethod
    async def stop(self) -> None:
        """Safely stop the interface"""
        pass

    def health_check(self) -> dict:
        """Check default health status"""
        return {"status": "ok" if self.is_running else "stopped"}
