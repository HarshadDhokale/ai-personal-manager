# ChroNova — Live Session Context

**Last Updated:** 2026-12-10  
**Repository:** `ai-personal-manager` (`/home/buer/ai-personal-manager`)  
**Stage:** Stage 1 (Working Offline Backend Prototype)

---

## 1. Project Goal (Stage 1)
Build a fully functional, offline Edge-Fog AI personal assistant and scheduling desk clock backend with a live browser prototype webpage:
- **Zero cloud dependency:** Local SLM inference via **LM Studio** (`Gemma 4 E2B` at `http://localhost:1234/v1`).
- **Offline Speech-to-Text:** Local transcription via `faster-whisper`.
- **Real-Time UI Sync:** WebSocket push events (`WS /ws/clock`) for schedule updates, alarm rings, and timer completions.
- **Timezone:** `Asia/Kolkata` (IST, `+05:30`).

---

## 2. Environment & Known Quirks
- **OS / Python:** Ubuntu, Python 3.12 inside `.venv`.
- **Run Command:**
  ```bash
  uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
  ```
- **Dependency & Compatibility Fixes Applied:**
  1. Added `requests==2.32.3` (required by `faster-whisper` for initial model weight download).
  2. Upgraded to `faster-whisper==1.2.1`.
  3. **PyAV 14+ Workaround:** PyAV 14+ removed the `metadata_errors` keyword argument that `faster-whisper` still passes inside its internal `decode_audio()`.
     - *Fix:* Implemented a custom `_decode_audio_to_16k_mono()` in `app/services/audio.py` using `av.open()` and `av.AudioResampler` to decode audio directly into a 16 kHz mono `float32` NumPy array, which is passed straight to `model.transcribe()`.
     - *Supported formats:* `.wav`, `.mp3`, `.m4a`, `.ogg`, `.webm`, `.flac`.

---

## 3. Implemented Backend Architecture (Status: WORKING)

| File | Responsibility |
| :--- | :--- |
| `requirements.txt` | Pinned dependencies (FastAPI, Uvicorn, Pydantic, OpenAI SDK, APScheduler, `faster-whisper==1.2.1`, `requests==2.32.3`, Pytest, HTTPX). |
| `app/config.py` | Frozen `Settings` dataclass, `get_settings()`, and `get_local_now()` (IST). |
| `app/models.py` | Pydantic schemas and validators (ISO-8601 timestamps, `HH:MM` recurring alarms) for Tasks, Alarms, Timers, Notes, Chat, Voice, and WebSocket payloads. |
| `app/database.py` | SQLite in WAL mode (`clock.db`); 4 tables (`tasks`, `alarms`, `timers`, `notes`); full CRUD, `get_schedule_snapshot()`, and `get_hydratable_jobs()`. |
| `app/routers/ws.py` | `WS /ws/clock` endpoint, `ConnectionManager`, and `broadcast_state_sync()`. |
| `app/services/scheduler.py` | `AsyncIOScheduler`, `schedule_alarm_job()`, `schedule_timer_job()`, `hydrate_jobs_from_db()`, and WebSocket trigger callbacks (`alarm_ring`, `timer_done`). |
| `app/routers/manager.py` | REST CRUD endpoints (`/api/tasks`, `/api/alarms`, `/api/timers`, `/api/notes`, `/api/schedule`). |
| `app/services/tools.py` | 8 OpenAI-compatible JSON tool schemas, deterministic async handlers, and `execute_tool_call()`. |
| `app/services/llm_agent.py` | `AsyncOpenAI` client pointing to LM Studio, temporal prompt anchoring, `parse_and_execute_command()`, and deterministic confirmation replies. |
| `app/services/audio.py` | Lazy `WhisperModel` loader, upload validation, custom PyAV 16 kHz mono decoder, and `asyncio.to_thread` transcription. |
| `app/routers/chat.py` | `POST /api/chat` (text-to-tool) and `POST /api/voice` (audio-to-STT-to-tool). |
| `app/main.py` | FastAPI app factory, startup DB init & scheduler hydration lifespan, CORS middleware, `/health`, and mounted `ws`, `manager`, and `chat` routers. |

---

## 4. Verified End-to-End Tests (2026-12-10)
- [x] **Database Layer:** SQLite WAL initialization, task creation, and IST timestamp persistence verified.
- [x] **Scheduler & Timers:** 5-second timer via `POST /api/timers` fired accurately via APScheduler.
- [x] **Local SLM Tool Calling (`POST /api/chat`):** Gemma 4 E2B resolved *"tomorrow at 5 PM"* to `2026-12-11T17:00:00` and saved the task to SQLite.
- [x] **Offline Voice Pipeline (`POST /api/voice`):** `faster-whisper` transcribed uploaded audio and Gemma 4 E2B created a 20-second timer end-to-end.

---

## 5. Next Milestones
- [ ] **Stage-1 Live Prototype Webpage (`static/index.html`, mounted in `app/main.py`):**
  - Live digital clock and real-time schedule view via `WS /ws/clock`.
  - Push-to-talk browser microphone (`MediaRecorder` → `.webm` → `POST /api/voice`).
  - Text chat input (`POST /api/chat`) with live transcript and SLM reply feed.
  - Real-time alarm/timer ring popups.
- [ ] **Automated Test Suite (`tests/`):** Write `pytest` tests covering CRUD, tool routing, scheduler hydration, WebSockets, and voice pipeline validation.
- [ ] **Code Walkthrough:** Review every backend `.py` file line-by-line in dependency order (`config` → `models` → `database` → `ws`/`scheduler` → `tools`/`llm_agent` → `audio`) for complete understanding and viva prep.