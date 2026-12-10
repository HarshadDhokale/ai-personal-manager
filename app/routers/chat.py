from fastapi import APIRouter, File, HTTPException, UploadFile

from app.models import ChatRequest, ChatResponse, VoiceResponse
from app.services.audio import transcribe_audio_bytes
from app.services.llm_agent import parse_and_execute_command

router = APIRouter(prefix="/api", tags=["AI Assistant"])


@router.post("/chat", response_model=ChatResponse)
async def chat_command_route(payload: ChatRequest) -> ChatResponse:
    return await parse_and_execute_command(payload.text)


@router.post("/voice", response_model=VoiceResponse)
async def voice_command_route(file: UploadFile = File(...)) -> VoiceResponse:
    file_bytes = await file.read()
    try:
        stt = await transcribe_audio_bytes(file_bytes, file.filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    chat_result = await parse_and_execute_command(stt["transcript"])
    return VoiceResponse(
        transcript=stt["transcript"],
        confidence=stt["confidence"],
        chat_result=chat_result,
    )