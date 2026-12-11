import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Generator

from app.config import get_local_now, get_settings

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    due_at      TEXT,
    priority    TEXT NOT NULL DEFAULT 'med' CHECK (priority IN ('low', 'med', 'high')),
    status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done')),
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alarms (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    label        TEXT NOT NULL,
    trigger_time TEXT NOT NULL,
    recurrence   TEXT NOT NULL DEFAULT 'once' CHECK (recurrence IN ('once', 'daily', 'weekdays')),
    enabled      INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    job_id       TEXT
);

CREATE TABLE IF NOT EXISTS timers (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    label        TEXT NOT NULL DEFAULT 'Timer',
    duration_sec INTEGER NOT NULL CHECK (duration_sec > 0),
    ends_at      TEXT NOT NULL,
    state        TEXT NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'paused', 'done', 'cancelled')),
    job_id       TEXT
);

CREATE TABLE IF NOT EXISTS notes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT,
    content     TEXT NOT NULL,
    tag         TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT
);

CREATE INDEX IF NOT EXISTS idx_tasks_status_due ON tasks(status, due_at);
CREATE INDEX IF NOT EXISTS idx_alarms_enabled   ON alarms(enabled);
CREATE INDEX IF NOT EXISTS idx_timers_state     ON timers(state, ends_at);

CREATE TABLE IF NOT EXISTS chat_threads (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL DEFAULT 'New Chat',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id   INTEGER NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content     TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_thread ON chat_messages(thread_id, id);
"""


def _now_iso() -> str:
    return get_local_now().isoformat(timespec="seconds")


@contextmanager
def get_connection(db_path: str | None = None) -> Generator[sqlite3.Connection, None, None]:
    target_path = db_path or get_settings().DB_PATH
    conn = sqlite3.connect(target_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str | None = None) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)


# ===========================================================================
# TASKS CRUD
# ===========================================================================
def create_task(
    title: str,
    due_at: str | None = None,
    priority: str = "med",
    db_path: str | None = None,
) -> dict[str, Any]:
    created_at = _now_iso()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO tasks (title, due_at, priority, status, created_at)
            VALUES (?, ?, ?, 'pending', ?)
            """,
            (title, due_at, priority, created_at),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


def get_task(task_id: int, db_path: str | None = None) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row) if row else None


def list_tasks(status: str | None = None, db_path: str | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        if status:
            rows = conn.execute(
                """
                SELECT * FROM tasks
                WHERE status = ?
                ORDER BY CASE WHEN due_at IS NULL THEN 1 ELSE 0 END, due_at ASC, id DESC
                """,
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM tasks
                ORDER BY CASE WHEN status = 'pending' THEN 0 ELSE 1 END,
                         CASE WHEN due_at IS NULL THEN 1 ELSE 0 END,
                         due_at ASC, id DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]


def update_task(
    task_id: int,
    db_path: str | None = None,
    **fields: Any,
) -> dict[str, Any] | None:
    allowed = {"title", "due_at", "priority", "status"}
    updates = {k: v for k, v in fields.items() if k in allowed and v is not None}
    if not updates:
        return get_task(task_id, db_path=db_path)

    set_clause = ", ".join(f"{col} = ?" for col in updates)
    params = [*updates.values(), task_id]
    with get_connection(db_path) as conn:
        cur = conn.execute(f"UPDATE tasks SET {set_clause} WHERE id = ?", params)
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row)


def delete_task(task_id: int, db_path: str | None = None) -> bool:
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return cur.rowcount > 0


# ===========================================================================
# ALARMS CRUD
# ===========================================================================
def create_alarm(
    label: str,
    trigger_time: str,
    recurrence: str = "once",
    job_id: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO alarms (label, trigger_time, recurrence, enabled, job_id)
            VALUES (?, ?, ?, 1, ?)
            """,
            (label, trigger_time, recurrence, job_id),
        )
        row = conn.execute("SELECT * FROM alarms WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


def get_alarm(alarm_id: int, db_path: str | None = None) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM alarms WHERE id = ?", (alarm_id,)).fetchone()
        return dict(row) if row else None


def list_alarms(enabled_only: bool = False, db_path: str | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        if enabled_only:
            rows = conn.execute(
                "SELECT * FROM alarms WHERE enabled = 1 ORDER BY trigger_time ASC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM alarms ORDER BY enabled DESC, trigger_time ASC"
            ).fetchall()
        return [dict(r) for r in rows]


def update_alarm(
    alarm_id: int,
    db_path: str | None = None,
    **fields: Any,
) -> dict[str, Any] | None:
    allowed = {"label", "trigger_time", "recurrence", "enabled", "job_id"}
    updates: dict[str, Any] = {}
    for k, v in fields.items():
        if k in allowed and v is not None:
            if k == "enabled" and isinstance(v, bool):
                updates[k] = 1 if v else 0
            else:
                updates[k] = v
    if not updates:
        return get_alarm(alarm_id, db_path=db_path)

    set_clause = ", ".join(f"{col} = ?" for col in updates)
    params = [*updates.values(), alarm_id]
    with get_connection(db_path) as conn:
        cur = conn.execute(f"UPDATE alarms SET {set_clause} WHERE id = ?", params)
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM alarms WHERE id = ?", (alarm_id,)).fetchone()
        return dict(row)


def delete_alarm(alarm_id: int, db_path: str | None = None) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM alarms WHERE id = ?", (alarm_id,)).fetchone()
        if not row:
            return None
        conn.execute("DELETE FROM alarms WHERE id = ?", (alarm_id,))
        return dict(row)


# ===========================================================================
# TIMERS CRUD
# ===========================================================================
def create_timer(
    label: str,
    duration_sec: int,
    ends_at: str,
    job_id: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO timers (label, duration_sec, ends_at, state, job_id)
            VALUES (?, ?, ?, 'active', ?)
            """,
            (label, duration_sec, ends_at, job_id),
        )
        row = conn.execute("SELECT * FROM timers WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


def get_timer(timer_id: int, db_path: str | None = None) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM timers WHERE id = ?", (timer_id,)).fetchone()
        return dict(row) if row else None


def list_timers(active_only: bool = False, db_path: str | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        if active_only:
            rows = conn.execute(
                "SELECT * FROM timers WHERE state = 'active' ORDER BY ends_at ASC"
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM timers ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def update_timer_state(
    timer_id: int,
    state: str,
    job_id: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        if job_id is not None:
            cur = conn.execute(
                "UPDATE timers SET state = ?, job_id = ? WHERE id = ?",
                (state, job_id, timer_id),
            )
        else:
            cur = conn.execute(
                "UPDATE timers SET state = ? WHERE id = ?",
                (state, timer_id),
            )
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM timers WHERE id = ?", (timer_id,)).fetchone()
        return dict(row)


def delete_timer(timer_id: int, db_path: str | None = None) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM timers WHERE id = ?", (timer_id,)).fetchone()
        if not row:
            return None
        conn.execute("DELETE FROM timers WHERE id = ?", (timer_id,))
        return dict(row)


# ===========================================================================
# NOTES CRUD
# ===========================================================================
def create_note(
    content: str,
    title: str | None = None,
    tag: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    created_at = _now_iso()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO notes (title, content, tag, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (title, content, tag, created_at, created_at),
        )
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


def get_note(note_id: int, db_path: str | None = None) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return dict(row) if row else None


def list_notes(
    tag: str | None = None,
    keyword: str | None = None,
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    query = "SELECT * FROM notes WHERE 1=1"
    params: list[Any] = []
    if tag:
        query += " AND LOWER(tag) = LOWER(?)"
        params.append(tag.strip())
    if keyword:
        query += " AND (LOWER(title) LIKE LOWER(?) OR LOWER(content) LIKE LOWER(?))"
        pattern = f"%{keyword.strip()}%"
        params.extend([pattern, pattern])
    query += " ORDER BY id DESC"

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def update_note(
    note_id: int,
    db_path: str | None = None,
    **fields: Any,
) -> dict[str, Any] | None:
    allowed = {"title", "content", "tag"}
    updates = {k: v for k, v in fields.items() if k in allowed and v is not None}
    if not updates:
        return get_note(note_id, db_path=db_path)

    updates["updated_at"] = _now_iso()
    set_clause = ", ".join(f"{col} = ?" for col in updates)
    params = [*updates.values(), note_id]
    with get_connection(db_path) as conn:
        cur = conn.execute(f"UPDATE notes SET {set_clause} WHERE id = ?", params)
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return dict(row)


def delete_note(note_id: int, db_path: str | None = None) -> bool:
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        return cur.rowcount > 0


# ===========================================================================
# SNAPSHOT & STARTUP HYDRATION QUERIES
# ===========================================================================
def get_schedule_snapshot(db_path: str | None = None) -> dict[str, Any]:
    return {
        "tasks": list_tasks(status="pending", db_path=db_path),
        "alarms": list_alarms(enabled_only=True, db_path=db_path),
        "timers": list_timers(active_only=True, db_path=db_path),
        "server_time": _now_iso(),
    }


def get_hydratable_jobs(
    now_dt: datetime | None = None,
    db_path: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Partition persisted alarms and active timers for startup recovery."""
    ref_now = now_dt or get_local_now()
    enabled_alarms = list_alarms(enabled_only=True, db_path=db_path)
    active_timers = list_timers(active_only=True, db_path=db_path)

    future_timers: list[dict[str, Any]] = []
    expired_timers: list[dict[str, Any]] = []

    for timer in active_timers:
        ends_at = datetime.fromisoformat(timer["ends_at"])
        if ends_at.tzinfo is None:
            ends_at = ends_at.replace(tzinfo=ref_now.tzinfo)
        if ends_at > ref_now:
            future_timers.append(timer)
        else:
            expired_timers.append(timer)

    return {
        "alarms": enabled_alarms,
        "active_timers": future_timers,
        "expired_timers": expired_timers,
    }
# ---------------------------------------------------------------------------
# Chat Threads & Multi-Turn Memory
# ---------------------------------------------------------------------------
def create_thread(title: str = "New Chat") -> dict[str, Any]:
    now = get_local_now().isoformat(timespec="seconds")
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO chat_threads (title, created_at, updated_at) VALUES (?, ?, ?)",
            (title.strip() or "New Chat", now, now),
        )
        row = conn.execute("SELECT * FROM chat_threads WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


def list_threads(limit: int = 30) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM chat_threads ORDER BY updated_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_thread(thread_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM chat_threads WHERE id = ?", (thread_id,)).fetchone()
        return dict(row) if row else None


def delete_thread(thread_id: int) -> bool:
    with get_connection() as conn:
        conn.execute("DELETE FROM chat_messages WHERE thread_id = ?", (thread_id,))
        cur = conn.execute("DELETE FROM chat_threads WHERE id = ?", (thread_id,))
        return cur.rowcount > 0


def add_chat_message(thread_id: int, role: str, content: str) -> dict[str, Any]:
    now = get_local_now().isoformat(timespec="seconds")
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO chat_messages (thread_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (thread_id, role, content, now),
        )
        # Auto-title thread on the first user message
        if role == "user":
            thread = conn.execute("SELECT title FROM chat_threads WHERE id = ?", (thread_id,)).fetchone()
            if thread and thread["title"] == "New Chat":
                auto_title = (content.strip()[:42] + "...") if len(content.strip()) > 42 else content.strip()
                conn.execute(
                    "UPDATE chat_threads SET title = ?, updated_at = ? WHERE id = ?",
                    (auto_title, now, thread_id),
                )
            else:
                conn.execute("UPDATE chat_threads SET updated_at = ? WHERE id = ?", (now, thread_id))
        else:
            conn.execute("UPDATE chat_threads SET updated_at = ? WHERE id = ?", (now, thread_id))

        row = conn.execute("SELECT * FROM chat_messages WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


def get_thread_messages(thread_id: int, limit: int = 50) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM chat_messages WHERE thread_id = ? ORDER BY id ASC LIMIT ?",
            (thread_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def get_recent_llm_history(thread_id: int, limit: int = 12) -> list[dict[str, str]]:
    """Return the last N messages in OpenAI chat format for sliding-window context."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT role, content FROM (
                SELECT id, role, content FROM chat_messages
                WHERE thread_id = ?
                ORDER BY id DESC LIMIT ?
            ) ORDER BY id ASC
            """,
            (thread_id, limit),
        ).fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in rows]