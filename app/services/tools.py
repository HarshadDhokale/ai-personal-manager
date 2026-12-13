import json
import logging
from datetime import timedelta
from typing import Any, Callable, Coroutine

from pydantic import ValidationError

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
    update_task,
)
from app.models import AlarmCreate, NoteCreate, TaskCreate, TimerCreate
from app.routers.ws import broadcast_state_sync
from app.services.scheduler import cancel_job, schedule_alarm_job, schedule_timer_job

logger = logging.getLogger(__name__)

# OpenAI-compatible JSON Tool Schemas passed to LM Studio
TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "create_task",
            "description": "Create a new to-do task or reminder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Short task description."},
                    "due_at": {
                        "type": "string",
                        "description": "Optional ISO-8601 due timestamp (YYYY-MM-DDTHH:MM:SS).",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["low", "med", "high"],
                        "description": "Task priority level.",
                    },
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complete_task",
            "description": "Mark an existing task as completed/done by numeric ID or keyword.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "Numeric ID of the task."},
                    "keyword": {
                        "type": "string",
                        "description": "Keyword from the task title if task_id is unknown.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_task",
            "description": "Edit or reschedule an existing task by numeric ID or keyword.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "Numeric ID of the task."},
                    "keyword": {
                        "type": "string",
                        "description": "Keyword from the current task title if task_id is unknown.",
                    },
                    "new_title": {"type": "string", "description": "Updated task title."},
                    "due_at": {
                        "type": "string",
                        "description": "Updated ISO-8601 due timestamp (YYYY-MM-DDTHH:MM:SS).",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["low", "med", "high"],
                        "description": "Updated task priority.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_alarm",
            "description": "Set a one-shot or recurring alarm.",
            "parameters": {
                "type": "object",
                "properties": {
                    "label": {"type": "string", "description": "Short label for the alarm."},
                    "trigger_time": {
                        "type": "string",
                        "description": "ISO-8601 timestamp (YYYY-MM-DDTHH:MM:SS) for 'once', or 24-hour 'HH:MM' for 'daily'/'weekdays'.",
                    },
                    "recurrence": {
                        "type": "string",
                        "enum": ["once", "daily", "weekdays"],
                        "description": "How often the alarm repeats.",
                    },
                },
                "required": ["label", "trigger_time"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_timer",
            "description": "Start a countdown timer for a given duration in seconds.",
            "parameters": {
                "type": "object",
                "properties": {
                    "label": {"type": "string", "description": "Short label for the timer."},
                    "duration_sec": {
                        "type": "integer",
                        "description": "Countdown length in whole seconds (e.g., 5 minutes = 300).",
                    },
                },
                "required": ["duration_sec"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_note",
            "description": "Save a quick personal note or idea.",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "The body of the note."},
                    "title": {"type": "string", "description": "Optional short title."},
                    "tag": {"type": "string", "description": "Optional category tag (e.g., college, project)."},
                },
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_schedule",
            "description": "List upcoming tasks, enabled alarms, and active timers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "scope": {
                        "type": "string",
                        "enum": ["all", "tasks", "alarms", "timers"],
                        "description": "Which subset of the schedule to return.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_notes",
            "description": "Search or list saved notes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tag": {"type": "string", "description": "Filter by exact tag."},
                    "keyword": {"type": "string", "description": "Search text inside title or content."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_item",
            "description": "Delete a task, alarm, timer, or note by numeric ID or keyword.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_type": {
                        "type": "string",
                        "enum": ["task", "alarm", "timer", "note"],
                    },
                    "item_id": {"type": "integer", "description": "Numeric ID of the item to delete."},
                    "keyword": {
                        "type": "string",
                        "description": "Keyword from the title, label, or content if item_id is unknown.",
                    },
                },
                "required": ["item_type"],
            },
        },
    },
]


# ===========================================================================
# KEYWORD RESOLUTION HELPER
# ===========================================================================
def _find_item_by_keyword(item_type: str, keyword: str, pending_only: bool = False) -> dict[str, Any]:
    """Case-insensitive substring lookup so the SLM never has to guess SQLite IDs."""
    needle = keyword.strip().lower()
    if not needle:
        raise ValueError("Keyword cannot be empty.")

    if item_type == "task":
        items = list_tasks(status="pending") if pending_only else list_tasks()
        matches = [i for i in items if needle in (i.get("title") or "").lower()]
    elif item_type == "alarm":
        items = list_alarms(enabled_only=False)
        matches = [i for i in items if needle in (i.get("label") or "").lower()]
    elif item_type == "timer":
        items = list_timers(active_only=True)
        matches = [i for i in items if needle in (i.get("label") or "").lower()]
    elif item_type == "note":
        items = list_notes(keyword=keyword)
        matches = items
    else:
        raise ValueError(f"Unsupported item_type '{item_type}'.")

    if not matches:
        raise ValueError(f"No {item_type} matching '{keyword}' was found.")

    # Return the most recently created match
    return max(matches, key=lambda x: x.get("id", 0))


# ===========================================================================
# DETERMINISTIC TOOL HANDLERS
# ===========================================================================
async def tool_create_task(
    title: str,
    due_at: str | None = None,
    priority: str = "med",
) -> dict[str, Any]:
    validated = TaskCreate(title=title, due_at=due_at, priority=priority)
    record = create_task(
        title=validated.title,
        due_at=validated.due_at,
        priority=validated.priority,
    )
    await broadcast_state_sync()
    return record


async def tool_complete_task(
    task_id: int | None = None,
    keyword: str | None = None,
) -> dict[str, Any]:
    if task_id is None:
        if not keyword:
            raise ValueError("Provide either task_id or keyword to complete a task.")
        match = _find_item_by_keyword("task", keyword, pending_only=True)
        task_id = match["id"]

    updated = update_task(int(task_id), status="done")
    if not updated:
        raise ValueError(f"Task {task_id} was not found.")
    await broadcast_state_sync()
    return updated


async def tool_update_task(
    task_id: int | None = None,
    keyword: str | None = None,
    new_title: str | None = None,
    due_at: str | None = None,
    priority: str | None = None,
) -> dict[str, Any]:
    if task_id is None:
        if not keyword:
            raise ValueError("Provide either task_id or keyword to update a task.")
        match = _find_item_by_keyword("task", keyword, pending_only=False)
        task_id = match["id"]

    updates: dict[str, Any] = {}
    if new_title is not None:
        updates["title"] = new_title
    if due_at is not None:
        updates["due_at"] = due_at
    if priority is not None:
        updates["priority"] = priority

    if not updates:
        raise ValueError("Provide at least one field (new_title, due_at, or priority) to update.")

    updated = update_task(int(task_id), **updates)
    if not updated:
        raise ValueError(f"Task {task_id} was not found.")
    await broadcast_state_sync()
    return updated


async def tool_set_alarm(
    label: str,
    trigger_time: str,
    recurrence: str = "once",
) -> dict[str, Any]:
    validated = AlarmCreate(label=label, trigger_time=trigger_time, recurrence=recurrence)
    alarm = create_alarm(
        label=validated.label,
        trigger_time=validated.trigger_time,
        recurrence=validated.recurrence,
    )
    job_id = schedule_alarm_job(alarm)
    alarm["job_id"] = job_id
    await broadcast_state_sync()
    return alarm


async def tool_start_timer(
    duration_sec: int,
    label: str = "Timer",
) -> dict[str, Any]:
    validated = TimerCreate(label=label, duration_sec=int(duration_sec))
    ends_at = (get_local_now() + timedelta(seconds=validated.duration_sec)).isoformat(timespec="seconds")
    timer = create_timer(
        label=validated.label,
        duration_sec=validated.duration_sec,
        ends_at=ends_at,
    )
    job_id = schedule_timer_job(timer)
    timer["job_id"] = job_id
    await broadcast_state_sync()
    return timer


async def tool_save_note(
    content: str,
    title: str | None = None,
    tag: str | None = None,
) -> dict[str, Any]:
    validated = NoteCreate(content=content, title=title, tag=tag)
    return create_note(content=validated.content, title=validated.title, tag=validated.tag)


async def tool_list_schedule(scope: str = "all") -> dict[str, Any] | list[dict[str, Any]]:
    if scope == "tasks":
        return list_tasks(status="pending")
    if scope == "alarms":
        return list_alarms(enabled_only=True)
    if scope == "timers":
        return list_timers(active_only=True)
    return get_schedule_snapshot()


async def tool_list_notes(
    tag: str | None = None,
    keyword: str | None = None,
) -> list[dict[str, Any]]:
    return list_notes(tag=tag, keyword=keyword)


async def tool_delete_item(
    item_type: str,
    item_id: int | None = None,
    keyword: str | None = None,
) -> dict[str, Any]:
    matched_label = None
    if item_id is None:
        if not keyword:
            raise ValueError("Provide either item_id or keyword to delete an item.")
        match = _find_item_by_keyword(item_type, keyword)
        item_id = match["id"]
        matched_label = match.get("title") or match.get("label") or keyword

    item_id = int(item_id)
    if item_type == "task":
        if not delete_task(item_id):
            raise ValueError(f"Task {item_id} not found.")
    elif item_type == "alarm":
        deleted = delete_alarm(item_id)
        if not deleted:
            raise ValueError(f"Alarm {item_id} not found.")
        cancel_job(deleted.get("job_id"))
    elif item_type == "timer":
        deleted = delete_timer(item_id)
        if not deleted:
            raise ValueError(f"Timer {item_id} not found.")
        cancel_job(deleted.get("job_id"))
    elif item_type == "note":
        if not delete_note(item_id):
            raise ValueError(f"Note {item_id} not found.")
    else:
        raise ValueError(f"Unsupported item_type '{item_type}'.")

    await broadcast_state_sync()
    return {
        "deleted": True,
        "item_type": item_type,
        "id": item_id,
        "label": matched_label,
    }


TOOL_REGISTRY: dict[str, Callable[..., Coroutine[Any, Any, Any]]] = {
    "create_task": tool_create_task,
    "complete_task": tool_complete_task,
    "update_task": tool_update_task,
    "set_alarm": tool_set_alarm,
    "start_timer": tool_start_timer,
    "save_note": tool_save_note,
    "list_schedule": tool_list_schedule,
    "list_notes": tool_list_notes,
    "delete_item": tool_delete_item,
}


async def execute_tool_call(tool_name: str, raw_arguments: str | dict[str, Any]) -> dict[str, Any]:
    """Validate and execute a single SLM tool call safely."""
    if tool_name not in TOOL_REGISTRY:
        return {"ok": False, "error": f"Unknown tool '{tool_name}'."}

    try:
        args = json.loads(raw_arguments) if isinstance(raw_arguments, str) else dict(raw_arguments)
    except (json.JSONDecodeError, TypeError) as exc:
        return {"ok": False, "error": f"Malformed JSON arguments: {exc}"}

    try:
        result = await TOOL_REGISTRY[tool_name](**args)
        return {"ok": True, "action": tool_name, "record": result}
    except (ValidationError, ValueError, TypeError) as exc:
        logger.warning("Tool '%s' validation error: %s", tool_name, exc)
        return {"ok": False, "error": str(exc)}