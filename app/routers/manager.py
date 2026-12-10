from datetime import timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.config import get_local_now
from app.database import (
    create_alarm,
    create_note,
    create_task,
    create_timer,
    delete_alarm,
    delete_note,
    delete_task,
    delete_timer,
    get_schedule_snapshot,
    list_alarms,
    list_notes,
    list_tasks,
    list_timers,
    update_alarm,
    update_note,
    update_task,
    update_timer_state,
)
from app.models import (
    AlarmCreate,
    AlarmResponse,
    AlarmUpdate,
    NoteCreate,
    NoteResponse,
    NoteUpdate,
    ScheduleSnapshot,
    TaskCreate,
    TaskResponse,
    TaskUpdate,
    TimerCreate,
    TimerResponse,
    TimerUpdate,
)
from app.routers.ws import broadcast_state_sync
from app.services.scheduler import cancel_job, schedule_alarm_job, schedule_timer_job

router = APIRouter(prefix="/api", tags=["Manager"])


# ===========================================================================
# TASKS
# ===========================================================================
@router.get("/tasks", response_model=list[TaskResponse])
async def get_tasks_route(status_filter: str | None = None) -> list[dict[str, Any]]:
    return list_tasks(status=status_filter)


@router.post("/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
async def create_task_route(payload: TaskCreate) -> dict[str, Any]:
    task = create_task(title=payload.title, due_at=payload.due_at, priority=payload.priority)
    await broadcast_state_sync()
    return task


@router.patch("/tasks/{task_id}", response_model=TaskResponse)
async def update_task_route(task_id: int, payload: TaskUpdate) -> dict[str, Any]:
    updated = update_task(task_id, **payload.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found.")
    await broadcast_state_sync()
    return updated


@router.delete("/tasks/{task_id}")
async def delete_task_route(task_id: int) -> dict[str, Any]:
    if not delete_task(task_id):
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found.")
    await broadcast_state_sync()
    return {"deleted": True, "id": task_id}


# ===========================================================================
# ALARMS
# ===========================================================================
@router.get("/alarms", response_model=list[AlarmResponse])
async def get_alarms_route(enabled_only: bool = False) -> list[dict[str, Any]]:
    return list_alarms(enabled_only=enabled_only)


@router.post("/alarms", response_model=AlarmResponse, status_code=status.HTTP_201_CREATED)
async def create_alarm_route(payload: AlarmCreate) -> dict[str, Any]:
    alarm = create_alarm(
        label=payload.label,
        trigger_time=payload.trigger_time,
        recurrence=payload.recurrence,
    )
    job_id = schedule_alarm_job(alarm)
    alarm["job_id"] = job_id
    await broadcast_state_sync()
    return alarm


@router.patch("/alarms/{alarm_id}", response_model=AlarmResponse)
async def update_alarm_route(alarm_id: int, payload: AlarmUpdate) -> dict[str, Any]:
    updated = update_alarm(alarm_id, **payload.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail=f"Alarm {alarm_id} not found.")

    if updated["enabled"] == 1:
        job_id = schedule_alarm_job(updated)
        updated["job_id"] = job_id
    else:
        cancel_job(updated.get("job_id"))

    await broadcast_state_sync()
    return updated


@router.delete("/alarms/{alarm_id}")
async def delete_alarm_route(alarm_id: int) -> dict[str, Any]:
    deleted = delete_alarm(alarm_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Alarm {alarm_id} not found.")
    cancel_job(deleted.get("job_id"))
    await broadcast_state_sync()
    return {"deleted": True, "id": alarm_id}


# ===========================================================================
# TIMERS
# ===========================================================================
@router.get("/timers", response_model=list[TimerResponse])
async def get_timers_route(active_only: bool = False) -> list[dict[str, Any]]:
    return list_timers(active_only=active_only)


@router.post("/timers", response_model=TimerResponse, status_code=status.HTTP_201_CREATED)
async def create_timer_route(payload: TimerCreate) -> dict[str, Any]:
    ends_at = (get_local_now() + timedelta(seconds=payload.duration_sec)).isoformat(timespec="seconds")
    timer = create_timer(label=payload.label, duration_sec=payload.duration_sec, ends_at=ends_at)
    job_id = schedule_timer_job(timer)
    timer["job_id"] = job_id
    await broadcast_state_sync()
    return timer


@router.patch("/timers/{timer_id}", response_model=TimerResponse)
async def update_timer_route(timer_id: int, payload: TimerUpdate) -> dict[str, Any]:
    updated = update_timer_state(timer_id, state=payload.state)
    if not updated:
        raise HTTPException(status_code=404, detail=f"Timer {timer_id} not found.")
    if payload.state in ("cancelled", "paused", "done"):
        cancel_job(updated.get("job_id"))
    await broadcast_state_sync()
    return updated


@router.delete("/timers/{timer_id}")
async def delete_timer_route(timer_id: int) -> dict[str, Any]:
    deleted = delete_timer(timer_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Timer {timer_id} not found.")
    cancel_job(deleted.get("job_id"))
    await broadcast_state_sync()
    return {"deleted": True, "id": timer_id}


# ===========================================================================
# NOTES & CONSOLIDATED SCHEDULE
# ===========================================================================
@router.get("/notes", response_model=list[NoteResponse])
async def get_notes_route(tag: str | None = None, keyword: str | None = None) -> list[dict[str, Any]]:
    return list_notes(tag=tag, keyword=keyword)


@router.post("/notes", response_model=NoteResponse, status_code=status.HTTP_201_CREATED)
async def create_note_route(payload: NoteCreate) -> dict[str, Any]:
    return create_note(content=payload.content, title=payload.title, tag=payload.tag)


@router.patch("/notes/{note_id}", response_model=NoteResponse)
async def update_note_route(note_id: int, payload: NoteUpdate) -> dict[str, Any]:
    updated = update_note(note_id, **payload.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail=f"Note {note_id} not found.")
    return updated


@router.delete("/notes/{note_id}")
async def delete_note_route(note_id: int) -> dict[str, Any]:
    if not delete_note(note_id):
        raise HTTPException(status_code=404, detail=f"Note {note_id} not found.")
    return {"deleted": True, "id": note_id}


@router.get("/schedule", response_model=ScheduleSnapshot)
async def get_schedule_route() -> dict[str, Any]:
    return get_schedule_snapshot()