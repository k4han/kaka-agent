"""Scheduler services - task scheduling and persistence.

This module contains scheduler-related services:
- SchedulerService: APScheduler-based task scheduling
- ScheduledTask, SchedulerStorage: Task storage abstraction
"""

__all__ = [
    "SchedulerService",
    "ScheduledTask",
    "SchedulerStorage",
    "create_scheduler_storage",
]

# Lazy imports to avoid circular dependencies
def __getattr__(name):
    if name == "SchedulerService":
        from agent.services.scheduler.scheduler import SchedulerService
        return SchedulerService
    if name == "ScheduledTask":
        from agent.services.scheduler.scheduler_storage import ScheduledTask
        return ScheduledTask
    if name == "SchedulerStorage":
        from agent.services.scheduler.scheduler_storage import SchedulerStorage
        return SchedulerStorage
    if name == "create_scheduler_storage":
        from agent.services.scheduler.scheduler_storage import create_scheduler_storage
        return create_scheduler_storage
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
