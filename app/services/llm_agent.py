import logging
from datetime import datetime
from typing import Any

from openai import APIConnectionError, APITimeoutError, AsyncOpenAI

from app.config import get_local_now, get_settings
from app.database import get_schedule_snapshot
from app.models import ChatResponse
from app.services.tools import TOOL_DEFINITIONS, execute_tool_call

logger = logging.getLogger(__name__)

MAX_CONTEXT_TASKS = 30
MAX_CONTEXT_ALARMS = 15
MAX_CONTEXT_TIMERS = 10

ACTION_CONFIRMATION_PREFIXES = (
    "Task added:",
    "Updated task #",
    "Marked task #",
    "Alarm set:",
    "Timer started:",
    "Saved note #",
    "Deleted ",
)


def get_llm_client() -> AsyncOpenAI:
    settings = get_settings()
    return AsyncOpenAI(
        base_url=settings.LLM_BASE_URL,
        api_key=settings.LLM_API_KEY,
        timeout=settings.LLM_TIMEOUT_SEC,
    )


def _sanitize_history(history: list[dict[str, str]] | None) -> list[dict[str, str]]:
    """Drop completed tool-confirmation (user, assistant) pairs from LLM history.

    Small models mimic plain-text confirmations (e.g. 'Timer started: ...')
    from prior turns instead of emitting a fresh tool_call. Active schedule
    state is already injected via the system prompt, while normal chat and
    clarification turns remain intact.
    """
    if not history:
        return []

    cleaned: list[dict[str, str]] = []
    i = 0
    while i < len(history):
        msg = history[i]
        role = msg.get("role")
        content = (msg.get("content") or "").strip()

        if (
            role == "user"
            and i + 1 < len(history)
            and history[i + 1].get("role") == "assistant"
            and (history[i + 1].get("content") or "").strip().startswith(ACTION_CONFIRMATION_PREFIXES)
        ):
            i += 2
            continue

        if role == "assistant" and content.startswith(ACTION_CONFIRMATION_PREFIXES):
            i += 1
            continue

        cleaned.append({"role": role, "content": content})
        i += 1

    # Preserve strict user -> assistant alternation required by Gemma chat templates
    while cleaned and cleaned[0]["role"] != "user":
        cleaned.pop(0)
    while cleaned and cleaned[-1]["role"] != "assistant":
        cleaned.pop()

    return cleaned


def _build_schedule_context() -> str:
    """Build a compact, token-efficient snapshot of active DB items for semantic matching."""
    snapshot = get_schedule_snapshot()
    tasks = snapshot.get("tasks", [])[:MAX_CONTEXT_TASKS]
    alarms = snapshot.get("alarms", [])[:MAX_CONTEXT_ALARMS]
    timers = snapshot.get("timers", [])[:MAX_CONTEXT_TIMERS]

    lines = ["CURRENT SCHEDULE (match by meaning and use these exact IDs to update, complete, or delete):"]

    lines.append("Tasks:")
    if tasks:
        for t in tasks:
            due = f" | due: {t['due_at']}" if t.get("due_at") else ""
            lines.append(f"- [id={t['id']}] \"{t['title']}\"{due} | priority: {t.get('priority', 'med')}")
    else:
        lines.append("- None")

    lines.append("Alarms:")
    if alarms:
        for a in alarms:
            lines.append(
                f"- [id={a['id']}] \"{a['label']}\" | time: {a['trigger_time']} | recurrence: {a.get('recurrence', 'once')}"
            )
    else:
        lines.append("- None")

    lines.append("Timers:")
    if timers:
        for tm in timers:
            lines.append(f"- [id={tm['id']}] \"{tm['label']}\" | ends: {tm.get('ends_at')}")
    else:
        lines.append("- None")

    return "\n".join(lines)


def build_system_prompt(now: datetime) -> str:
    schedule_block = _build_schedule_context()
    return (
        "You are ChroNova, an offline desk clock and personal scheduling assistant.\n"
        f"Current local date: {now.strftime('%Y-%m-%d')} ({now.strftime('%A')})\n"
        f"Current local time: {now.strftime('%H:%M:%S')} (Timezone: {now.tzname() or 'IST'})\n\n"
        f"{schedule_block}\n\n"
        "Rules:\n"
        "1. Always resolve relative times (e.g., 'in 10 minutes', 'tomorrow at 6 PM') into exact "
        "ISO-8601 timestamps (YYYY-MM-DDTHH:MM:SS) using the current date and time above.\n"
        "2. If the user specifies a clock time without a date (e.g., 'at 7 AM') and that time has "
        "already passed today, schedule it for TOMORROW.\n"
        "3. For recurring alarms ('daily' or 'weekdays'), pass trigger_time strictly as 24-hour 'HH:MM'.\n"
        "4. For timers, convert minutes/hours into whole seconds (duration_sec).\n"
        "5. When updating, completing, or deleting an item, evaluate the CURRENT SCHEDULE above by "
        "meaning/intent (even if the user phrases it differently) and pass the exact numeric ID.\n"
        "6. Call the appropriate tool immediately when the user's intent is clear.\n"
        "7. NEVER claim you started a timer, set an alarm, added/updated/deleted a task, or saved a note "
        "in plain text—you MUST invoke the corresponding tool function.\n"
        "8. If essential info (like an alarm time) is missing, ask one brief clarifying question without calling a tool.\n"
        "9. Keep direct text replies concise (1-2 sentences)."
    )


def format_tool_confirmation(action: str, record: Any) -> str:
    if action == "create_task":
        due = f" (due {record['due_at']})" if record.get("due_at") else ""
        return f"Task added: '{record['title']}'{due}."
    if action == "update_task":
        due = f" (due {record['due_at']})" if record.get("due_at") else ""
        return f"Updated task #{record['id']}: '{record['title']}'{due}."
    if action == "complete_task":
        return f"Marked task #{record['id']} ('{record['title']}') as done."
    if action == "set_alarm":
        return f"Alarm set: '{record['label']}' at {record['trigger_time']} ({record['recurrence']})."
    if action == "start_timer":
        return f"Timer started: '{record['label']}' for {record['duration_sec']} seconds."
    if action == "save_note":
        return f"Saved note #{record['id']}."
    if action == "list_schedule":
        if isinstance(record, dict):
            return (
                f"You have {len(record.get('tasks', []))} pending task(s), "
                f"{len(record.get('alarms', []))} active alarm(s), and "
                f"{len(record.get('timers', []))} running timer(s)."
            )
        return f"Found {len(record)} item(s)."
    if action == "list_notes":
        return f"Found {len(record)} note(s)."
    if action == "delete_item":
        label = f" ('{record['label']}')" if record.get("label") else ""
        return f"Deleted {record['item_type']} #{record['id']}{label}."
    return "Action completed."


async def parse_and_execute_command(
    user_text: str,
    history: list[dict[str, str]] | None = None,
) -> ChatResponse:
    settings = get_settings()
    client = get_llm_client()
    now = get_local_now()
    system_prompt = build_system_prompt(now)

    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    safe_history = _sanitize_history(history)
    if safe_history:
        messages.extend(safe_history)
    messages.append({"role": "user", "content": user_text})

    try:
        response = await client.chat.completions.create(
            model=settings.LLM_MODEL_NAME,
            temperature=settings.LLM_TEMPERATURE,
            messages=messages,
            tools=TOOL_DEFINITIONS,
            tool_choice="auto",
        )
    except (APIConnectionError, APITimeoutError) as exc:
        logger.error("LM Studio connection failed: %s", exc)
        return ChatResponse(
            status="error",
            action_executed=None,
            record=None,
            reply="Local AI server (LM Studio) is unreachable. Start the server on port 1234 and try again.",
        )
    except Exception as exc:
        logger.exception("Unexpected LLM error: %s", exc)
        return ChatResponse(
            status="error",
            action_executed=None,
            record=None,
            reply=f"AI inference failed: {exc}",
        )

    message = response.choices[0].message

    # Guard: if the model mimicked a confirmation string without actually calling a tool,
    # retry once cleanly with zero history so it emits a real tool_call.
    if not message.tool_calls and (message.content or "").strip().startswith(ACTION_CONFIRMATION_PREFIXES):
        logger.warning("Model mimicked confirmation text without a tool call; retrying cleanly.")
        try:
            retry_response = await client.chat.completions.create(
                model=settings.LLM_MODEL_NAME,
                temperature=0.0,
                messages=[
                    {
                        "role": "system",
                        "content": system_prompt
                        + "\nCRITICAL: You MUST execute this request via a tool call. Do NOT output plain-text confirmation.",
                    },
                    {"role": "user", "content": user_text},
                ],
                tools=TOOL_DEFINITIONS,
                tool_choice="auto",
            )
            message = retry_response.choices[0].message
        except Exception as exc:
            logger.exception("Retry LLM error: %s", exc)

    if message.tool_calls:
        tool_call = message.tool_calls[0]
        tool_name = tool_call.function.name
        raw_args = tool_call.function.arguments

        execution = await execute_tool_call(tool_name, raw_args)
        if not execution["ok"]:
            return ChatResponse(
                status="error",
                action_executed=tool_name,
                record=None,
                reply=f"Could not complete '{tool_name}': {execution['error']}",
            )

        return ChatResponse(
            status="ok",
            action_executed=tool_name,
            record=execution["record"],
            reply=format_tool_confirmation(tool_name, execution["record"]),
        )

    reply_text = (message.content or "Could you please clarify your request?").strip()
    if reply_text.startswith(ACTION_CONFIRMATION_PREFIXES):
        return ChatResponse(
            status="error",
            action_executed=None,
            record=None,
            reply="I didn't execute that action—please repeat the command.",
        )

    return ChatResponse(
        status="clarify" if "?" in reply_text else "ok",
        action_executed=None,
        record=None,
        reply=reply_text,
    )