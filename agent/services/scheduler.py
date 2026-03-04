"""Scheduler Service — APScheduler-based task scheduling with task storage abstraction.

Architecture:
- APScheduler AsyncIOScheduler runs jobs in-memory
- TaskStorage (Factory Pattern) handles persistence (SQLite, Postgres, etc.)
- On startup, load all active tasks from storage and re-register with APScheduler
- Notification callbacks decouple message sending to interfaces
"""

import logging
import uuid
import zoneinfo
from datetime import datetime, timedelta
from typing import Protocol, runtime_checkable, Callable, Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from agent.config import settings
from agent.services.event_bus import Event
from agent.services.scheduler_storage import (
    ScheduledTask,
    create_scheduler_storage,
)

logger = logging.getLogger(__name__)


# ── Scheduler Service ────────────────────────────────────────


class SchedulerService:
    """Manages scheduled tasks using APScheduler + TaskStorage persistence.

    Lifecycle:
        scheduler = get_scheduler()
        await scheduler.start()      # Init Storage + APScheduler + restore jobs
        ...
        await scheduler.stop()       # Shutdown APScheduler
    """

    def __init__(self, db_path: str | None = None, agent_factory: Callable[[], Any] | None = None, event_bus=None):
        # Use Factory to create storage backend
        # Pass db_path if provided, otherwise factory uses settings
        backend = settings.scheduler_backend
        self.storage = create_scheduler_storage(backend, db_path=db_path)

        self._scheduler: AsyncIOScheduler | None = None
        self._agent_factory = agent_factory
        self._event_bus = event_bus
        self._started = False

    @property
    def is_started(self) -> bool:
        return self._started

    # ── Lifecycle ─────────────────────────────────────────────

    async def start(self) -> None:
        """Start scheduler service: init Storage, APScheduler, restore jobs."""
        if self._started:
            return

        # Initialize Storage (create tables, etc.)
        await self.storage.start()

        # Create & start APScheduler với đúng timezone
        tz = zoneinfo.ZoneInfo(settings.scheduler.timezone)
        self._scheduler = AsyncIOScheduler(timezone=tz)
        self._scheduler.start()

        # Restore persisted jobs
        await self._restore_jobs()

        self._started = True
        logger.info("SchedulerService started (timezone=%s)", settings.scheduler.timezone)

    async def stop(self) -> None:
        """Stop scheduler service."""
        if not self._started:
            return
        if self._scheduler:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None

        await self.storage.stop()

        self._started = False
        logger.info("SchedulerService stopped")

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
        """Create a new scheduled job."""
        # Enforce max_jobs_per_user
        existing = await self.storage.list_active_tasks(user_id, chat_id)
        max_jobs = settings.scheduler.max_jobs_per_user
        if len(existing) >= max_jobs:
            raise ValueError(
                f"Bạn đã đạt giới hạn {max_jobs} scheduled jobs. "
                f"Vui lòng hủy jobs cũ trước khi tạo mới."
            )

        job_id = f"sched_{uuid.uuid4().hex[:12]}"
        thread_id = f"sched_{job_id}"
        now = datetime.now()
        now_iso = now.isoformat()

        # Tính next_run_time ngay lúc tạo job
        if schedule_type == "once":
            delay = schedule_params.get("delay_minutes", 0)
            next_run_time = (now + timedelta(minutes=delay)).isoformat()
        elif schedule_type == "interval":
            next_run_time = (now + timedelta(**schedule_params)).isoformat()
        else:  # cron: APScheduler tự tính
            next_run_time = None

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
            created_at=now_iso,
            next_run_time=next_run_time,
        )

        # Persist to Storage
        await self.storage.save_task(task_meta)

        # Register with APScheduler
        self._add_apscheduler_job(task_meta)

        # Publish event
        await self._publish_event(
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
        """List active jobs for user."""
        return await self.storage.list_active_tasks(user_id, chat_id)

    async def list_all_jobs(
        self, include_inactive: bool = False
    ) -> list[ScheduledTask]:
        """List all jobs (admin view)."""
        return await self.storage.list_all_tasks(include_inactive)

    async def toggle_job(self, job_id: str) -> ScheduledTask | None:
        """Toggle is_active for a job."""
        task = await self.storage.get_task(job_id)
        if not task:
            return None

        new_active = not task.is_active
        await self.storage.update_task_status(job_id, new_active)
        task.is_active = new_active  # Update local object for return

        if new_active:
            # Resume — re-register with APScheduler
            if task.schedule_type != "once":
                self._add_apscheduler_job(task)
            logger.info("Resumed job %s", job_id)
        else:
            # Pause — remove from APScheduler
            try:
                if self._scheduler:
                    self._scheduler.remove_job(job_id)
            except Exception:
                pass
            logger.info("Paused job %s", job_id)

        # Publish event
        await self._publish_event(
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
        """Force delete job (admin)."""
        task = await self.storage.get_task(job_id)
        if not task:
            return False

        # Soft delete (set inactive)
        await self.storage.update_task_status(job_id, False)

        try:
            if self._scheduler:
                self._scheduler.remove_job(job_id)
        except Exception:
            pass

        # Publish event
        await self._publish_event(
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
        """Cancel scheduled job (check ownership)."""
        task = await self.storage.get_task(job_id)
        if not task:
            return False

        # Ownership check
        if task.user_id != user_id and (not chat_id or task.chat_id != chat_id):
            return False

        await self.storage.update_task_status(job_id, False)

        # Remove from APScheduler
        try:
            if self._scheduler:
                self._scheduler.remove_job(job_id)
        except Exception:
            pass

        # Publish event
        await self._publish_event(
            Event(
                type="schedule-update",
                data={"action": "removed", "job_id": job_id},
            )
        )

        logger.info("Removed job %s for user %s", job_id, user_id)
        return True

    # ── Job Execution (called by APScheduler) ────────────────

    async def _execute_job(self, job_id: str) -> None:
        """Execute scheduled job callback."""
        task = await self.storage.get_task(job_id)
        if not task:
            logger.error("Job %s not found in DB", job_id)
            return

        logger.info("Executing scheduled job %s: %s", job_id, task.task)

        # 1. Tạo block AgentFacade cho job này (Isolated)
        if not self._agent_factory:
            logger.error("agent_factory not provided to SchedulerService, cannot execute job %s", job_id)
            return
            
        facade = self._agent_factory()

        # Dùng scheduler job_id riêng biệt chạy agent (để quá trình reasoning list_tool không ô nhiễm log user chat)
        job_thread_id = f"sched_exec_{job_id}"
        
        user_thread_id = task.chat_id if task.user_id == "dashboard" else task.user_id

        try:
            import asyncio
            response = await asyncio.wait_for(
                facade.run_task_isolated(task.task, thread_id=job_thread_id),
                timeout=300.0,
            )
        except asyncio.TimeoutError:
            logger.error("Job %s timed out after 300s", job_id)
            await self._publish_event(
                Event(
                    type="send-notification",
                    data={
                        "interface_type": task.interface_type,
                        "chat_id": task.chat_id,
                        "message": (
                            f"⏰ Scheduled task timeout: "
                            f"{task.description or task.task[:80]}\n"
                            f"Job bị hủy sau 5 phút."
                        ),
                    },
                )
            )
            if task.schedule_type == "once":
                await self.storage.update_task_status(job_id, False)
            return
        except Exception as e:
            logger.error("Failed to execute job %s: %s", job_id, e, exc_info=True)
            await self._publish_event(
                Event(
                    type="send-notification",
                    data={
                        "interface_type": task.interface_type,
                        "chat_id": task.chat_id,
                        "message": (
                            f"❌ Scheduled task thất bại: "
                            f"{task.description or task.task[:80]}\n"
                            f"Lỗi: {e}"
                        ),
                    },
                )
            )
            return

        # 3. Inject message vào user's thread (nơi cài đặt lịch)
        try:
            await facade.inject_exchange(
                human_content=f"[Scheduled Task] {task.task}",
                ai_content=response,
                thread_id=user_thread_id,
                # Metadata pass qua để có thể được dùng bởi checkpointer (tuỳ nhu cầu của tools)
                user_id=task.user_id,
                interface_type=task.interface_type,
                chat_id=task.chat_id
            )
        except Exception as e:
            # Drop silent log nếu inject fail (ví dụ memory saver lỗi nào đó), 
            # vẫn tiếp tục gửi notifier tới enduser
            logger.warning("inject_exchange failed for job %s vào thread %s: %s", job_id, user_thread_id, e)

        # 4. Gửi notification message thông báo lên ứng dụng cuối cho user
        header = f"📅 **Scheduled Task**: {task.description or task.task[:80]}\n\n"
        await self._publish_event(
            Event(
                type="send-notification",
                data={
                    "interface_type": task.interface_type,
                    "chat_id": task.chat_id,
                    "message": header + response,
                },
            )
        )

        # Cập nhật trạng thái sau khi chạy
        if task.schedule_type == "once":
            # One-shot: deactivate sau khi chạy
            await self.storage.update_task_status(job_id, False)
        elif task.schedule_type == "interval":
            # Cập nhật next_run_time = bây giờ + interval
            try:
                next_run = datetime.now() + timedelta(**task.schedule_params)
                await self.storage.update_next_run_time(job_id, next_run.isoformat())
            except Exception as e:
                logger.warning("Could not update next_run_time for %s: %s", job_id, e)

    # ── Internal Helpers ─────────────────────────────────────

    async def _restore_jobs(self) -> None:
        """Restore active jobs from storage at startup."""
        active_tasks = await self.storage.list_all_active_tasks()
        restored = 0
        skipped_stale = []

        now = datetime.now()
        for task in active_tasks:
            if task.schedule_type in ("once", "interval"):
                # Kiểm tra dựa trên next_run_time (chính xác hơn cách cũ)
                next_run_str = task.next_run_time
                if next_run_str:
                    try:
                        next_run_dt = datetime.fromisoformat(next_run_str)
                        if task.schedule_type == "once" and now > next_run_dt:
                            # One-shot đã qua hạn, bỏ qua
                            skipped_stale.append(task.job_id)
                            continue
                        # Interval: next_run_time vẫn trong tương lai, giữ lại
                    except Exception:
                        pass
                elif task.schedule_type == "once":
                    # Không có next_run_time (record cũ): fallback tính từ created_at
                    try:
                        delay = task.schedule_params.get("delay_minutes", 0)
                        created_dt = datetime.fromisoformat(task.created_at)
                        run_date = created_dt + timedelta(minutes=delay)
                        if now > run_date:
                            skipped_stale.append(task.job_id)
                            continue
                    except Exception:
                        pass

            self._add_apscheduler_job(task)
            logger.info("Restored scheduled job %s", task.job_id)
            restored += 1

        # Deactivate stale one-shot jobs
        for job_id in skipped_stale:
            await self.storage.update_task_status(job_id, False)

        if skipped_stale:
            logger.info("Deactivated %d stale job(s)", len(skipped_stale))
        if restored:
            logger.info("Restored %d scheduled job(s)", restored)

    def _add_apscheduler_job(self, task: ScheduledTask) -> None:
        """Register job with APScheduler."""
        if not self._scheduler:
            return

        if task.schedule_type == "cron":
            trigger = CronTrigger(**task.schedule_params)

        elif task.schedule_type == "interval":
            # Dùng next_run_time từ DB làm start_date (chính xác qua các lần restart)
            interval_delta = timedelta(**task.schedule_params)
            if task.next_run_time:
                try:
                    start_date = datetime.fromisoformat(task.next_run_time)
                except Exception:
                    start_date = datetime.now() + interval_delta
            else:
                # Fallback cho records cũ không có next_run_time
                start_date = datetime.now() + interval_delta
            trigger = IntervalTrigger(**task.schedule_params, start_date=start_date)

        elif task.schedule_type == "once":
            # Dùng next_run_time từ DB (cũ: tính từ created_at + delay)
            if task.next_run_time:
                try:
                    run_date = datetime.fromisoformat(task.next_run_time)
                except Exception:
                    run_date = datetime.now() + timedelta(minutes=5)
            else:
                # Fallback cho records cũ
                try:
                    created_dt = datetime.fromisoformat(task.created_at)
                    delay = task.schedule_params.get("delay_minutes", 0)
                    run_date = created_dt + timedelta(minutes=delay)
                except Exception:
                    run_date = datetime.now() + timedelta(minutes=5)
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


    async def _publish_event(self, event: Event) -> None:
        """Publish event tới EventBus nếu available."""
        if self._event_bus:
            try:
                await self._event_bus.publish(event)
            except Exception:
                pass  # EventBus failure should not break scheduler


# ── Singleton (via ServiceRegistry) ──────────────────────────


def get_scheduler() -> SchedulerService:
    """Get singleton SchedulerService instance."""
    from agent.services.registry import ServiceRegistry
    return ServiceRegistry.get(SchedulerService)
