from agent.interfaces.base import BaseInterface

class ApiInterface(BaseInterface):
    """REST API Interface cho external access hoặc mobile client."""
    
    def __init__(self):
        self._running = False
        
    @property
    def is_running(self) -> bool:
        return self._running
        
    async def start(self) -> None:
        """Khởi động API Server."""
        self._running = True
        
    async def stop(self) -> None:
        """Dừng API Server."""
        self._running = False
