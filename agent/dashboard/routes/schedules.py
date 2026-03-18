"""Schedule routes — CRUD for scheduled tasks."""

from fastapi import APIRouter, HTTPException

from ..schemas import ScheduleCreateRequest

router = APIRouter(tags=["schedules"])


@router.get("")
async def list_schedules(user_id: str | None = None, include_inactive: bool = False):
    """List scheduled tasks. Optionally filter by user_id."""
    from agent.services.core.provider import services
    from agent.services.scheduler.scheduler import SchedulerService

    scheduler = services.get(SchedulerService)
    if not scheduler.is_started:
        return {"schedules": []}

    if user_id:
        jobs = await scheduler.list_jobs(user_id)
    else:
        jobs = await scheduler.list_all_jobs(include_inactive=include_inactive)

    return {"schedules": [job.to_dict() for job in jobs]}


@router.get("/{job_id}")
async def get_schedule(job_id: str):
    """Get a specific scheduled task."""
    from agent.services.core.provider import services
    from agent.services.scheduler.scheduler import SchedulerService

    scheduler = services.get(SchedulerService)
    task = await scheduler.storage.get_task(job_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Schedule '{job_id}' not found")
    return task.to_dict()


@router.post("")
async def create_schedule(request: ScheduleCreateRequest):
    """Create a new scheduled task."""
    from agent.services.core.provider import services
    from agent.services.scheduler.scheduler import SchedulerService

    scheduler = services.get(SchedulerService)
    if not scheduler.is_started:
        raise HTTPException(status_code=503, detail="Scheduler not started")

    try:
        job_id = await scheduler.add_job(
            user_id=request.user_id,
            interface_type=request.interface_type,
            chat_id=request.chat_id,
            task=request.task,
            schedule_type=request.schedule_type,
            schedule_params=request.schedule_params,
            description=request.description,
        )
        return {"status": "created", "job_id": job_id}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/{job_id}")
async def toggle_schedule(job_id: str):
    """Toggle a schedule's active state (pause/resume)."""
    from agent.services.core.provider import services
    from agent.services.scheduler.scheduler import SchedulerService

    scheduler = services.get(SchedulerService)
    task = await scheduler.toggle_job(job_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Schedule '{job_id}' not found")
    return {
        "status": "toggled",
        "job_id": job_id,
        "is_active": task.is_active,
    }


@router.delete("/{job_id}")
async def delete_schedule(job_id: str):
    """Delete a scheduled task (admin, no ownership check)."""
    from agent.services.core.provider import services
    from agent.services.scheduler.scheduler import SchedulerService

    scheduler = services.get(SchedulerService)
    removed = await scheduler.force_remove_job(job_id)
    if not removed:
        raise HTTPException(status_code=404, detail=f"Schedule '{job_id}' not found")
    return {"status": "deleted", "job_id": job_id}
