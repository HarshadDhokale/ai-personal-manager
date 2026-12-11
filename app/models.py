import re
from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator

HHMM_PATTERN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def validate_iso_datetime(value: str) -> str:
    """Ensure string is a valid ISO-8601 timestamp."""
    try:
        datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid ISO-8601 timestamp '{value}'. Expected YYYY-MM-DDTHH:MM:SS.") from exc
    return value


def validate_alarm_trigger(value: str, recurrence: str) -> str:
    """Recurring alarms require HH:MM; one-shot alarms require full ISO-8601."""
    if recurrence in ("daily", "weekdays"):
        if not HHMM_PATTERN.match(value):
            raise ValueError(f"Recurring alarm trigger_time '{value}' must be 24-hour HH:MM (e.g., '07:30').")
        return value
    return validate_iso_datetime(value)


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------
class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=250)
    due_at: str | None = None
    priority: Literal["low", "med", "high"] = "med"

    @field_validator("title")
    @classmethod
    def strip_title(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Task title cannot be blank.")
        return cleaned

    @field_validator("due_at")
    @classmethod
    def check_due_at(cls, v: str | None) -> str | None:
        if v is not None:
            return validate_iso_datetime(v)
        return v


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=250)
    due_at: str | None = None
    priority: Literal["low", "med", "high"] | None = None
    status: Literal["pending", "done"] | None = None

    @field_validator("due_at")
    @classmethod
    def check_due_at(cls, v: str | None) -> str | None:
        if v is not None:
            return validate_iso_datetime(v)
        return v


class TaskResponse(BaseModel):
    id: int
    title: str
    due_at: str | None
    priority: str
    status: str
    created_at: str


# ---------------------------------------------------------------------------
# Alarms
# ---------------------------------------------------------------------------
class AlarmCreate(BaseModel):
    label: str = Field(default="Alarm", min_length=1, max_length=120)
    trigger_time: str
    recurrence: Literal["once", "daily", "weekdays"] = "once"

    @field_validator("label")
    @classmethod
    def strip_label(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Alarm label cannot be blank.")
        return cleaned

    def model_post_init(self, __context: Any) -> None:
        validate_alarm_trigger(self.trigger_time, self.recurrence)


class AlarmUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    trigger_time: str | None = None
    recurrence: Literal["once", "daily", "weekdays"] | None = None
    enabled: bool | None = None


class AlarmResponse(BaseModel):
    id: int
    label: str
    trigger_time: str
    recurrence: str
    enabled: int
    job_id: str | None


# ---------------------------------------------------------------------------
# Timers
# ---------------------------------------------------------------------------
class TimerCreate(BaseModel):
    label: str = Field(default="Timer", min_length=1, max_length=120)
    duration_sec: int = Field(..., gt=0, le=86400)


class TimerUpdate(BaseModel):
    state: Literal["active", "paused", "done", "cancelled"]


class TimerResponse(BaseModel):
    id: int
    label: str
    duration_sec: int
    ends_at: str
    state: str
    job_id: str | None


# ---------------------------------------------------------------------------
# Notes
# ---------------------------------------------------------------------------
class NoteCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)
    title: str | None = Field(default=None, max_length=150)
    tag: str | None = Field(default=None, max_length=50)

    @field_validator("content")
    @classmethod
    def strip_content(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Note content cannot be blank.")
        return cleaned


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=150)
    content: str | None = Field(default=None, min_length=1, max_length=2000)
    tag: str | None = Field(default=None, max_length=50)


class NoteResponse(BaseModel):
    id: int
    title: str | None
    content: str
    tag: str | None
    created_at: str
    updated_at: str | None


# ---------------------------------------------------------------------------
# Chat, Voice & WebSocket Payloads
# ---------------------------------------------------------------------------
class ChatRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    thread_id: int | None = None

    @field_validator("text")
    @classmethod
    def strip_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Command text cannot be empty.")
        return cleaned


class ChatResponse(BaseModel):
    status: Literal["ok", "clarify", "error"]
    action_executed: str | None = None
    record: dict[str, Any] | list[Any] | None = None
    reply: str
    thread_id: int | None = None

class VoiceResponse(BaseModel):
    transcript: str
    confidence: float
    chat_result: ChatResponse

class ThreadCreate(BaseModel):
    title: str = Field(default="New Chat", min_length=1, max_length=100)


class ThreadResponse(BaseModel):
    id: int
    title: str
    created_at: str
    updated_at: str


class ChatMessageResponse(BaseModel):
    id: int
    thread_id: int
    role: Literal["user", "assistant"]
    content: str
    created_at: str

class WSEventMessage(BaseModel):
    type: Literal["alarm_ring", "timer_done", "state_sync", "pong"]
    id: int | None = None
    label: str | None = None
    triggered_at: str | None = None
    data: dict[str, Any] | None = None


class ScheduleSnapshot(BaseModel):
    tasks: list[TaskResponse]
    alarms: list[AlarmResponse]
    timers: list[TimerResponse]
    server_time: str