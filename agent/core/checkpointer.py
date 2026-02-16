"""Checkpointer factory — tạo LangGraph checkpoint backend từ config.

Thiết kế để dễ dàng chuyển đổi giữa các backend:
- memory: InMemorySaver (dev/test)
- sqlite: HybridSqliteSaver (agent cá nhân - mặc định)
    Hoạt động cả sync (CLI, invoke) lẫn async (FastAPI, messenger bots)
- postgres: PostgresSaver (multi-user production)

Đổi backend chỉ cần set env var: CHECKPOINTER_BACKEND=postgres

Tất cả backend đều implement BaseCheckpointSaver nên graph compile
không cần thay đổi gì.
"""

import sqlite3
from pathlib import Path
from typing import Any, AsyncIterator, Iterator, Optional, Sequence

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver

from agent.config import CheckpointerBackend, settings


class HybridSqliteSaver(BaseCheckpointSaver):
    """SQLite checkpointer hoạt động cả sync lẫn async context.

    - Sync calls (CLI, direct invoke) → delegate cho SqliteSaver (sqlite3)
    - Async calls (FastAPI, messenger bots) → delegate cho AsyncSqliteSaver (aiosqlite)

    AsyncSqliteSaver được tạo lazily khi cần (vì cần running event loop).
    """

    def __init__(self, db_path: str):
        super().__init__()
        self._db_path = db_path
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._sync = SqliteSaver(self._conn)
        self._sync.setup()
        self._async: Optional[Any] = None
        self._async_loop: Optional[Any] = None  # Track event loop

    async def _get_async(self):
        """Lazy-init AsyncSqliteSaver — tạo mới nếu event loop thay đổi."""
        import asyncio

        current_loop = asyncio.get_running_loop()
        # Tạo lại nếu chưa init hoặc event loop đã thay đổi
        if self._async is None or self._async_loop is not current_loop:
            import aiosqlite
            from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

            conn = await aiosqlite.connect(self._db_path)
            await conn.execute("PRAGMA journal_mode=WAL;")
            self._async = AsyncSqliteSaver(conn)
            await self._async.setup()
            self._async_loop = current_loop
        return self._async

    # ── Sync methods → SqliteSaver ──

    def get_next_version(self, current: str | None, channel: None) -> str:
        """Delegate sang SqliteSaver — dùng string versions."""
        return self._sync.get_next_version(current, channel)

    def get_tuple(self, config: RunnableConfig) -> Optional[CheckpointTuple]:
        return self._sync.get_tuple(config)

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return self._sync.put(config, checkpoint, metadata, new_versions)

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        return self._sync.put_writes(config, writes, task_id, task_path)

    def list(
        self,
        config: Optional[RunnableConfig],
        *,
        filter: Optional[dict[str, Any]] = None,
        before: Optional[RunnableConfig] = None,
        limit: Optional[int] = None,
    ) -> Iterator[CheckpointTuple]:
        yield from self._sync.list(config, filter=filter, before=before, limit=limit)

    # ── Async methods → AsyncSqliteSaver (lazy) ──

    async def aget_tuple(self, config: RunnableConfig) -> Optional[CheckpointTuple]:
        saver = await self._get_async()
        return await saver.aget_tuple(config)

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        saver = await self._get_async()
        return await saver.aput(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        saver = await self._get_async()
        return await saver.aput_writes(config, writes, task_id, task_path)

    async def alist(
        self,
        config: Optional[RunnableConfig],
        *,
        filter: Optional[dict[str, Any]] = None,
        before: Optional[RunnableConfig] = None,
        limit: Optional[int] = None,
    ) -> AsyncIterator[CheckpointTuple]:
        saver = await self._get_async()
        async for item in saver.alist(
            config, filter=filter, before=before, limit=limit
        ):
            yield item

    # ── Delete thread — xóa thật sự records khỏi DB ──

    def delete_thread(self, thread_id: str) -> None:
        """Xóa toàn bộ checkpoint data của một thread khỏi SQLite.

        DELETE rows từ cả bảng checkpoints và writes, sau đó
        chạy VACUUM để thu hồi dung lượng file.

        Args:
            thread_id: Thread identifier cần xóa.
        """
        self._conn.execute("DELETE FROM writes WHERE thread_id = ?", (thread_id,))
        self._conn.execute(
            "DELETE FROM checkpoints WHERE thread_id = ?", (thread_id,)
        )
        self._conn.commit()

    async def adelete_thread(self, thread_id: str) -> None:
        """Async version — xóa toàn bộ checkpoint data của một thread.

        Args:
            thread_id: Thread identifier cần xóa.
        """
        saver = await self._get_async()
        # AsyncSqliteSaver wraps aiosqlite connection
        await saver.conn.execute(
            "DELETE FROM writes WHERE thread_id = ?", (thread_id,)
        )
        await saver.conn.execute(
            "DELETE FROM checkpoints WHERE thread_id = ?", (thread_id,)
        )
        await saver.conn.commit()

    def vacuum(self) -> None:
        """Thu hồi dung lượng file SQLite sau khi xóa data."""
        self._conn.execute("VACUUM")

    def wal_checkpoint(self) -> None:
        """Flush WAL file về main DB và truncate WAL.

        WAL mode giữ data trong .db-wal file. Nếu không checkpoint,
        file .db sẽ trống còn .db-wal tăng liên tục.
        Gọi method này để đồng bộ WAL → main DB.
        """
        self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def close(self) -> None:
        """Đóng sync connection — flush WAL trước khi close.

        Gọi khi shutdown để đảm bảo data được ghi về file .db.
        """
        try:
            self.wal_checkpoint()
        except Exception:
            pass
        try:
            self._conn.close()
        except Exception:
            pass

    async def aclose(self) -> None:
        """Đóng cả async và sync connections — flush WAL trước.

        Gọi khi async shutdown (dashboard, bots).
        """
        # Close async connection trước
        if self._async is not None:
            try:
                await self._async.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                await self._async.conn.close()
            except Exception:
                pass
            self._async = None
            self._async_loop = None
        # Close sync connection
        self.close()


class HybridPostgresSaver(BaseCheckpointSaver):
    """Postgres checkpointer hoạt động cả sync lẫn async context.

    Tương tự HybridSqliteSaver, dùng 2 connection riêng biệt:
    - Sync: psycopg.Connection (cho CLI/scripts)
    - Async: psycopg.AsyncConnection (cho FastAPI/bots)
    """

    def __init__(self, uri: str):
        super().__init__()
        self._uri = uri
        # Sync init — prepare_threshold=None disable hoàn toàn prepared statements
        # (prepare_threshold=0 sẽ prepare TẤT CẢ queries → gây DuplicatePreparedStatement)
        from psycopg import connect
        self._sync_conn = connect(uri, autocommit=True, prepare_threshold=None)

        from langgraph.checkpoint.postgres import PostgresSaver
        self._sync = PostgresSaver(self._sync_conn)
        self._sync.setup()

        # Async state
        self._async: Optional[Any] = None
        self._async_pool: Optional[Any] = None # AsyncConnectionPool
        self._async_loop: Optional[Any] = None

    async def _get_async(self):
        """Lazy-init AsyncPostgresSaver."""
        import asyncio

        current_loop = asyncio.get_running_loop()
        if self._async is None or self._async_loop is not current_loop:
            # Close old pool nếu đang recreate do event loop thay đổi
            if self._async_pool is not None:
                try:
                    await self._async_pool.close()
                except Exception:
                    pass
                self._async = None
                self._async_pool = None

            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
            from psycopg_pool import AsyncConnectionPool

            # prepare_threshold=None: disable hoàn toàn prepared statements
            # Tránh DuplicatePreparedStatement khi pool reuse connections
            self._async_pool = AsyncConnectionPool(
                self._uri, open=False,
                kwargs={"autocommit": True, "prepare_threshold": None},
            )
            await self._async_pool.open()

            self._async = AsyncPostgresSaver(self._async_pool)
            await self._async.setup()
            self._async_loop = current_loop

        return self._async

    # ── Sync methods ──

    def get_next_version(self, current: str | None, channel: None) -> str:
        return self._sync.get_next_version(current, channel)

    def get_tuple(self, config: RunnableConfig) -> Optional[CheckpointTuple]:
        return self._sync.get_tuple(config)

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return self._sync.put(config, checkpoint, metadata, new_versions)

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        return self._sync.put_writes(config, writes, task_id, task_path)

    def list(
        self,
        config: Optional[RunnableConfig],
        *,
        filter: Optional[dict[str, Any]] = None,
        before: Optional[RunnableConfig] = None,
        limit: Optional[int] = None,
    ) -> Iterator[CheckpointTuple]:
        yield from self._sync.list(config, filter=filter, before=before, limit=limit)

    # ── Async methods ──

    async def aget_tuple(self, config: RunnableConfig) -> Optional[CheckpointTuple]:
        saver = await self._get_async()
        return await saver.aget_tuple(config)

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        saver = await self._get_async()
        return await saver.aput(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        saver = await self._get_async()
        return await saver.aput_writes(config, writes, task_id, task_path)

    async def alist(
        self,
        config: Optional[RunnableConfig],
        *,
        filter: Optional[dict[str, Any]] = None,
        before: Optional[RunnableConfig] = None,
        limit: Optional[int] = None,
    ) -> AsyncIterator[CheckpointTuple]:
        saver = await self._get_async()
        async for item in saver.alist(
            config, filter=filter, before=before, limit=limit
        ):
            yield item



def _create_memory_checkpointer() -> BaseCheckpointSaver:
    """Tạo in-memory checkpointer — mất data khi restart."""
    return MemorySaver()


def _create_sqlite_checkpointer(db_path: str | None = None) -> BaseCheckpointSaver:
    """Tạo SQLite checkpointer — persistent, phù hợp agent cá nhân.

    Dùng HybridSqliteSaver để hỗ trợ cả sync (CLI) và async (FastAPI, bots).
    Tự động tạo thư mục cha và file DB nếu chưa tồn tại.

    Args:
        db_path: Đường dẫn file .db. Mặc định từ settings.
    """
    path = Path(db_path or settings.checkpoint_sqlite_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return HybridSqliteSaver(str(path))


def _create_postgres_checkpointer(uri: str | None = None) -> BaseCheckpointSaver:
    """Tạo PostgreSQL checkpointer — cho multi-user production.

    Yêu cầu cài thêm: uv add langgraph-checkpoint-postgres 'psycopg[binary]'

    Args:
        uri: PostgreSQL connection URI. Mặc định từ settings.
    """
    try:
        from langgraph.checkpoint.postgres import PostgresSaver
    except ImportError:
        raise ImportError(
            "PostgreSQL checkpointer chưa được cài đặt.\n"
            "Cài bằng: uv add langgraph-checkpoint-postgres 'psycopg[binary]'"
        )

    conn_string = uri or settings.checkpoint_postgres_uri
    if not conn_string:
        raise ValueError(
            "Chưa cấu hình CHECKPOINT_POSTGRES_URI.\n"
            "Set env var hoặc thêm vào .env: CHECKPOINT_POSTGRES_URI=postgresql://..."
        )

    try:
        # Kiểm tra thêm psycopg-pool và module async
        import psycopg_pool
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from psycopg import connect
    except ImportError:
        raise ImportError(
            "Thiếu dependencies cho Postgres.\n"
            "Cài bằng: uv add langgraph-checkpoint-postgres 'psycopg[binary]' psycopg-pool"
        )

    return HybridPostgresSaver(conn_string)


_FACTORY = {
    CheckpointerBackend.MEMORY: _create_memory_checkpointer,
    CheckpointerBackend.SQLITE: _create_sqlite_checkpointer,
    CheckpointerBackend.POSTGRES: _create_postgres_checkpointer,
}


def create_checkpointer(
    backend: CheckpointerBackend | str | None = None,
    **kwargs,
) -> BaseCheckpointSaver:
    """Factory tạo checkpointer dựa trên backend config.

    Args:
        backend: Loại backend. Mặc định đọc từ settings.checkpointer_backend.
        **kwargs: Truyền thêm cho từng backend cụ thể
            (vd: db_path cho sqlite, uri cho postgres).

    Returns:
        BaseCheckpointSaver instance, sẵn sàng truyền vào graph.compile().

    Examples:
        # Dùng config mặc định (sqlite)
        checkpointer = create_checkpointer()

        # Override backend cho test
        checkpointer = create_checkpointer("memory")

        # Custom SQLite path
        checkpointer = create_checkpointer("sqlite", db_path="/tmp/test.db")
    """
    if backend is None:
        backend = settings.checkpointer_backend
    elif isinstance(backend, str):
        backend = CheckpointerBackend(backend)

    factory_fn = _FACTORY.get(backend)
    if factory_fn is None:
        raise ValueError(
            f"Backend không hợp lệ: {backend}. "
            f"Chọn: {', '.join(b.value for b in CheckpointerBackend)}"
        )

    return factory_fn(**kwargs)
