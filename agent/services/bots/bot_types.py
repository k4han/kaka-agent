"""Bot types — Status enum and info dataclass for bot management."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional


class BotStatus(str, Enum):
    """Bot status enumeration."""

    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    ERROR = "error"


@dataclass
class BotInfo:
    """Information about a bot instance."""

    name: str
    status: BotStatus = BotStatus.STOPPED
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    message_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses."""
        return {
            "name": self.name,
            "status": self.status.value,
            "error": self.error,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "message_count": self.message_count,
        }
