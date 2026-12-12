import asyncio
import logging
import os
import tempfile
from typing import Any

import av
import numpy as np
from faster_whisper import WhisperModel

from app.config import get_settings

logger = logging.getLogger(__name__)

_stt_model: WhisperModel | None = None
ALLOWED_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac"}


def load_stt_model() -> WhisperModel:
    """Lazy-load faster-whisper once and reuse across requests."""
    global _stt_model
    if _stt_model is None:
        settings = get_settings()
        logger.info(
            "Loading faster-whisper model '%s' (device=%s, compute=%s)...",
            settings.STT_MODEL_SIZE,
            settings.STT_DEVICE,
            settings.STT_COMPUTE_TYPE,
        )
        _stt_model = WhisperModel(
            settings.STT_MODEL_SIZE,
            device=settings.STT_DEVICE,
            compute_type=settings.STT_COMPUTE_TYPE,
            local_files_only=True,
        )
    return _stt_model


def validate_audio_upload(file_bytes: bytes, filename: str | None) -> str:
    """Validate non-empty audio payload, size limit, and file extension."""
    settings = get_settings()
    if not file_bytes:
        raise ValueError("Uploaded audio file is empty.")

    max_bytes = settings.MAX_AUDIO_MB * 1024 * 1024
    if len(file_bytes) > max_bytes:
        raise ValueError(f"Audio file exceeds {settings.MAX_AUDIO_MB} MB limit.")

    ext = os.path.splitext(filename or "audio.wav")[1].lower() or ".wav"
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported audio format '{ext}'. Use WAV, MP3, OGG, M4A, or FLAC.")

    if ext == ".wav" and not file_bytes.startswith(b"RIFF"):
        raise ValueError("Invalid WAV file header (missing RIFF signature).")

    return ext


def _decode_audio_to_16k_mono(path: str) -> np.ndarray:
    """Decode any supported audio file to 16 kHz mono float32 using PyAV directly."""
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    chunks: list[np.ndarray] = []

    with av.open(path) as container:
        for frame in container.decode(audio=0):
            for resampled in resampler.resample(frame):
                chunks.append(resampled.to_ndarray().reshape(-1))

    for resampled in resampler.resample(None):
        chunks.append(resampled.to_ndarray().reshape(-1))

    if not chunks:
        return np.array([], dtype=np.float32)

    return np.concatenate(chunks).astype(np.float32) / 32768.0


def _run_whisper_sync(temp_path: str) -> dict[str, Any]:
    model = load_stt_model()
    audio_array = _decode_audio_to_16k_mono(temp_path)
    if audio_array.size == 0:
        return {"transcript": "", "confidence": 0.0, "duration_sec": 0.0}

    segments, info = model.transcribe(
        audio_array,
        language="en",
        vad_filter=True,
        beam_size=1,
    )
    segment_list = list(segments)
    transcript = " ".join(seg.text.strip() for seg in segment_list).strip()

    if segment_list:
        avg_logprob = sum(seg.avg_logprob for seg in segment_list) / len(segment_list)
        confidence = round(max(0.0, min(1.0, 1.0 + avg_logprob)), 3)
    else:
        confidence = 0.0

    return {
        "transcript": transcript,
        "confidence": confidence,
        "duration_sec": round(getattr(info, "duration", 0.0), 2),
    }


async def transcribe_audio_bytes(file_bytes: bytes, filename: str | None = "audio.wav") -> dict[str, Any]:
    """Validate and transcribe audio off the main asyncio event loop."""
    ext = validate_audio_upload(file_bytes, filename)

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
            tmp.write(file_bytes)
            tmp_path = tmp.name

        result = await asyncio.to_thread(_run_whisper_sync, tmp_path)
        if not result["transcript"]:
            raise ValueError("No speech detected in audio clip.")
        return result
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)