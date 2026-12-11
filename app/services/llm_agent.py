import logging
from datetime import datetime
from typing import Any

from openai import APIConnectionError, APITimeoutError, AsyncOpenAI

from app.config import get_local_now, get_settings
from app.models import ChatResponse
from app.services.tools import TOOL_DEFINITIONS, execute_tool_call

logger = logging.getLogger(__name__)


def get_llm_client() -> AsyncOpenAI:
    settings = get_settings()
    return AsyncOpenAI(
        base_url=settings.LLM_BASE_URL,
        api_key=settings.LLM_API_KEY,
        timeout=settings.LLM_TIMEOUT_SEC,
    )


def build_system_prompt(now: datetime) -> str:
    return (
        "You are ChroNova, an offline desk clock and personal scheduling assistant.\n"
        f"Current local date: {now.strftime('%Y-%m-%d')} ({now.strftime('%A')})\n"
        f"Current local time: {now.strftime('%H:%M:%S')} (Timezone: {now.tzname() or 'IST'})\n\n"
        "Rules:\n"
        "1. Always resolve relative times (e.g., 'in 10 minutes', 'tomorrow at 6 PM') into exact "
        "ISO-8601 timestamps (YYYY-MM-DDTHH:MM:SS) using the current date and time above.\n"
        "2. For recurring alarms ('daily' or 'weekdays'), pass trigger_time strictly as 24-hour 'HH:MM'.\n"
        "3. For timers, convert minutes/hours into whole seconds (duration_sec).\n"
        "4. Call the appropriate tool immediately when the user's intent is clear.\n"
        "5. If essential info (like an alarm time) is missing, ask one brief clarifying question without calling a tool.\n"
        "6. Keep direct text replies concise (1-2 sentences)."
    )


def format_tool_confirmation(action: str, record: Any) -> str:
    if action == "create_task":
        due = f" (due {record['due_at']})" if record.get("due_at") else ""
        return f"Task added: '{record['title']}'{due}."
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
        return f"Deleted {record['item_type']} #{record['id']}."
    return "Action completed."


async def parse_and_execute_command(
    user_text: str,
    history: list[dict[str, str]] | None = None,
) -> ChatResponse:
    settings = get_settings()
    client = get_llm_client()
    now = get_local_now()

    messages: list[dict[str, str]] = [{"role": "system", "content": build_system_prompt(now)}]
    if history:
        messages.extend(history)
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
    return ChatResponse(
        status="clarify" if "?" in reply_text else "ok",
        action_executed=None,
        record=None,
        reply=reply_text,
    )