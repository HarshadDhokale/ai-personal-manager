# ChroNova — Live Session Context

**Last Updated:** 2026-12-12  
**Repository:** `ai-personal-manager` (`/home/buer/Documents/GitHub/ai-personal-manager`)  
**Stage:** Stage 1 (Working Offline Backend + Web Prototype)

---

## 1. Project Goal (Stage 1)
Build a fully functional, offline Edge-Fog AI personal assistant and scheduling desk clock backend with a live browser prototype webpage:
- **Zero cloud dependency:** Local SLM inference via **LM Studio** (`Gemma 4 E2B` at `http://localhost:1234/v1`).
- **Offline Speech-to-Text:** Local transcription via `faster-whisper`.
- **Real-Time UI Sync:** WebSocket push events (`WS /ws/clock`) for schedule updates, alarm rings, and timer completions.
- **Timezone:** `Asia/Kolkata` (IST, `+05:30`).

---

## 2. Environment & Known Quirks
- **OS / Python:** Ubuntu, Python 3.12 inside `.venv` (128 GB partition, ~75 GB free).
- **Hardware:** NVIDIA GeForce RTX 4050 Laptop GPU (6 GB VRAM / 6141 MiB), `prime-select` = `on-demand`.
- **Run Command:**
  ```bash
  source .venv/bin/activate
  uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
  ```
- **Dependency & Compatibility Fixes Applied:**
  1. Added `requests==2.32.3` (required by `faster-whisper` for initial model weight download).
  2. Upgraded to `faster-whisper==1.2.1`.
  3. **PyAV 14+ Workaround:** PyAV 14+ removed the `metadata_errors` keyword argument that `faster-whisper` still passes inside its internal `decode_audio()`.
     - *Fix:* Implemented a custom `_decode_audio_to_16k_mono()` in `app/services/audio.py` using `av.open()` and `av.AudioResampler` to decode audio directly into a 16 kHz mono `float32` NumPy array, which is passed straight to `model.transcribe()`.
     - *Supported formats:* `.wav`, `.mp3`, `.m4a`, `.ogg`, `.webm`, `.flac`.
  4. **CUDA 12 Runtime for Whisper on GPU:** Installed `nvidia-cublas-cu12` and `nvidia-cudnn-cu12` inside `.venv` to resolve `RuntimeError: Library libcublas.so.12 is not found`, and appended the `LD_LIBRARY_PATH` export to `.venv/bin/activate`.
  5. **100% Offline Lock:** Added `local_files_only=True` to `WhisperModel(...)` in `app/services/audio.py` to prevent Hugging Face update checks on startup.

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
| `app/services/audio.py` | Lazy `WhisperModel` loader (`local_files_only=True`), upload validation, custom PyAV 16 kHz mono decoder, and `asyncio.to_thread` transcription. |
| `app/routers/chat.py` | `POST /api/chat` (`{"text": "..."}`) and `POST /api/voice` (audio-to-STT-to-tool). |
| `app/main.py` | FastAPI app factory, startup DB init & scheduler hydration lifespan, CORS middleware, `/health`, and mounted `ws`, `manager`, and `chat` routers. |

---

## 4. Verified End-to-End Tests (2026-12-10)
- [x] **Database Layer:** SQLite WAL initialization, task creation, and IST timestamp persistence verified.
- [x] **Scheduler & Timers:** 5-second timer via `POST /api/timers` fired accurately via APScheduler.
- [x] **Local SLM Tool Calling (`POST /api/chat`):** Gemma 4 E2B resolved *"tomorrow at 5 PM"* to `2026-12-11T17:00:00` and saved the task to SQLite.
- [x] **Offline Voice Pipeline (`POST /api/voice`):** `faster-whisper` transcribed uploaded audio and Gemma 4 E2B created a 20-second timer end-to-end.

---

## 5. Session 2 Update (2026-12-12) — GPU Offloading, Latency Fixes & Web Prototype
- [x] **Web Prototype Live:** Browser voice-to-action loop working end-to-end at `http://localhost:8000`.
- [x] **GPU Driver Recovery:** Resolved RTX 4050 `nvidia-smi` communication failure by reinstalling kernel headers and NVIDIA driver/firmware.
- [x] **Concurrent GPU Execution:** Verified both **Gemma 4 E2B** (~60% VRAM, Flash Attention ON, 4096 context) and **`faster-whisper` (`base.en`)** running concurrently on the RTX 4050 via `nvtop`.
- [x] **Offline Safety:** Eliminated Hugging Face startup HTTP calls via `local_files_only=True` in `app/services/audio.py`.
- [x] **Verified Latency Benchmarks (AC Power, Warm Cache):**
  - **End-to-End Voice (`POST /api/voice` STT + Gemma 4 E2B + Tool Execution):** **`0.69s – 0.79s`**
  - **APScheduler Trigger Accuracy:** Exact millisecond firing verified (`19:17:12.000`).
- **Demo Guardrails (Dec 14):**
  - Do **not** run `sudo apt upgrade` or kernel updates before the demo (prevents NVIDIA DKMS mismatch).
  - Keep laptop plugged into **AC power** during the demo to avoid GPU wattage throttling.

---

## 6. Next Milestones (Session 3 Roadmap)
- [ ] **Fix Task DB Retrieval & Modification (`app/services/tools.py` & `app/services/llm_agent.py`):**
  - Add a prompt rule so clock times that have already passed today automatically schedule for tomorrow.
  - Upgrade `delete_item` to support one-step **keyword-based lookup** (`WHERE LOWER(title) LIKE ...`) so the 2B model does not need to guess SQLite row IDs.
  - Add `update_task` / `update_alarm` tools for rescheduling and editing existing items.
- [ ] **Upgrade Stage-1 Prototype Webpage (`static/index.html`):**
  - Polished, zero-CDN AMOLED interface wired to REST endpoints and `WS /ws/clock` (live clock, schedule view, push-to-talk mic, text chat, and real-time alarm/timer popups).
- [ ] **Automated Test Suite (`tests/`):** Write `pytest` tests covering CRUD, tool routing, scheduler hydration, WebSockets, and voice pipeline validation.
- [ ] **Code Walkthrough & Demo Prep (Dec 14):** Plug the verified `0.69s` offline voice latency into Stage 1 slides and review backend files for viva prep.