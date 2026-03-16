"""ACP session state management — in-memory store for active ACP sessions."""

from typing import Optional


class SessionStore:
    """In-memory store for active ACP sessions.

    Wraps a plain dict with a typed interface so session CRUD
    is kept separate from route-handling logic.
    """

    def __init__(self) -> None:
        self._data: dict[str, dict] = {}

    # ── Dict-compatible access ────────────────────────────────────────────────

    def __contains__(self, session_id: str) -> bool:
        return session_id in self._data

    def __len__(self) -> int:
        return len(self._data)

    def __getitem__(self, session_id: str) -> dict:
        """Return the session dict (mutable reference — callers may modify it in-place)."""
        return self._data[session_id]

    def items(self):
        """Iterate over (session_id, session_dict) pairs."""
        return self._data.items()

    # ── CRUD ─────────────────────────────────────────────────────────────────

    def create(
        self,
        session_id: str,
        *,
        cwd: str,
        source: str,
        provider: Optional[str],
        model: str,
    ) -> None:
        """Register a new session."""
        self._data[session_id] = {
            "cwd": cwd,
            "source": source,
            "provider": provider,
            "model": model,
        }

    def get(self, session_id: str) -> Optional[dict]:
        """Return the session dict or None if not found."""
        return self._data.get(session_id)

    def delete(self, session_id: str) -> None:
        """Remove a session (no-op if absent)."""
        self._data.pop(session_id, None)

    def clear(self) -> None:
        """Remove all sessions."""
        self._data.clear()
