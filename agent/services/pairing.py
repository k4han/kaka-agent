"""Pairing Service — Quản lý liên kết kênh liên lạc với dashboard.

Flow:
1. Admin tạo mã pair 6 số trên dashboard (TTL 5 phút)
2. User gửi ``/pair <code>`` trên Telegram/Discord
3. Hệ thống verify → lưu user vào paired_channels trong ConfigStore
4. Chỉ paired users mới được tương tác với bot (nếu có ít nhất 1 paired user)

Pair codes lưu in-memory (mất khi restart — chấp nhận được).
Paired users lưu persistent trong SecretStore (sqlite).
"""

import logging
import random
import time
from dataclasses import dataclass, field
from typing import Optional

from agent.config import settings
from agent.services.secret_store import get_secret_store

logger = logging.getLogger(__name__)


@dataclass
class PairCode:
    """Mã pair đang chờ xác nhận."""

    code: str
    channel: str
    created_at: float = field(default_factory=time.time)

    @property
    def is_expired(self) -> bool:
        return time.time() - self.created_at > settings.pairing.code_ttl_seconds

    @property
    def remaining_seconds(self) -> int:
        remaining = settings.pairing.code_ttl_seconds - (
            time.time() - self.created_at
        )
        return max(0, int(remaining))


class PairingService:
    """Quản lý pairing giữa dashboard và các kênh liên lạc.

    Paired users lưu tại ``paired_channels.{channel}`` trong SecretStore.
    Format: list of ``{"chat_id": "...", "username": "...", "paired_at": "..."}``
    """

    def __init__(self, secret_store=None):
        self._secrets = secret_store or get_secret_store()
        # Active pair codes: {channel: PairCode}
        self._active_codes: dict[str, PairCode] = {}

    # ── Code Generation ──────────────────────────────────────

    def generate_code(self, channel: str) -> dict:
        """Tạo mã pair 6 số cho channel.

        Args:
            channel: Tên kênh ("telegram", "discord")

        Returns:
            {"code": "123456", "expires_in": 300, "channel": "telegram"}
        """
        # Xóa code cũ cho channel này
        self._cleanup_expired()

        code = "".join(
            [
                str(random.randint(0, 9))
                for _ in range(settings.pairing.code_length)
            ]
        )
        pair_code = PairCode(code=code, channel=channel)
        self._active_codes[channel] = pair_code

        logger.info("Pair code generated for channel=%s", channel)
        return {
            "code": code,
            "expires_in": settings.pairing.code_ttl_seconds,
            "channel": channel,
        }

    # ── Code Verification ────────────────────────────────────

    def verify_code(
        self, code: str, channel: str, chat_id: str, username: str = ""
    ) -> bool:
        """Verify mã pair và lưu user nếu hợp lệ.

        Args:
            code: Mã 6 số
            channel: Tên kênh
            chat_id: ID chat/user trên kênh đó
            username: Username hiển thị (optional)

        Returns:
            True nếu pair thành công
        """
        self._cleanup_expired()

        active = self._active_codes.get(channel)
        if not active:
            return False

        if active.code != code:
            return False

        if active.is_expired:
            del self._active_codes[channel]
            return False

        # Pair thành công — lưu vào config
        self._save_paired_user(channel, chat_id, username)

        # Xóa code đã dùng
        del self._active_codes[channel]
        logger.info(
            "User paired: channel=%s chat_id=%s username=%s",
            channel,
            chat_id,
            username,
        )
        return True

    # ── Paired Users Management ──────────────────────────────

    def get_paired_users(self, channel: str) -> list[dict]:
        """Lấy danh sách users đã pair cho channel."""
        users = self._secrets.get(f"paired_channels.{channel}", [])
        if not isinstance(users, list):
            return []
        return users

    def is_paired(self, channel: str, chat_id: str) -> bool:
        """Kiểm tra user đã pair chưa."""
        users = self.get_paired_users(channel)
        return any(str(u.get("chat_id")) == str(chat_id) for u in users)

    def has_any_paired(self, channel: str) -> bool:
        """Kiểm tra channel có ít nhất 1 paired user không."""
        return len(self.get_paired_users(channel)) > 0

    def unpair(self, channel: str, chat_id: str) -> bool:
        """Xóa pairing cho user.

        Returns:
            True nếu đã xóa thành công
        """
        users = self.get_paired_users(channel)
        original_len = len(users)
        users = [u for u in users if str(u.get("chat_id")) != str(chat_id)]

        if len(users) == original_len:
            return False

        if len(users) == original_len:
            return False

        self._secrets.set(f"paired_channels.{channel}", users)
        logger.info("User unpaired: channel=%s chat_id=%s", channel, chat_id)
        return True

    def get_active_code(self, channel: str) -> Optional[dict]:
        """Lấy code đang active cho channel (nếu có)."""
        self._cleanup_expired()
        active = self._active_codes.get(channel)
        if not active or active.is_expired:
            return None
        return {
            "code": active.code,
            "remaining": active.remaining_seconds,
            "channel": channel,
        }

    # ── Internal ─────────────────────────────────────────────

    def _save_paired_user(
        self, channel: str, chat_id: str, username: str
    ) -> None:
        """Lưu paired user vào ConfigStore."""
        users = self.get_paired_users(channel)

        # Nếu đã pair rồi → update username
        for u in users:
            if str(u.get("chat_id")) == str(chat_id):
                u["username"] = username
                u["paired_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                self._secrets.set(f"paired_channels.{channel}", users)
                return

        # Thêm mới
        users.append(
            {
                "chat_id": str(chat_id),
                "username": username,
                "paired_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
        )
        self._secrets.set(f"paired_channels.{channel}", users)

    def _cleanup_expired(self) -> None:
        """Xóa các code đã hết hạn."""
        expired = [
            ch for ch, pc in self._active_codes.items() if pc.is_expired
        ]
        for ch in expired:
            del self._active_codes[ch]


# ── Singleton (via ServiceRegistry) ──────────────────────────


def get_pairing_service() -> PairingService:
    """Lấy singleton PairingService instance."""
    from agent.services.registry import ServiceRegistry
    return ServiceRegistry.get(PairingService)
