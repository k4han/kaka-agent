"""Base memory interface"""

from abc import ABC, abstractmethod
from typing import Any, List, Optional


class BaseMemory(ABC):
    """Abstract base class for memory storage"""

    @abstractmethod
    def save(self, key: str, value: Any) -> None:
        """Save a value with a key"""
        pass

    @abstractmethod
    def load(self, key: str) -> Optional[Any]:
        """Load a value by key"""
        pass

    @abstractmethod
    def delete(self, key: str) -> bool:
        """Delete a value by key"""
        pass

    @abstractmethod
    def list_keys(self) -> List[str]:
        """List all keys"""
        pass

    @abstractmethod
    def clear(self) -> None:
        """Clear all stored data"""
        pass
