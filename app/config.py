import os
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    APP_NAME: str = "ChroNova: AI-Based Personal Assistance and Scheduling System"
    APP_VERSION: str = "1.0.0-stage1"

    # Local OpenAI-compatible inference server (LM Studio)
    LLM_BASE_URL: str = os.getenv("CHRONOVA_LLM_URL", "http://localhost:1234/v1")
    LLM_API_KEY: str = os.getenv("CHRONOVA_LLM_KEY", "lm-studio")
    LLM_MODEL_NAME: str = os.getenv("CHRONOVA_LLM_MODEL", "local-model")
    LLM_TEMPERATURE: float = float(os.getenv("CHRONOVA_LLM_TEMP", "0.1"))
    LLM_TIMEOUT_SEC: float = float(os.getenv("CHRONOVA_LLM_TIMEOUT", "15.0"))

    # Local Relational Database & Timezone
    DB_PATH: str = os.getenv("CHRONOVA_DB_PATH", str(BASE_DIR / "clock.db"))
    TIMEZONE: str = os.getenv("CHRONOVA_TZ", "Asia/Kolkata")

    # Offline Speech-to-Text (faster-whisper)
    STT_MODEL_SIZE: str = os.getenv("CHRONOVA_STT_MODEL", "base.en")
    STT_DEVICE: str = os.getenv("CHRONOVA_STT_DEVICE", "auto")
    STT_COMPUTE_TYPE: str = os.getenv("CHRONOVA_STT_COMPUTE", "int8")
    MAX_AUDIO_MB: int = int(os.getenv("CHRONOVA_MAX_AUDIO_MB", "10"))

    # LAN Server Binding
    HOST: str = os.getenv("CHRONOVA_HOST", "0.0.0.0")
    PORT: int = int(os.getenv("CHRONOVA_PORT", "8000"))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def get_local_now() -> datetime:
    """Return current timezone-aware local time (IST by default)."""
    tz = ZoneInfo(get_settings().TIMEZONE)
    return datetime.now(tz)