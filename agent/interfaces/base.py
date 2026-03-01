"""Base interface class"""

from abc import ABC, abstractmethod


class BaseInterface(ABC):
    """Base class for all agent interfaces.
    
    Lifecycle contract cho tất cả các giao diện ngoại cấp (Telegram, Discord, Dashboard, API, CLI).
    Không chứa logic LLM/Agent (AgentFacade).
    """

    @property
    @abstractmethod
    def is_running(self) -> bool:
        """Kiểm tra xem interface có đang chạy không"""
        pass

    @abstractmethod
    async def start(self) -> None:
        """Khởi động interface"""
        pass
        
    @abstractmethod
    async def stop(self) -> None:
        """Dừng interface an toàn"""
        pass
        
    def health_check(self) -> dict:
        """Kiểm tra sức khỏe mặt định"""
        return {"status": "ok" if self.is_running else "stopped"}
