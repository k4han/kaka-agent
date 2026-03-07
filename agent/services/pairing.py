"""Pairing Service — Manages channel-to-dashboard linking.

Flow:
1. Admin creates 6-digit pair code on dashboard (TTL 5 minutes)
2. User sends ``/pair <code>`` on Telegram/Discord
3. System verifies → saves user to paired_channels in ConfigStore
4. Only paired users can interact with bot (if at least 1 paired user exists)

Pair codes stored in-memory (lost on restart — acceptable).
Paired users stored persistently in SecretStore (sqlite).
"""

import logging
import random
import time
from dataclasses import dataclass, field
from typing import Optional

from agent.config import settings
from agent.services.secret_store import SecretStore

logger = logging.getLogger(__name__)


@dataclass
class PairCode:
    """Pending pair code."""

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
    """Manages pairing between dashboard and communication channels.

    Paired users stored at ``paired_channels.{channel}`` in SecretStore.
    Format: list of ``{"chat_id": "...", "username": "...", "paired_at": "..."}``
    """

    def __init__(self, secret_store: SecretStore):
        self._secrets = secret_store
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
        # Clear old code for this channel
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
        """Verify pair code and save user if valid.

        Args:
            code: 6-digit code
            channel: Channel name
            chat_id: Chat/user ID on that channel
            username: Display username (optional)

        Returns:
            True if pair successful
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

        # Pair successful — save to config
        self._save_paired_user(channel, chat_id, username)

        # Delete used code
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
        """Get list of paired users for channel."""
        users = self._secrets.get(f"paired_channels.{channel}", [])
        if not isinstance(users, list):
            return []
        return users

    def is_paired(self, channel: str, chat_id: str) -> bool:
        """Check if user is already paired."""
        users = self.get_paired_users(channel)
        return any(str(u.get("chat_id")) == str(chat_id) for u in users)

    def has_any_paired(self, channel: str) -> bool:
        """Check if channel has at least 1 paired user."""
        return len(self.get_paired_users(channel)) > 0

    def unpair(self, channel: str, chat_id: str) -> bool:
        """Remove pairing for user.

        Returns:
            True if successfully deleted
        """
        users = self.get_paired_users(channel)
        original_len = len(users)
        users = [u for u in users if str(u.get("chat_id")) != str(chat_id)]

        if len(users) == original_len:
            return False

        self._secrets.set(f"paired_channels.{channel}", users)
        logger.info("User unpaired: channel=%s chat_id=%s", channel, chat_id)
        return True

    def get_active_code(self, channel: str) -> Optional[dict]:
        """Get active code for channel (if any)."""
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
        """Save paired user to ConfigStore."""
        users = self.get_paired_users(channel)

        # If already paired → update username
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
        """Remove expired codes."""
        expired = [
            ch for ch, pc in self._active_codes.items() if pc.is_expired
        ]
        for ch in expired:
            del self._active_codes[ch]


