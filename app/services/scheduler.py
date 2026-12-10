import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.jobstores.base import JobLookupError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

from app.config import get_local_now, get_settings
from app.database import (
    get_alarm,
    get_hydratable_jobs,
    get_timer,
    update_alarm,
    update_timer_state,
)
from app.routers.ws import broadcast_state_sync, ws_manager

logger = logging.getLogger(__name__)

_scheduler: AsyncIOScheduler | None = None


def get_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is None:
        tz = ZoneInfo(get_settings().TIMEZONE)
        _scheduler = AsyncIOScheduler(timezone=tz)
    return _scheduler


def start_scheduler() -> None:
    sched = get_scheduler()
    if not sched.running:
        sched.start()
        logger.info("APScheduler started (timezone=%s).", get_settings().TIMEZONE)


def shutdown_scheduler() -> None:
    sched = get_scheduler()
    if sched.running:
        sched.shutdown(wait=False)
        logger.info("APScheduler shut down.")


async def on_alarm_triggered(alarm_id: int) -> None:
    alarm = get_alarm(alarm_id)
    if not alarm or alarm["enabled"] != 1:
        return

    now_iso = get_local_now().isoformat(timespec="seconds")
    if alarm["recurrence"] == "once":
        update_alarm(alarm_id, enabled=False)

    await ws_manager.broadcast_json(
        {
            "type": "alarm_ring",
            "id": alarm["id"],
            "label": alarm["label"],
            "triggered_at": now_iso,
        }
    )
    await broadcast_state_sync()
    logger.info("Alarm triggered: id=%s label='%s'", alarm["id"], alarm["label"])


async def on_timer_triggered(timer_id: int) -> None:
    timer = get_timer(timer_id)
    if not timer or timer["state"] != "active":
        return

    now_iso = get_local_now().isoformat(timespec="seconds")
    update_timer_state(timer_id, state="done")

    await ws_manager.broadcast_json(
        {
            "type": "timer_done",
            "id": timer["id"],
            "label": timer["label"],
            "triggered_at": now_iso,
        }
    )
    await broadcast_state_sync()
    logger.info("Timer completed: id=%s label='%s'", timer["id"], timer["label"])


def schedule_alarm_job(alarm: dict[str, Any]) -> str:
    sched = get_scheduler()
    tz = ZoneInfo(get_settings().TIMEZONE)
    job_id = f"alarm_{alarm['id']}"
    recurrence = alarm["recurrence"]
    trigger_time = alarm["trigger_time"]

    if recurrence == "once":
        run_dt = datetime.fromisoformat(trigger_time)
        if run_dt.tzinfo is None:
            run_dt = run_dt.replace(tzinfo=tz)
        trigger = DateTrigger(run_date=run_dt, timezone=tz)
    elif recurrence == "daily":
        hour, minute = map(int, trigger_time.split(":"))
        trigger = CronTrigger(hour=hour, minute=minute, timezone=tz)
    elif recurrence == "weekdays":
        hour, minute = map(int, trigger_time.split(":"))
        trigger = CronTrigger(day_of_week="mon-fri", hour=hour, minute=minute, timezone=tz)
    else:
        raise ValueError(f"Unsupported recurrence: {recurrence}")

    sched.add_job(
        on_alarm_triggered,
        trigger=trigger,
        args=[alarm["id"]],
        id=job_id,
        replace_existing=True,
        misfire_grace_time=30,
    )
    update_alarm(alarm["id"], job_id=job_id)
    return job_id


def schedule_timer_job(timer: dict[str, Any]) -> str:
    sched = get_scheduler()
    tz = ZoneInfo(get_settings().TIMEZONE)
    job_id = f"timer_{timer['id']}"

    run_dt = datetime.fromisoformat(timer["ends_at"])
    if run_dt.tzinfo is None:
        run_dt = run_dt.replace(tzinfo=tz)

    sched.add_job(
        on_timer_triggered,
        trigger=DateTrigger(run_date=run_dt, timezone=tz),
        args=[timer["id"]],
        id=job_id,
        replace_existing=True,
        misfire_grace_time=15,
    )
    update_timer_state(timer["id"], state="active", job_id=job_id)
    return job_id


def cancel_job(job_id: str | None) -> bool:
    if not job_id:
        return False
    sched = get_scheduler()
    try:
        sched.remove_job(job_id)
        return True
    except JobLookupError:
        return False


def hydrate_jobs_from_db() -> dict[str, int]:
    """Re-arm persisted enabled alarms and active timers on server startup."""
    now = get_local_now()
    tz = ZoneInfo(get_settings().TIMEZONE)
    data = get_hydratable_jobs(now_dt=now)

    armed_alarms = 0
    for alarm in data["alarms"]:
        if alarm["recurrence"] == "once":
            run_dt = datetime.fromisoformat(alarm["trigger_time"])
            if run_dt.tzinfo is None:
                run_dt = run_dt.replace(tzinfo=tz)
            if run_dt <= now:
                update_alarm(alarm["id"], enabled=False)
                continue
        schedule_alarm_job(alarm)
        armed_alarms += 1

    armed_timers = 0
    for timer in data["active_timers"]:
        schedule_timer_job(timer)
        armed_timers += 1

    expired_timers = 0
    for timer in data["expired_timers"]:
        update_timer_state(timer["id"], state="done")
        expired_timers += 1

    summary = {
        "armed_alarms": armed_alarms,
        "armed_timers": armed_timers,
        "expired_timers": expired_timers,
    }
    logger.info("Startup hydration complete: %s", summary)
    return summary


def list_armed_jobs() -> list[dict[str, Any]]:
    sched = get_scheduler()
    return [
        {
            "id": job.id,
            "next_run_time": job.next_run_time.isoformat() if job.next_run_time else None,
        }
        for job in sched.get_jobs()
    ]