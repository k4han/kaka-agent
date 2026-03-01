from agent.interfaces.base import BaseInterface

class ChatbotInterface(BaseInterface):
    """Chatbot Interface cho web widget/embed."""
    
    def __init__(self):
        self._running = False
        
    @property
    def is_running(self) -> bool:
        return self._running
        
    async def start(self) -> None:
        """Khởi động Chatbot Service."""
        self._running = True
        
    async def stop(self) -> None:
        """Dừng Chatbot Service."""
        self._running = False
