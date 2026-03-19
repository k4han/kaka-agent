"""Scheduler Storage - Factory Pattern abstraction for task persistence.

Separates database logic from SchedulerService.
"""

import json
import logging
import sqlite3
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional

import aiosqlite

try:
    from psycopg.rows import dict_row
    from psycopg_pool import AsyncConnectionPool
except ImportError:
    AsyncConnectionPool = None
    dict_row = None

from agent.config import settings

logger = logging.getLogger(__name__)


# ── Data Models ──────────────────────────────────────────────


@dataclass
class ScheduledTask:
    """Metadata cho một scheduled task."""

    job_id: str
    user_id: str
    interface_type: str
    chat_id: str
    task: str
    thread_id: str
    schedule_type: str  # "cron", "interval", or "once"
    schedule_params: dict  # {"hour": 8} or {"minutes": 30}
    description: str
    created_at: str
    is_active: bool = True
    next_run_time: Optional[str] = None  # ISO datetime string của lần chạy tiếp theo

    def to_dict(self) -> dict:
        """Convert to dictionary for API responses."""
        return {
            "job_id": self.job_id,
            "user_id": self.user_id,
            "interface_type": self.interface_type,
            "chat_id": self.chat_id,
            "task": self.task,
            "thread_id": self.thread_id,
            "schedule_type": self.schedule_type,
            "schedule_params": self.schedule_params,
            "description": self.description,
            "created_at": self.created_at,
            "is_active": self.is_active,
            "next_run_time": self.next_run_time,
        }

    @classmethod
    def from_row(cls, row: Any) -> "ScheduledTask":
        """Convert SQLite row (or dict-like) to ScheduledTask."""
        # Handle aiosqlite.Row or dict
        if isinstance(row, sqlite3.Row) or hasattr(row, "keys"):
            keys = row.keys() if hasattr(row, "keys") else []
            return cls(
                job_id=row["job_id"],
                user_id=row["user_id"],
                interface_type=row["interface_type"],
                chat_id=row["chat_id"],
                task=row["task"],
                thread_id=row["thread_id"],
                schedule_type=row["schedule_type"],
                schedule_params=json.loads(row["schedule_params"]),
                description=row["description"],
                created_at=row["created_at"],
                is_active=bool(row["is_active"]),
                next_run_time=row["next_run_time"] if "next_run_time" in keys else None,
            )
        else:
            # Fallback for tuple/list (order: job_id..is_active, next_run_time optional)
            return cls(
                job_id=row[0],
                user_id=row[1],
                interface_type=row[2],
                chat_id=row[3],
                task=row[4],
                thread_id=row[5],
                schedule_type=row[6],
                schedule_params=json.loads(row[7]),
                description=row[8],
                created_at=row[9],
                is_active=bool(row[10]),
                next_run_time=row[11] if len(row) > 11 else None,
            )


# ── Interface ────────────────────────────────────────────────


class TaskStorage(ABC):
    """Abstract interface for task storage backend."""

    @abstractmethod
    async def start(self) -> None:
        """Initialize storage (create tables, etc)."""
        pass

    @abstractmethod
    async def stop(self) -> None:
        """Cleanup resources."""
        pass

    @abstractmethod
    async def save_task(self, task: ScheduledTask) -> None:
        """Save a new task."""
        pass

    @abstractmethod
    async def get_task(self, job_id: str) -> Optional[ScheduledTask]:
        """Load a task by ID."""
        pass

    @abstractmethod
    async def list_active_tasks(
        self, user_id: str, chat_id: str | None = None
    ) -> List[ScheduledTask]:
        """List active tasks for a user (or matching chat_id)."""
        pass

    @abstractmethod
    async def list_all_tasks(
        self, include_inactive: bool = False
    ) -> List[ScheduledTask]:
        """List all tasks (admin view)."""
        pass

    @abstractmethod
    async def list_all_active_tasks(self) -> List[ScheduledTask]:
        """List ALL active tasks (system-wide, for restore)."""
        pass

    @abstractmethod
    async def update_task_status(self, job_id: str, is_active: bool) -> None:
        """Update task active status."""
        pass

    @abstractmethod
    async def update_next_run_time(self, job_id: str, next_run_time: Optional[str]) -> None:
        """Update next_run_time for a task."""
        pass


# ── SQLite Implementation ────────────────────────────────────


class SQLiteTaskStorage(TaskStorage):
    """SQLite implementation of TaskStorage."""

    def __init__(self, db_path: str):
        self._db_path = db_path

    async def start(self) -> None:
        """Create table if not exists, migrate schema if needed."""
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS scheduled_tasks (
                    job_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    interface_type TEXT NOT NULL,
                    chat_id TEXT NOT NULL,
                    task TEXT NOT NULL,
                    thread_id TEXT NOT NULL,
                    schedule_type TEXT NOT NULL,
                    schedule_params TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    is_active INTEGER DEFAULT 1,
                    next_run_time TEXT DEFAULT NULL
                )
            """)
            # Migration: add next_run_time column to existing table
            try:
                await db.execute(
                    "ALTER TABLE scheduled_tasks ADD COLUMN next_run_time TEXT DEFAULT NULL"
                )
                logger.info("Migrated scheduled_tasks: added next_run_time column")
            except Exception:
                pass  # Column already exists, skip
            await db.commit()

    async def stop(self) -> None:
        """Nothing to close for aiosqlite as we use context managers per op."""
        pass

    async def save_task(self, t: ScheduledTask) -> None:
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """INSERT INTO scheduled_tasks
                   (job_id, user_id, interface_type, chat_id, task, thread_id,
                    schedule_type, schedule_params, description, created_at, is_active, next_run_time)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    t.job_id,
                    t.user_id,
                    t.interface_type,
                    t.chat_id,
                    t.task,
                    t.thread_id,
                    t.schedule_type,
                    json.dumps(t.schedule_params),
                    t.description,
                    t.created_at,
                    1,
                    t.next_run_time,
                ),
            )
            await db.commit()

    async def get_task(self, job_id: str) -> Optional[ScheduledTask]:
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM scheduled_tasks WHERE job_id = ?", (job_id,)
            ) as cursor:
                row = await cursor.fetchone()
                return ScheduledTask.from_row(row) if row else None

    async def list_active_tasks(
        self, user_id: str, chat_id: str | None = None
    ) -> List[ScheduledTask]:
        """List active tasks for a user. Filter by user_id, optionally by chat_id."""
        # If chat_id provided, filter by both user_id AND chat_id for precise results
        if chat_id:
            query = "SELECT * FROM scheduled_tasks WHERE user_id = ? AND chat_id = ? AND is_active = 1 ORDER BY created_at DESC"
            params = (user_id, chat_id)
        else:
            # Only filter by user_id
            query = "SELECT * FROM scheduled_tasks WHERE user_id = ? AND is_active = 1 ORDER BY created_at DESC"
            params = (user_id,)

        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query, params) as cursor:
                rows = await cursor.fetchall()
                return [ScheduledTask.from_row(row) for row in rows]

    async def list_all_tasks(
        self, include_inactive: bool = False
    ) -> List[ScheduledTask]:
        query = "SELECT * FROM scheduled_tasks"
        if not include_inactive:
            query += " WHERE is_active = 1"
        query += " ORDER BY created_at DESC"

        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query) as cursor:
                rows = await cursor.fetchall()
                return [ScheduledTask.from_row(row) for row in rows]

    async def list_all_active_tasks(self) -> List[ScheduledTask]:
        """Used for restoring jobs at startup."""
        query = "SELECT * FROM scheduled_tasks WHERE is_active = 1"
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query) as cursor:
                rows = await cursor.fetchall()
                return [ScheduledTask.from_row(row) for row in rows]

    async def update_task_status(self, job_id: str, is_active: bool) -> None:
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "UPDATE scheduled_tasks SET is_active = ? WHERE job_id = ?",
                (int(is_active), job_id),
            )
            await db.commit()

    async def update_next_run_time(self, job_id: str, next_run_time: Optional[str]) -> None:
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "UPDATE scheduled_tasks SET next_run_time = ? WHERE job_id = ?",
                (next_run_time, job_id),
            )
            await db.commit()



# ── Postgres Implementation ──────────────────────────────────


class PostgresTaskStorage(TaskStorage):
    """PostgreSQL implementation of TaskStorage using psycopg pool."""

    def __init__(self, uri: str):
        self._uri = uri
        self._pool: Optional[Any] = None  # AsyncConnectionPool

    async def start(self) -> None:
        """Initialize pool and create table, migrate schema if needed."""
        if AsyncConnectionPool is None:
            raise ImportError("psycopg-pool not installed. Run: uv add \"psycopg[binary]\" psycopg-pool")

        self._pool = AsyncConnectionPool(
            self._uri, open=False,
            kwargs={"row_factory": dict_row, "prepare_threshold": None},
        )
        await self._pool.open()

        async with self._pool.connection() as conn:
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS scheduled_tasks (
                    job_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    interface_type TEXT NOT NULL,
                    chat_id TEXT NOT NULL,
                    task TEXT NOT NULL,
                    thread_id TEXT NOT NULL,
                    schedule_type TEXT NOT NULL,
                    schedule_params TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    is_active BOOLEAN DEFAULT TRUE,
                    next_run_time TEXT DEFAULT NULL
                )
            """)
            # Migration: add next_run_time column if not exists
            try:
                await conn.execute(
                    "ALTER TABLE scheduled_tasks ADD COLUMN IF NOT EXISTS next_run_time TEXT DEFAULT NULL"
                )
                logger.info("Migrated scheduled_tasks: added next_run_time column (postgres)")
            except Exception:
                pass  # Column already exists
            await conn.commit()

    async def stop(self) -> None:
        """Close connection pool."""
        if self._pool:
            await self._pool.close()

    async def save_task(self, t: ScheduledTask) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(
                """INSERT INTO scheduled_tasks
                   (job_id, user_id, interface_type, chat_id, task, thread_id,
                    schedule_type, schedule_params, description, created_at, is_active, next_run_time)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (job_id) DO UPDATE SET
                    task=EXCLUDED.task,
                    schedule_params=EXCLUDED.schedule_params,
                    description=EXCLUDED.description,
                    is_active=EXCLUDED.is_active,
                    next_run_time=EXCLUDED.next_run_time
                """,
                (
                    t.job_id,
                    t.user_id,
                    t.interface_type,
                    t.chat_id,
                    t.task,
                    t.thread_id,
                    t.schedule_type,
                    json.dumps(t.schedule_params),
                    t.description,
                    t.created_at,
                    t.is_active,
                    t.next_run_time,
                ),
            )
            await conn.commit()

    async def get_task(self, job_id: str) -> Optional[ScheduledTask]:
        async with self._pool.connection() as conn:
            cursor = await conn.execute(
                "SELECT * FROM scheduled_tasks WHERE job_id = %s", (job_id,)
            )
            row = await cursor.fetchone()
            return ScheduledTask.from_row(row) if row else None

    async def list_active_tasks(
        self, user_id: str, chat_id: str | None = None
    ) -> List[ScheduledTask]:
        """List active tasks for a user. Filter by user_id, optionally by chat_id."""
        # If chat_id provided, filter by both user_id AND chat_id for precise results
        if chat_id:
            query = "SELECT * FROM scheduled_tasks WHERE user_id = %s AND chat_id = %s AND is_active = TRUE ORDER BY created_at DESC"
            params = (user_id, chat_id)
        else:
            # Only filter by user_id
            query = "SELECT * FROM scheduled_tasks WHERE user_id = %s AND is_active = TRUE ORDER BY created_at DESC"
            params = (user_id,)

        async with self._pool.connection() as conn:
            cursor = await conn.execute(query, params)
            rows = await cursor.fetchall()
            return [ScheduledTask.from_row(row) for row in rows]

    async def list_all_tasks(
        self, include_inactive: bool = False
    ) -> List[ScheduledTask]:
        query = "SELECT * FROM scheduled_tasks"
        if not include_inactive:
            query += " WHERE is_active = TRUE"
        query += " ORDER BY created_at DESC"

        async with self._pool.connection() as conn:
            cursor = await conn.execute(query)
            rows = await cursor.fetchall()
            return [ScheduledTask.from_row(row) for row in rows]

    async def list_all_active_tasks(self) -> List[ScheduledTask]:
        query = "SELECT * FROM scheduled_tasks WHERE is_active = TRUE"
        async with self._pool.connection() as conn:
            cursor = await conn.execute(query)
            rows = await cursor.fetchall()
            return [ScheduledTask.from_row(row) for row in rows]

    async def update_task_status(self, job_id: str, is_active: bool) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(
                "UPDATE scheduled_tasks SET is_active = %s WHERE job_id = %s",
                (is_active, job_id),
            )
            await conn.commit()

    async def update_next_run_time(self, job_id: str, next_run_time: Optional[str]) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(
                "UPDATE scheduled_tasks SET next_run_time = %s WHERE job_id = %s",
                (next_run_time, job_id),
            )
            await conn.commit()


# ── Factory ──────────────────────────────────────────────────


def create_scheduler_storage(backend: str = "sqlite", **kwargs) -> TaskStorage:
    """Factory method to create storage backend."""
    if backend == "sqlite":
        db_path = kwargs.get("db_path") or settings.scheduler.sqlite_path
        return SQLiteTaskStorage(db_path)

    if backend == "postgres":
        uri = kwargs.get("uri") or settings.scheduler_postgres_uri
        if not uri:
            # Fallback to general checkpoint URI if scheduler-specific one not set
            uri = settings.checkpoint_postgres_uri

        if not uri:
             raise ValueError("Scheduler Postgres URI not configured (set SCHEDULER_POSTGRES_URI or CHECKPOINT_POSTGRES_URI)")

        return PostgresTaskStorage(uri)

    raise ValueError(f"Unknown scheduler storage backend: {backend}")

