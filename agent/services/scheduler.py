"""Scheduler Service — APScheduler-based task scheduling with SQLite persistence.

Architecture:
- APScheduler AsyncIOScheduler chạy jobs in-memory
- SQLite lưu metadata để persist qua restart
- On startup, load all active tasks từ SQLite và re-register với APScheduler
- Notification callbacks cho phép decouple gửi tin nhắn tới bất kỳ interface
"""

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Protocol, runtime_checkable

import aiosqlite
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from agent.config import settings
from agent.services.event_bus import Event, get_event_bus

logger = logging.getLogger(__name__)


# ── Notification Protocol ────────────────────────────────────


@runtime_checkable
class NotificationCallback(Protocol):
    """Protocol cho việc gửi notification tới user.

    Mỗi messenger bot implement protocol này và đăng ký
    với SchedulerService để nhận kết quả scheduled tasks.
    """

    async def send_notification(self, chat_id: str, message: str) -> None: ...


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
    schedule_params: dict  # {"hour": 8} or {"minutes": 30} or {"delay_minutes": 5}
    description: str
    created_at: str
    is_active: bool = True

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
        }


# ── Scheduler Service ────────────────────────────────────────


class SchedulerService:
    """Quản lý scheduled tasks bằng APScheduler + SQLite persistence.

    Lifecycle:
        scheduler = get_scheduler()
        await scheduler.start()      # Init DB + APScheduler + restore jobs
        ...
        await scheduler.stop()       # Shutdown APScheduler

    Registration:
        scheduler.register_notifier("telegram", telegram_bot_instance)

    Usage (from tools):
        job_id = await scheduler.add_job(user_id=..., task=..., ...)
        jobs = await scheduler.list_jobs(user_id)
        await scheduler.remove_job(job_id, user_id)
    """

    def __init__(self, db_path: str | None = None):
        self._db_path = db_path or str(
            Path.home() / ".kaka-agent" / "data" / "scheduler.db"
        )
        self._scheduler: AsyncIOScheduler | None = None
        self._notifiers: dict[str, NotificationCallback] = {}
        self._agent = None  # Lazy-created shared agent cho job execution
        self._started = False

    @property
    def is_started(self) -> bool:
        return self._started

    # ── Lifecycle ─────────────────────────────────────────────

    async def start(self) -> None:
        """Start scheduler service: init DB, APScheduler, restore jobs."""
        if self._started:
            return

        # Ensure DB directory exists
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)

        # Initialize SQLite tables
        await self._init_db()

        # Create & start APScheduler
        self._scheduler = AsyncIOScheduler()
        self._scheduler.start()

        # Restore persisted jobs
        await self._restore_jobs()

        self._started = True
        logger.info("SchedulerService started (db=%s)", self._db_path)

    async def stop(self) -> None:
        """Stop scheduler service."""
        if not self._started:
            return
        if self._scheduler:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None
        self._started = False
        logger.info("SchedulerService stopped")

    # ── Notifier Management ──────────────────────────────────

    def register_notifier(
        self, interface_type: str, callback: NotificationCallback
    ) -> None:
        """Đăng ký notification callback cho một interface type.

        Args:
            interface_type: Loại interface ("telegram", "discord", ...)
            callback: Object implement send_notification()
        """
        self._notifiers[interface_type] = callback
        logger.info("Registered notifier for '%s'", interface_type)

    def unregister_notifier(self, interface_type: str) -> None:
        """Hủy đăng ký notifier."""
        self._notifiers.pop(interface_type, None)

    # ── Job Management (public API) ──────────────────────────

    async def add_job(
        self,
        user_id: str,
        interface_type: str,
        chat_id: str,
        task: str,
        schedule_type: str,
        schedule_params: dict,
        description: str = "",
    ) -> str:
        """Tạo scheduled job mới.

        Args:
            user_id: ID user sở hữu job
            interface_type: Interface gửi kết quả ("telegram", "discord")
            chat_id: ID chat/channel để gửi kết quả
            task: Nội dung task cho AI thực hiện
            schedule_type: "cron", "interval", hoặc "once"
            schedule_params: Params cho trigger (ví dụ: {"hour": 8}, {"minutes": 30}, {"delay_minutes": 5})
            description: Mô tả ngắn cho job

        Returns:
            job_id: ID của job vừa tạo
        """
        job_id = f"sched_{uuid.uuid4().hex[:12]}"
        thread_id = f"sched_{job_id}"
        now = datetime.now().isoformat()

        task_meta = ScheduledTask(
            job_id=job_id,
            user_id=user_id,
            interface_type=interface_type,
            chat_id=chat_id,
            task=task,
            thread_id=thread_id,
            schedule_type=schedule_type,
            schedule_params=schedule_params,
            description=description,
            created_at=now,
        )

        # Persist to SQLite
        await self._save_task(task_meta)

        # Register with APScheduler
        self._add_apscheduler_job(task_meta)

        # Publish event
        event_bus = get_event_bus()
        await event_bus.publish(
            Event(
                type="schedule-update",
                data={
                    "action": "created",
                    "job_id": job_id,
                    "description": description,
                    "schedule_type": schedule_type,
                },
            )
        )

        logger.info("Added scheduled job %s for user %s", job_id, user_id)
        return job_id

    async def list_jobs(
        self, user_id: str, chat_id: str | None = None
    ) -> list[ScheduledTask]:
        """Liệt kê tất cả active jobs của user.

        Tìm jobs mà user_id HOẶC chat_id khớp, để schedules tạo từ
        dashboard (user_id='dashboard', chat_id=<real_user_id>) vẫn
        hiển thị cho chat agent.
        """
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            if chat_id and chat_id != user_id:
                async with db.execute(
                    "SELECT * FROM scheduled_tasks "
                    "WHERE (user_id = ? OR chat_id = ?) AND is_active = 1"
                    " ORDER BY created_at DESC",
                    (user_id, chat_id),
                ) as cursor:
                    rows = await cursor.fetchall()
            else:
                async with db.execute(
                    "SELECT * FROM scheduled_tasks "
                    "WHERE (user_id = ? OR chat_id = ?) AND is_active = 1"
                    " ORDER BY created_at DESC",
                    (user_id, user_id),
                ) as cursor:
                    rows = await cursor.fetchall()
            return [self._row_to_task(row) for row in rows]

    async def list_all_jobs(
        self, include_inactive: bool = False
    ) -> list[ScheduledTask]:
        """Liệt kê tất cả jobs (dashboard admin view).

        Args:
            include_inactive: Nếu True, trả về cả jobs đã bị deactivate.
        """
        query = "SELECT * FROM scheduled_tasks"
        if not include_inactive:
            query += " WHERE is_active = 1"
        query += " ORDER BY created_at DESC"

        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query) as cursor:
                rows = await cursor.fetchall()
                return [self._row_to_task(row) for row in rows]

    async def toggle_job(self, job_id: str) -> ScheduledTask | None:
        """Toggle is_active cho một job (pause / resume).

        Returns:
            Updated ScheduledTask hoặc None nếu không tìm thấy.
        """
        task = await self._load_task(job_id)
        if not task:
            return None

        new_active = not task.is_active
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "UPDATE scheduled_tasks SET is_active = ? WHERE job_id = ?",
                (int(new_active), job_id),
            )
            await db.commit()

        if new_active:
            # Resume — re-register với APScheduler
            task.is_active = True
            if task.schedule_type != "once":
                self._add_apscheduler_job(task)
            logger.info("Resumed job %s", job_id)
        else:
            # Pause — remove from APScheduler
            task.is_active = False
            try:
                if self._scheduler:
                    self._scheduler.remove_job(job_id)
            except Exception:
                pass
            logger.info("Paused job %s", job_id)

        # Publish event
        event_bus = get_event_bus()
        await event_bus.publish(
            Event(
                type="schedule-update",
                data={
                    "action": "resumed" if new_active else "paused",
                    "job_id": job_id,
                    "description": task.description,
                },
            )
        )

        return task

    async def force_remove_job(self, job_id: str) -> bool:
        """Xóa job bất kể ownership (dùng cho dashboard admin).

        Returns:
            True nếu xóa thành công.
        """
        task = await self._load_task(job_id)
        if not task:
            return False

        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "UPDATE scheduled_tasks SET is_active = 0 WHERE job_id = ?",
                (job_id,),
            )
            await db.commit()

        try:
            if self._scheduler:
                self._scheduler.remove_job(job_id)
        except Exception:
            pass

        # Publish event
        event_bus = get_event_bus()
        await event_bus.publish(
            Event(
                type="schedule-update",
                data={
                    "action": "removed",
                    "job_id": job_id,
                    "description": task.description,
                },
            )
        )

        logger.info("Force-removed job %s", job_id)
        return True

    async def remove_job(
        self, job_id: str, user_id: str, chat_id: str | None = None
    ) -> bool:
        """Hủy scheduled job (kiểm tra ownership bằng user_id HOẶC chat_id).

        Args:
            job_id: ID job cần hủy
            user_id: ID user yêu cầu hủy
            chat_id: Chat ID (Telegram/Discord) — nếu schedule
                     được tạo với chat_id này, user được phép hủy.

        Returns:
            True nếu hủy thành công, False nếu không tìm thấy hoặc không phải owner
        """
        async with aiosqlite.connect(self._db_path) as db:
            async with db.execute(
                "SELECT user_id, chat_id FROM scheduled_tasks "
                "WHERE job_id = ? AND is_active = 1",
                (job_id,),
            ) as cursor:
                row = await cursor.fetchone()
                if not row:
                    return False
                row_user_id, row_chat_id = row[0], row[1]
                # Ownership check: user_id match OR chat_id match
                if row_user_id != user_id and (
                    not chat_id or row_chat_id != chat_id
                ):
                    return False

            await db.execute(
                "UPDATE scheduled_tasks SET is_active = 0 WHERE job_id = ?",
                (job_id,),
            )
            await db.commit()

        # Remove from APScheduler
        try:
            if self._scheduler:
                self._scheduler.remove_job(job_id)
        except Exception:
            pass  # Job có thể đã bị xóa

        # Publish event
        event_bus = get_event_bus()
        await event_bus.publish(
            Event(
                type="schedule-update",
                data={"action": "removed", "job_id": job_id},
            )
        )

        logger.info("Removed job %s for user %s", job_id, user_id)
        return True

    # ── Job Execution (called by APScheduler) ────────────────

    async def _execute_job(self, job_id: str) -> None:
        """Thực thi scheduled job — callback từ APScheduler.

        Flow:
        1. Load metadata từ SQLite
        2. Tạo/dùng shared agent
        3. Inject HumanMessage vào separate thread (giữ đúng format user→ai)
        4. Lấy kết quả → gửi qua notification callback
        """
        task = await self._load_task(job_id)
        if not task:
            logger.error("Job %s not found in DB", job_id)
            return

        logger.info("Executing scheduled job %s: %s", job_id, task.task)

        try:
            # Lazy-create shared agent
            if self._agent is None:
                from agent.core import create_agent

                self._agent = create_agent()

            # Chạy agent với separate thread_id — giữ đúng cấu trúc HumanMessage → AIMessage
            from langchain_core.messages import HumanMessage

            result = await self._agent.ainvoke(
                {
                    "messages": [HumanMessage(content=task.task)],
                    "working_dir": ".",
                },
                config={
                    "configurable": {"thread_id": task.thread_id},
                    "recursion_limit": settings.recursion_limit,
                },
            )

            response = result["messages"][-1].content

            # Gửi kết quả qua notification callback
            notifier = self._notifiers.get(task.interface_type)
            if notifier:
                header = f"📅 **Scheduled Task**: {task.description or task.task[:80]}\n\n"
                await notifier.send_notification(task.chat_id, header + response)
            else:
                logger.warning(
                    "No notifier for interface '%s', result dropped",
                    task.interface_type,
                )

        except Exception as e:
            logger.error(
                "Failed to execute job %s: %s", job_id, e, exc_info=True
            )
            # Cố gắng thông báo lỗi cho user
            notifier = self._notifiers.get(task.interface_type)
            if notifier:
                try:
                    await notifier.send_notification(
                        task.chat_id,
                        f"❌ Scheduled task thất bại: "
                        f"{task.description or task.task[:80]}\nLỗi: {e}",
                    )
                except Exception:
                    logger.error("Failed to send error notification", exc_info=True)

        # Auto-deactivate one-shot jobs sau khi chạy xong
        if task.schedule_type == "once":
            await self._deactivate_job(job_id)

    # ── SQLite Operations ────────────────────────────────────

    async def _init_db(self) -> None:
        """Tạo bảng scheduled_tasks nếu chưa tồn tại."""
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
                    is_active INTEGER DEFAULT 1
                )
            """)
            await db.commit()

    async def _save_task(self, t: ScheduledTask) -> None:
        """Lưu task metadata vào SQLite."""
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """INSERT INTO scheduled_tasks
                   (job_id, user_id, interface_type, chat_id, task, thread_id,
                    schedule_type, schedule_params, description, created_at, is_active)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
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
                ),
            )
            await db.commit()

    async def _deactivate_job(self, job_id: str) -> None:
        """Đánh dấu job là inactive trong DB (dùng cho one-shot jobs)."""
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "UPDATE scheduled_tasks SET is_active = 0 WHERE job_id = ?",
                (job_id,),
            )
            await db.commit()
        logger.info("Deactivated one-shot job %s", job_id)

    async def _load_task(self, job_id: str) -> ScheduledTask | None:
        """Load task metadata từ SQLite."""
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM scheduled_tasks WHERE job_id = ?", (job_id,)
            ) as cursor:
                row = await cursor.fetchone()
                return self._row_to_task(row) if row else None

    async def _restore_jobs(self) -> None:
        """Khôi phục tất cả active jobs từ SQLite khi startup.

        Skip 'once' jobs vì chúng dùng DateTrigger với thời gian tuyệt đối
        — nếu đã qua thì không có ý nghĩa nữa. Tự deactivate them.
        """
        restored = 0
        skipped_once = []

        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM scheduled_tasks WHERE is_active = 1"
            ) as cursor:
                rows = await cursor.fetchall()
                for row in rows:
                    task = self._row_to_task(row)

                    # Skip one-shot jobs — run_date đã qua
                    if task.schedule_type == "once":
                        skipped_once.append(task.job_id)
                        continue

                    self._add_apscheduler_job(task)
                    logger.info("Restored scheduled job %s", task.job_id)
                    restored += 1

        # Deactivate stale one-shot jobs
        if skipped_once:
            async with aiosqlite.connect(self._db_path) as db:
                placeholders = ",".join("?" * len(skipped_once))
                await db.execute(
                    f"UPDATE scheduled_tasks SET is_active = 0 "
                    f"WHERE job_id IN ({placeholders})",
                    skipped_once,
                )
                await db.commit()
            logger.info(
                "Deactivated %d stale one-shot job(s)", len(skipped_once)
            )

        if restored:
            logger.info("Restored %d scheduled job(s)", restored)

    def _add_apscheduler_job(self, task: ScheduledTask) -> None:
        """Đăng ký job với APScheduler in-memory."""
        if not self._scheduler:
            return

        if task.schedule_type == "cron":
            trigger = CronTrigger(**task.schedule_params)
        elif task.schedule_type == "interval":
            # Đặt start_date = now + interval để KHÔNG fire ngay lần đầu
            interval_delta = timedelta(**task.schedule_params)
            trigger = IntervalTrigger(
                **task.schedule_params,
                start_date=datetime.now() + interval_delta,
            )
        elif task.schedule_type == "once":
            delay = task.schedule_params.get("delay_minutes", 0)
            run_date = datetime.now() + timedelta(minutes=delay)
            trigger = DateTrigger(run_date=run_date)
        else:
            logger.error("Unknown schedule type: %s", task.schedule_type)
            return

        self._scheduler.add_job(
            self._execute_job,
            trigger=trigger,
            id=task.job_id,
            args=[task.job_id],
            replace_existing=True,
        )

    @staticmethod
    def _row_to_task(row) -> ScheduledTask:
        """Convert SQLite row → ScheduledTask dataclass."""
        return ScheduledTask(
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
        )


# ── Singleton ────────────────────────────────────────────────

_scheduler_service: Optional[SchedulerService] = None


def get_scheduler() -> SchedulerService:
    """Lấy singleton SchedulerService instance."""
    global _scheduler_service
    if _scheduler_service is None:
        _scheduler_service = SchedulerService()
    return _scheduler_service
