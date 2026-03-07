from agent.interfaces.base import BaseInterface


class ApiInterface(BaseInterface):
    """REST API Interface for external access or mobile client."""

    def __init__(self):
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    async def start(self) -> None:
        """Start API Server."""
        self._running = True

    async def stop(self) -> None:
        """Stop API Server."""
        self._running = False
