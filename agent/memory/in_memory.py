"""In-memory storage implementation"""

from typing import Any, Dict, List, Optional

from agent.memory.base import BaseMemory


class InMemoryStore(BaseMemory):
    """Simple in-memory key-value store"""

    def __init__(self):
        self._store: Dict[str, Any] = {}

    def save(self, key: str, value: Any) -> None:
        """Save a value with a key"""
        self._store[key] = value

    def load(self, key: str) -> Optional[Any]:
        """Load a value by key"""
        return self._store.get(key)

    def delete(self, key: str) -> bool:
        """Delete a value by key"""
        if key in self._store:
            del self._store[key]
            return True
        return False

    def list_keys(self) -> List[str]:
        """List all keys"""
        return list(self._store.keys())

    def clear(self) -> None:
        """Clear all stored data"""
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)

    def __contains__(self, key: str) -> bool:
        return key in self._store
