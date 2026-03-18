"""Bot Metrics - Quản lý message count và status tracking."""

import logging
from typing import Any, Dict, List, Optional

from agent.services.bots.bot_types import BotInfo, BotStatus

logger = logging.getLogger(__name__)


class BotMetrics:
    """Quản lý metrics cho bots: message count, status tracking.

    Responsibilities:
    - Increment message count
    - Track bot status (started_at, error, etc.)
    - Get checkpointers từ running bot instances
    """

    def __init__(self):
        """Khởi tạo BotMetrics."""
        pass

    def increment_message_count(self, name: str, bots: Dict[str, BotInfo]) -> None:
        """Increment message count cho một bot.

        Args:
            name: Tên bot
            bots: Dict chứa BotInfo của tất cả bots
        """
        if name in bots:
            bots[name].message_count += 1

    def update_status(
        self,
        name: str,
        bots: Dict[str, BotInfo],
        status: BotStatus,
        started_at: Optional[Any] = None,
        error: Optional[str] = None,
    ) -> None:
        """Cập nhật status của bot mà không cần start bot (internal use).

        Args:
            name: Tên bot
            bots: Dict chứa BotInfo của tất cả bots
            status: BotStatus mới
            started_at: Thời điểm start (optional)
            error: Error message nếu có
        """
        if name in bots:
            info = bots[name]
            info.status = status
            info.started_at = started_at
            if error is not None:
                info.error = error

    def get_status(self, name: str, bots: Dict[str, BotInfo]) -> Optional[BotInfo]:
        """Lấy status của một bot.

        Args:
            name: Tên bot
            bots: Dict chứa BotInfo của tất cả bots

        Returns:
            BotInfo hoặc None nếu không tìm thấy
        """
        return bots.get(name)

    def get_all_status(self, bots: Dict[str, BotInfo]) -> Dict[str, BotInfo]:
        """Lấy status của tất cả bots.

        Args:
            bots: Dict chứa BotInfo của tất cả bots

        Returns:
            Dictionary của bot name -> BotInfo
        """
        return bots.copy()

    def get_all_checkpoints(self, registry: Any) -> List[Any]:
        """Lấy tất cả checkpointers từ running bot instances.

        Args:
            registry: BotRegistry chứa bot instances

        Returns:
            List của checkpointer objects có aclose method
        """
        checkpointers = []
        instances = registry.instances if hasattr(registry, "instances") else {}

        for bot in instances.values():
            # Support cả bot.facade.agent và bot._agent
            agent = getattr(bot, "facade", bot)
            agent = getattr(agent, "agent", getattr(bot, "_agent", None))
            cp = getattr(agent, "checkpointer", None)
            if cp and hasattr(cp, "aclose"):
                checkpointers.append(cp)

        return checkpointers
