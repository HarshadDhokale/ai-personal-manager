from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.database import (
    add_chat_message,
    create_thread,
    delete_thread,
    get_recent_llm_history,
    get_thread,
    get_thread_messages,
    list_threads,
)
from app.models import (
    ChatMessageResponse,
    ChatRequest,
    ChatResponse,
    ThreadCreate,
    ThreadResponse,
    VoiceResponse,
)
from app.services.audio import transcribe_audio_bytes
from app.services.llm_agent import parse_and_execute_command

router = APIRouter(prefix="/api", tags=["AI Assistant"])


def _ensure_thread(thread_id: int | None) -> int:
    if thread_id is not None and get_thread(thread_id):
        return thread_id
    return create_thread()["id"]


@router.get("/threads", response_model=list[ThreadResponse])
async def get_threads_route() -> list[dict]:
    return list_threads()


@router.post("/threads", response_model=ThreadResponse)
async def create_thread_route(payload: ThreadCreate | None = None) -> dict:
    title = payload.title if payload else "New Chat"
    return create_thread(title)


@router.get("/threads/{thread_id}/messages", response_model=list[ChatMessageResponse])
async def get_thread_messages_route(thread_id: int) -> list[dict]:
    if not get_thread(thread_id):
        raise HTTPException(status_code=404, detail="Thread not found")
    return get_thread_messages(thread_id)


@router.delete("/threads/{thread_id}")
async def delete_thread_route(thread_id: int) -> dict:
    if not delete_thread(thread_id):
        raise HTTPException(status_code=404, detail="Thread not found")
    return {"deleted": True, "thread_id": thread_id}


@router.post("/chat", response_model=ChatResponse)
async def chat_command_route(payload: ChatRequest) -> ChatResponse:
    tid = _ensure_thread(payload.thread_id)
    history = get_recent_llm_history(tid, limit=12)
    result = await parse_and_execute_command(payload.text, history=history)
    add_chat_message(tid, "user", payload.text)
    add_chat_message(tid, "assistant", result.reply)
    result.thread_id = tid
    return result


@router.post("/voice", response_model=VoiceResponse)
async def voice_command_route(
    file: UploadFile = File(...),
    thread_id: int | None = Form(default=None),
) -> VoiceResponse:
    file_bytes = await file.read()
    try:
        stt = await transcribe_audio_bytes(file_bytes, file.filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    tid = _ensure_thread(thread_id)
    history = get_recent_llm_history(tid, limit=12)
    chat_result = await parse_and_execute_command(stt["transcript"], history=history)
    add_chat_message(tid, "user", stt["transcript"])
    add_chat_message(tid, "assistant", chat_result.reply)
    chat_result.thread_id = tid

    return VoiceResponse(
        transcript=stt["transcript"],
        confidence=stt["confidence"],
        chat_result=chat_result,
    )