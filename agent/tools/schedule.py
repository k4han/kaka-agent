"""Schedule Tools — AI tools cho việc quản lý scheduled tasks.

Cung cấp 3 tools:
- create_schedule: Tạo lịch chạy tự động
- list_schedules: Xem danh sách lịch hiện có
- cancel_schedule: Hủy lịch

Tools sử dụng RunnableConfig injection để nhận user_id, interface_type,
chat_id từ config — KHÔNG yêu cầu LLM cung cấp các giá trị này.
"""

import logging
from typing import Literal, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


# ── Input Schemas (chỉ chứa fields LLM cần cung cấp) ────────


class CreateScheduleInput(BaseModel):
    """Input schema cho create_schedule tool."""

    task: str = Field(
        description=(
            "The task/instruction for the AI to execute on schedule. "
            "Be specific and detailed about what to do."
        )
    )
    schedule_type: Literal["cron", "interval", "once"] = Field(
        description=(
            "Type of schedule: "
            "'once' for one-time delayed execution (e.g., 'in 5 minutes' → delay_minutes=5), "
            "'cron' for specific recurring times (e.g., daily at 8 AM), "
            "'interval' for recurring intervals (e.g., every 30 minutes)"
        )
    )
    # Cron fields (only used when schedule_type="cron")
    cron_hour: Optional[int] = Field(
        default=None,
        description="Hour (0-23) for cron schedule. E.g., 8 for 8 AM, 20 for 8 PM",
    )
    cron_minute: Optional[int] = Field(
        default=0,
        description="Minute (0-59) for cron schedule. Default: 0",
    )
    cron_day_of_week: Optional[str] = Field(
        default=None,
        description=(
            "Day(s) of week for cron. "
            "Examples: 'mon', 'mon-fri' (weekdays), 'sat,sun' (weekends). "
            "Omit for every day."
        ),
    )
    # Interval fields (only used when schedule_type="interval")
    interval_minutes: Optional[int] = Field(
        default=None,
        description="Interval in minutes between executions. Required for interval type.",
    )
    # Once/delay fields (only used when schedule_type="once")
    delay_minutes: Optional[int] = Field(
        default=None,
        description=(
            "Delay in minutes before one-time execution. Required for 'once' type. "
            "E.g., 'in 5 minutes' → delay_minutes=5, 'in 1 hour' → delay_minutes=60"
        ),
    )
    description: str = Field(
        default="",
        description="Short human-readable description of this schedule",
    )


class CancelScheduleInput(BaseModel):
    """Input schema cho cancel_schedule tool."""

    job_id: str = Field(description="The job ID to cancel (e.g., 'sched_abc123def456')")


# ── Toolkit ──────────────────────────────────────────────────


class ScheduleToolkit:
    """Toolkit cho scheduled task management.

    Usage:
        toolkit = ScheduleToolkit(scheduler=scheduler_service)
        tools = toolkit.get_tools()

    Tools sử dụng injected SchedulerService
    và RunnableConfig injection để lấy user metadata.
    """

    def __init__(self, scheduler=None):
        self._scheduler = scheduler

    async def _create_schedule(
        self,
        task: str,
        schedule_type: str,
        cron_hour: int | None = None,
        cron_minute: int = 0,
        cron_day_of_week: str | None = None,
        interval_minutes: int | None = None,
        delay_minutes: int | None = None,
        description: str = "",
        config: RunnableConfig = None,
    ) -> str:
        """Tạo scheduled task mới. config được LangChain tự inject."""
        scheduler = self._scheduler
        if not scheduler:
            from agent.services.core.provider import services
            from agent.services.scheduler.scheduler import SchedulerService
            scheduler = services.get(SchedulerService)
        if not scheduler.is_started:
            return (
                "❌ Scheduler service chưa khởi động. "
                "Vui lòng liên hệ admin để bật scheduler."
            )

        # Lấy user metadata từ RunnableConfig
        configurable = (config or {}).get("configurable", {})
        user_id = configurable.get(
            "user_id", configurable.get("thread_id", "unknown")
        )
        interface_type = configurable.get("interface_type", "unknown")
        chat_id = configurable.get("chat_id", user_id)

        # Build schedule params cho APScheduler trigger
        if schedule_type == "cron":
            params = {"minute": cron_minute}
            if cron_hour is not None:
                params["hour"] = cron_hour
            if cron_day_of_week is not None:
                params["day_of_week"] = cron_day_of_week
        elif schedule_type == "interval":
            if not interval_minutes or interval_minutes < 1:
                return "❌ interval_minutes phải >= 1 cho schedule_type='interval'"
            params = {"minutes": interval_minutes}
        elif schedule_type == "once":
            if not delay_minutes or delay_minutes < 1:
                return "❌ delay_minutes phải >= 1 cho schedule_type='once'"
            params = {"delay_minutes": delay_minutes}
        else:
            return f"❌ schedule_type không hợp lệ: '{schedule_type}'"

        try:
            job_id = await scheduler.add_job(
                user_id=user_id,
                interface_type=interface_type,
                chat_id=chat_id,
                task=task,
                schedule_type=schedule_type,
                schedule_params=params,
                description=description,
            )
        except Exception as e:
            logger.error("Failed to create schedule: %s", e, exc_info=True)
            return f"❌ Không thể tạo schedule: {e}"

        # Format xác nhận
        if schedule_type == "cron":
            hour_str = str(params.get("hour", "*"))
            minute_str = str(params.get("minute", 0)).zfill(2)
            time_desc = f"lúc {hour_str}:{minute_str}"
            if "day_of_week" in params:
                time_desc += f" ({params['day_of_week']})"
            else:
                time_desc += " hàng ngày"
        elif schedule_type == "once":
            time_desc = f"sau {delay_minutes} phút (chạy 1 lần)"
        else:
            time_desc = f"mỗi {interval_minutes} phút"

        return (
            f"✅ Đã tạo scheduled task!\n"
            f"• Job ID: `{job_id}`\n"
            f"• Task: {task[:100]}\n"
            f"• Lịch: {time_desc}\n"
            f"• Mô tả: {description or 'N/A'}"
        )

    async def _list_schedules(self, config: RunnableConfig = None) -> str:
        """Liệt kê tất cả scheduled tasks của user hiện tại."""
        scheduler = self._scheduler
        if not scheduler:
            from agent.services.core.provider import services
            from agent.services.scheduler.scheduler import SchedulerService
            scheduler = services.get(SchedulerService)
        configurable = (config or {}).get("configurable", {})

        # Lấy chat_id làm định danh chính (duy nhất cho mỗi conversation)
        # user_id từ Telegram/Discord = chat_id, nên dùng chat_id để list
        chat_id = configurable.get("chat_id")
        user_id = configurable.get("user_id", configurable.get("thread_id"))

        # Ưu tiên lọc theo chat_id, fallback về user_id
        list_key = chat_id if chat_id else user_id

        try:
            # List all jobs và filter phía app để đảm bảo hiển thị đúng
            all_jobs = await scheduler.list_all_jobs(include_inactive=False)

            # Filter: jobs mà user hiện tại có thể thấy
            # - jobs có chat_id = current chat_id (gửi tới user này)
            # - jobs có user_id = current user_id (được tạo bởi user này)
            jobs = [
                j for j in all_jobs
                if j.chat_id == list_key or j.user_id == user_id
            ]
        except Exception as e:
            return f"❌ Lỗi khi lấy danh sách schedules: {e}"

        if not jobs:
            return "📋 Không có scheduled task nào."

        lines = ["📋 **Scheduled Tasks:**\n"]
        for j in jobs:
            if j.schedule_type == "cron":
                p = j.schedule_params
                hour_str = str(p.get("hour", "*"))
                minute_str = str(p.get("minute", 0)).zfill(2)
                sched = f"{hour_str}:{minute_str}"
                if "day_of_week" in p:
                    sched += f" ({p['day_of_week']})"
                else:
                    sched += " hàng ngày"
            elif j.schedule_type == "once":
                sched = f"1 lần (delay {j.schedule_params.get('delay_minutes', '?')}p)"
            else:
                sched = f"mỗi {j.schedule_params.get('minutes', '?')} phút"

            # Hiển thị interface nào sẽ nhận kết quả
            interface_info = f"→ {j.interface_type}:{j.chat_id}" if j.chat_id else ""
            lines.append(
                f"• `{j.job_id}` — {j.description or j.task[:60]}\n"
                f"  Lịch: {sched} | {interface_info} | Tạo: {j.created_at[:16]}"
            )

        return "\n".join(lines)

    async def _cancel_schedule(
        self,
        job_id: str,
        config: RunnableConfig = None,
    ) -> str:
        """Hủy scheduled task theo job_id."""
        scheduler = self._scheduler
        if not scheduler:
            from agent.services.core.provider import services
            from agent.services.scheduler.scheduler import SchedulerService
            scheduler = services.get(SchedulerService)
        configurable = (config or {}).get("configurable", {})

        # Lấy chat_id và user_id từ config
        chat_id = configurable.get("chat_id")
        user_id = configurable.get("user_id", configurable.get("thread_id"))

        try:
            # Kiểm tra job tồn tại trước
            task = await scheduler.storage.get_task(job_id)
            if not task:
                return f"❌ Không tìm thấy task `{job_id}`."

            # Cho phép hủy nếu:
            # 1. user_id khớp với task.user_id
            # 2. chat_id khớp với task.chat_id (người nhận notification)
            if task.user_id != user_id and task.chat_id != chat_id:
                return (
                    f"❌ Bạn không có quyền hủy task `{job_id}`. "
                    f"Task này được tạo bởi user khác."
                )

            success = await scheduler.remove_job(job_id, user_id, chat_id=chat_id)
        except Exception as e:
            return f"❌ Lỗi khi hủy schedule: {e}"

        if success:
            return f"✅ Đã hủy scheduled task `{job_id}`."
        else:
            return (
                f"❌ Không tìm thấy task `{job_id}` "
                f"hoặc bạn không phải người tạo."
            )

    def get_tools(self) -> list:
        """Trả về danh sách schedule management tools."""
        return [
            StructuredTool.from_function(
                coroutine=self._create_schedule,
                name="create_schedule",
                description=(
                    "Create a scheduled task that will be executed automatically. "
                    "The AI will execute the task and send the result back to the user. "
                    "Use schedule_type='once' for one-time delayed execution "
                    "(e.g., 'in 5 minutes' → delay_minutes=5). "
                    "Use schedule_type='cron' for specific daily/weekly times "
                    "(e.g., daily at 8 AM → cron_hour=8, cron_minute=0). "
                    "Use schedule_type='interval' for recurring intervals "
                    "(e.g., every 30 minutes → interval_minutes=30). "
                    "IMPORTANT: For 'once', the first execution only happens AFTER the delay. "
                    "For 'interval', the first execution happens AFTER one interval period (not immediately). "
                    "Parse the user's natural language time description into "
                    "the appropriate schedule parameters."
                ),
                args_schema=CreateScheduleInput,
            ),
            StructuredTool.from_function(
                coroutine=self._list_schedules,
                name="list_schedules",
                description=(
                    "List all active scheduled tasks for the current user. "
                    "Shows job ID, description, schedule time, and creation date."
                ),
            ),
            StructuredTool.from_function(
                coroutine=self._cancel_schedule,
                name="cancel_schedule",
                description="Cancel/remove a scheduled task by its job ID.",
                args_schema=CancelScheduleInput,
            ),
        ]
