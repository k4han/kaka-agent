"""Schedule routes — CRUD for scheduled tasks."""

from fastapi import APIRouter, Depends, HTTPException

from ..dependencies import require_auth
from ..schemas import ScheduleCreateRequest

router = APIRouter(tags=["schedules"])


@router.get("")
async def list_schedules(
    user_id: str | None = None,
    include_inactive: bool = False,
    auth_data: dict = Depends(require_auth),
):
    """List scheduled tasks. Filter by user_id or list all for admin."""
    from agent.services.core.provider import services
    from agent.services.scheduler.scheduler import SchedulerService

    scheduler = services.get(SchedulerService)
    if not scheduler.is_started:
        return {"schedules": []}

    # Get current user from auth
    current_user_id = auth_data.get("sub")
    role = auth_data.get("role", "user")

    # If user_id provided, filter by that user
    # If admin (role=admin), can see all
    # Otherwise, only show current user's schedules
    if user_id and role == "admin":
        jobs = await scheduler.list_jobs(user_id)
    elif user_id:
        # Non-admin can only see their own schedules
        jobs = await scheduler.list_jobs(current_user_id)
    else:
        # No user_id: admin sees all, regular user sees only theirs
        if role == "admin":
            jobs = await scheduler.list_all_jobs(include_inactive=include_inactive)
        else:
            jobs = await scheduler.list_jobs(current_user_id)

    return {"schedules": [job.to_dict() for job in jobs]}


@router.get("/{job_id}")
async def get_schedule(job_id: str, auth_data: dict = Depends(require_auth)):
    """Get a specific scheduled task."""
    from agent.services.core.provider import services
    from agent.services.scheduler.scheduler import SchedulerService

    scheduler = services.get(SchedulerService)
    task = await scheduler.storage.get_task(job_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Schedule '{job_id}' not found")

    # Ownership check
    current_user_id = auth_data.get("sub")
    role = auth_data.get("role", "user")
    if role != "admin" and task.user_id != current_user_id:
        raise HTTPException(status_code=403, detail="Not authorized to view this schedule")

    return task.to_dict()


@router.post("")
async def create_schedule(request: ScheduleCreateRequest, auth_data: dict = Depends(require_auth)):
    """Create a new scheduled task."""
    from agent.services.core.provider import services
    from agent.services.scheduler.scheduler import SchedulerService

    scheduler = services.get(SchedulerService)
    if not scheduler.is_started:
        raise HTTPException(status_code=503, detail="Scheduler not started")

    # Get user_id from auth, not from request
    current_user_id = auth_data.get("sub")
    username = auth_data.get("username", "unknown")

    # Use authenticated user's ID, fallback to provided user_id if admin
    if request.user_id and request.user_id != "dashboard":
        # Allow admin to create for other users
        user_id = request.user_id
    else:
        # Use current user (or "dashboard" for backward compatibility)
        user_id = current_user_id if current_user_id else "dashboard"

    try:
        job_id = await scheduler.add_job(
            user_id=user_id,
            interface_type=request.interface_type,
            chat_id=request.chat_id,
            task=request.task,
            schedule_type=request.schedule_type,
            schedule_params=request.schedule_params,
            description=request.description or f"Created by {username}",
        )
        return {"status": "created", "job_id": job_id}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/{job_id}")
async def toggle_schedule(job_id: str, auth_data: dict = Depends(require_auth)):
    """Toggle a schedule's active state (pause/resume)."""
    from agent.services.core.provider import services
    from agent.services.scheduler.scheduler import SchedulerService

    # Ownership check
    scheduler = services.get(SchedulerService)
    task = await scheduler.storage.get_task(job_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Schedule '{job_id}' not found")

    current_user_id = auth_data.get("sub")
    role = auth_data.get("role", "user")
    if role != "admin" and task.user_id != current_user_id:
        raise HTTPException(status_code=403, detail="Not authorized to modify this schedule")

    task = await scheduler.toggle_job(job_id)
    return {
        "status": "toggled",
        "job_id": job_id,
        "is_active": task.is_active,
    }


@router.delete("/{job_id}")
async def delete_schedule(job_id: str, auth_data: dict = Depends(require_auth)):
    """Delete a scheduled task with ownership check."""
    from agent.services.core.provider import services
    from agent.services.scheduler.scheduler import SchedulerService

    # Ownership check
    scheduler = services.get(SchedulerService)
    task = await scheduler.storage.get_task(job_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Schedule '{job_id}' not found")

    current_user_id = auth_data.get("sub")
    role = auth_data.get("role", "user")
    if role != "admin" and task.user_id != current_user_id:
        raise HTTPException(status_code=403, detail="Not authorized to delete this schedule")

    removed = await scheduler.remove_job(job_id, current_user_id)
    if not removed:
        raise HTTPException(status_code=404, detail=f"Schedule '{job_id}' not found")
    return {"status": "deleted", "job_id": job_id}
