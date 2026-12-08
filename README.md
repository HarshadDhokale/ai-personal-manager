# ChroNova: AI-Based Personal Assistance and Scheduling System

> **A dedicated, 100% offline-first smart desk assistant built on a distributed Edge–Fog architecture—combining the distraction-free calm of a physical table clock with local Small Language Model (SLM) tool calling, offline Speech-to-Text (STT), ACID SQLite persistence, and real-time WebSocket alerts.**

![Python](https://img.shields.io/badge/Python-3.11%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-ASGI-009688)
![SQLite](https://img.shields.io/badge/SQLite-WAL%20%7C%20ACID-003B57)
![Local AI](https://img.shields.io/badge/Local%20SLM-Gemma%204%20E2B-orange)
![Privacy](https://img.shields.io/badge/Privacy-100%25%20Offline%20LAN-success)

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [System Architecture (Edge–Fog)](#2-system-architecture-edgefog)
3. [Technology Stack](#3-technology-stack)
4. [Repository Structure](#4-repository-structure)
5. [Deep-Dive: Individual Python Scripts](#5-deep-dive-individual-python-scripts)
   - [5.1 Core Foundation Scripts (`app/`)](#51-core-foundation-scripts-app)
   - [5.2 Service Layer Scripts (`app/services/`)](#52-service-layer-scripts-appservices)
   - [5.3 Router Layer Scripts (`app/routers/`)](#53-router-layer-scripts-approuters)
   - [5.4 Automated Test Scripts (`tests/`)](#54-automated-test-scripts-tests)
6. [Module Dependency Hierarchy](#6-module-dependency-hierarchy)
7. [Database Schema & Startup Hydration (`clock.db`)](#7-database-schema--startup-hydration-clockdb)
8. [API Endpoints & JSON Contracts](#8-api-endpoints--json-contracts)
9. [Local Setup & Installation Guide](#9-local-setup--installation-guide)
10. [Verification & Testing Strategy](#10-verification--testing-strategy)
11. [Stage-2 Hardware Roadmap](#11-stage-2-hardware-roadmap)

---

## 1. Project Overview

Modern personal timekeeping forces an unnecessary trade-off:
- **Smartphones** offer flexible reminders and timers, but unlocking a phone for a two-second check routinely pulls users into unrelated notifications and cognitive context switching.
- **Commercial Smart Displays** (Alexa, Google Nest) support hands-free voice control, but require continuous internet access and stream private room audio and daily schedules to remote cloud servers.
- **Conventional Digital Clocks** stay offline and distraction-free, but rely on rigid physical buttons with no conversational understanding or schedule persistence.

**ChroNova** resolves this trade-off by running all intelligence strictly inside the user's **private Wi-Fi Local Area Network (LAN)**. By separating probabilistic natural language parsing (Local SLM) from deterministic execution (Pydantic validation, SQLite ACID storage, and APScheduler triggers), ChroNova translates natural English voice and text commands (e.g., *"Remind me to submit lab notes tomorrow at 6 PM"* or *"Start a 25-minute study timer"*) into reliable, restart-resilient schedules with zero cloud dependency.

---

## 2. System Architecture (Edge–Fog)

ChroNova uses a two-tier **Edge–Fog** topology over a private Wi-Fi LAN:

```text
+----------------------------------+          Private Wi-Fi LAN          +-------------------------------------------+
|      EDGE LAYER (Desk Unit)      |                                     |       FOG LAYER (Local Host Server)       |
|         [Stage-2 Focus]          |       HTTP REST (Voice / Text)      |             [Stage-1 Focus]             |
|                                  | ----------------------------------> |                                           |
|  - Glanceable Clock Display      |                                     |  - FastAPI REST & WebSocket Gateway       |
|  - Audio I/O (Mic & Speaker)     |       WebSocket Push (/ws/clock)    |  - Local STT Engine (faster-whisper)      |
|  - ESP32 Ambient Sensor Node     | <---------------------------------- |  - Local SLM Inference (LM Studio /v1)    |
|    (Light & Proximity)           |      (alarm_ring / timer_done)      |  - SQLite (clock.db) & APScheduler        |
+----------------------------------+                                     +-------------------------------------------+
```

### Core Architectural Principles
1. **Zero Cloud Dependency:** All voice transcription, language inference, and database storage stay on-premise.
2. **Temporal Prompt Grounding:** Live local date, 24-hour time, and weekday (`Asia/Kolkata`) are injected into every SLM prompt so relative time phrases resolve to exact ISO-8601 timestamps.
3. **Deterministic Execution:** The Local SLM never touches the database directly. Every tool call is validated through Pydantic schemas and SQLite `CHECK` constraints before committing.
4. **Push-Based Real-Time Alerts:** Persistent RFC 6455 WebSockets (`/ws/clock`) push `alarm_ring`, `timer_done`, and `state_sync` frames within milliseconds—eliminating wasteful client polling.

---

## 3. Technology Stack

| Layer | Technology | Role |
| :--- | :--- | :--- |
| **Web Framework** | Python 3.11+, FastAPI, Uvicorn (ASGI) | Async REST CRUD routes, WebSocket hub, built-in Swagger `/docs` |
| **Schema Validation** | Pydantic v2 | Strict request/response and SLM tool-argument validation |
| **Local SLM Runtime** | LM Studio (`http://localhost:1234/v1`) | Model-agnostic OpenAI-compatible local inference (Gemma 4 E2B, 4-bit) |
| **Offline STT Engine** | `faster-whisper` (int8 quantized) | Noise-tolerant local WAV-to-text transcription with VAD filtering |
| **Relational Database** | SQLite 3 (WAL Mode) | Zero-config ACID persistence in a single portable `clock.db` file |
| **Job Scheduler** | APScheduler (`AsyncIOScheduler`) | Event-loop date/cron alarm and countdown timer triggers |
| **Testing** | `pytest`, `httpx` (`TestClient`) | Automated CRUD, tool-calling, latency, drift, and restart recovery tests |

---

## 4. Repository Structure

```text
Ai-Personal-Manager/
├── app/
│   ├── __init__.py
│   ├── config.py                # Global settings, paths, timezone & LM Studio config
│   ├── models.py                # Pydantic schemas, validators & WebSocket payloads
│   ├── database.py              # SQLite WAL connection, schema DDL & ACID CRUD helpers
│   ├── main.py                  # FastAPI factory, startup hydration lifespan & /health
│   ├── services/
│   │   ├── __init__.py
│   │   ├── scheduler.py         # APScheduler job registration, triggers & boot hydration
│   │   ├── tools.py             # SLM JSON tool schemas & deterministic execution layer
│   │   ├── llm_agent.py         # Local /v1 OpenAI client, time anchoring & routing loop
│   │   └── audio.py             # Offline faster-whisper STT engine & WAV validation
│   └── routers/
│       ├── __init__.py
│       ├── ws.py                # WS /ws/clock ConnectionManager & live alert push hub
│       ├── manager.py           # REST CRUD routes for tasks, alarms, timers & notes
│       └── chat.py              # POST /api/chat and POST /api/voice endpoints
├── tests/
│   ├── conftest.py              # Isolated temp-DB fixtures & FastAPI TestClient
│   ├── test_crud.py             # TC-01: REST CRUD & HTTP 422 validation tests
│   ├── test_tools_and_agent.py  # TC-02 & TC-03: SLM tool accuracy & latency benchmarks
│   ├── test_scheduler_and_ws.py # TC-05 & TC-06: Alert drift & restart hydration tests
│   └── test_voice_pipeline.py   # TC-04: Offline WAV-to-action integration tests
├── .env.example                 # Sample environment configuration
├── .gitignore                   # Ignores venv, __pycache__, *.db, temp audio
├── requirements.txt             # Pinned Python runtime dependencies
└── README.md                    # Project documentation
```

---

## 5. Deep-Dive: Individual Python Scripts

The backend is structured into **11 core application scripts** and **5 test scripts** following a strict **three-layer modular pattern** (`Routers -> Services -> Database`). Every script has a single, well-defined responsibility so modules can be developed, debugged, and unit-tested independently.

---

### 5.1 Core Foundation Scripts (`app/`)

#### 1. `app/config.py` — Configuration & Timezone Authority
**Role:** Single source of truth for all runtime parameters, file paths, local AI endpoints, and timezone-aware timestamps. Prevents hardcoded URLs, ports, or naive `datetime.now()` bugs across the codebase.

| Symbol | Type | Detailed Responsibility |
| :--- | :--- | :--- |
| `Settings` | Class / Dataclass | Loads and stores typed settings from environment variables (`.env`) with safe local defaults: `LLM_BASE_URL` (`http://localhost:1234/v1`), `LLM_API_KEY` (`lm-studio`), `LLM_MODEL_NAME`, `LLM_TEMPERATURE` (`0.1`), `LLM_TIMEOUT_SEC` (`15.0`), `DB_PATH` (`clock.db`), `TIMEZONE` (`Asia/Kolkata`), `STT_MODEL_SIZE` (`base.en`), `STT_DEVICE` (`auto`), `STT_COMPUTE_TYPE` (`int8`), `MAX_AUDIO_MB` (`10`), `HOST` (`0.0.0.0`), and `PORT` (`8000`). |
| `get_settings()` | Function (`@lru_cache`) | Returns a cached singleton `Settings` object so `.env` is parsed once per process. |
| `get_local_now()` | Function | Returns a timezone-aware `datetime` object locked to `ZoneInfo(settings.TIMEZONE)`. Every module calls this instead of naive `datetime.now()` to guarantee zero timezone drift between prompt anchoring, timer math, and APScheduler triggers. |

---

#### 2. `app/models.py` — Pydantic Data Contracts & Validators
**Role:** Enforces strict input/output schemas at both the HTTP boundary (FastAPI) and the AI boundary (Local SLM tool calls). Any malformed request or hallucinated SLM argument is rejected immediately with `HTTP 422` or a clean validation error before touching SQLite.

| Schema Group | Models Defined | Validation Rules & Purpose |
| :--- | :--- | :--- |
| **Tasks** | `TaskCreate`, `TaskUpdate`, `TaskResponse` | Enforces non-empty `title`, optional ISO-8601 `due_at`, `priority` in `{"low", "med", "high"}`, and `status` in `{"pending", "done"}`. |
| **Alarms** | `AlarmCreate`, `AlarmUpdate`, `AlarmResponse` | Enforces non-empty `label`, `recurrence` in `{"once", "daily", "weekdays"}`, and validates `trigger_time` format against recurrence. |
| **Timers** | `TimerCreate`, `TimerUpdate`, `TimerResponse` | Enforces `duration_sec > 0` (`Field(gt=0)`) and `state` in `{"active", "paused", "done", "cancelled"}`. |
| **Notes** | `NoteCreate`, `NoteUpdate`, `NoteResponse` | Enforces non-empty `content` with optional `title` and `tag`. |
| **AI & Voice** | `ChatRequest`, `ChatResponse`, `VoiceResponse` | Strips whitespace on `ChatRequest.text`; structures `ChatResponse` (`status`, `action_executed`, `record`, `reply`) and `VoiceResponse` (`transcript`, `confidence`, `chat_result`). |
| **WebSocket & Sync** | `WSEventMessage`, `ScheduleSnapshot` | Standardizes `alarm_ring`, `timer_done`, `state_sync`, and `pong` JSON frames for Edge clients. |
| **Custom Validator** | `validate_iso_or_hhmm(value, recurrence)` | Verifies `YYYY-MM-DDTHH:MM:SS` for one-shot alarms/tasks and `HH:MM` (24-hour) for recurring `daily`/`weekdays` alarms. |

---

#### 3. `app/database.py` — SQLite WAL Persistence & ACID CRUD Layer
**Role:** Exclusive owner of `clock.db`. No other script in the project writes raw SQL. Handles concurrent access safely via Write-Ahead Logging (WAL), enforces parameterized queries (`?` placeholders) to prevent SQL injection and quote-escaping bugs, and provides startup recovery queries.

| Function Group | Functions | Detailed Task & Edge-Case Handling |
| :--- | :--- | :--- |
| **Engine & DDL** | `get_connection(db_path=None)` | `@contextmanager` that opens SQLite, applies `PRAGMA journal_mode=WAL;`, `PRAGMA busy_timeout=5000;`, and `row_factory = sqlite3.Row`. Commits on clean exit; rolls back automatically on any exception. |
| **Schema Init** | `init_db(db_path=None)` | Idempotently executes `CREATE TABLE IF NOT EXISTS` with SQL-level `CHECK` constraints for `tasks`, `alarms`, `timers`, and `notes`, plus lookup indexes (`idx_tasks_status_due`, `idx_alarms_enabled`, `idx_timers_state`). |
| **Tasks CRUD** | `create_task()`, `get_task()`, `list_tasks(status=None)`, `update_task()`, `delete_task()` | Inserts pending tasks with auto-stamped `created_at`, sorts by `due_at ASC NULLS LAST`, supports partial updates, and returns `dict` / `list[dict]` / `bool`. |
| **Alarms CRUD** | `create_alarm()`, `get_alarm()`, `list_alarms(enabled_only=False)`, `update_alarm()`, `delete_alarm()` | Tracks `job_id` linking each row to APScheduler. `delete_alarm()` reads the row before deleting so the caller receives the old `job_id` to cancel the live trigger. |
| **Timers CRUD** | `create_timer()`, `get_timer()`, `list_timers(active_only=False)`, `update_timer_state()`, `delete_timer()` | Stores absolute `ends_at` timestamps instead of ticking counters. `delete_timer()` returns the removed row (with `job_id`) for scheduler cleanup. |
| **Notes CRUD** | `create_note()`, `get_note()`, `list_notes(tag=None, keyword=None)`, `update_note()`, `delete_note()` | Supports exact tag filtering and case-insensitive `LIKE` search across `title` and `content`, refreshing `updated_at` on edits. |
| **Sync & Boot** | `get_schedule_snapshot()`, `get_hydratable_jobs(now_iso)` | `get_schedule_snapshot()` fetches pending tasks, enabled alarms, and active timers in one read. `get_hydratable_jobs()` separates future active timers from downtime-expired timers for clean boot recovery. |

---

#### 4. `app/main.py` — Application Factory & Startup Lifespan
**Role:** Entry point executed by Uvicorn (`uvicorn app.main:app --host 0.0.0.0 --port 8000`). Coordinates startup initialization, router registration, CORS for LAN clients, and clean shutdown.

| Symbol | Type | Detailed Responsibility |
| :--- | :--- | :--- |
| `lifespan(app)` | Async Context Manager | **Startup:** Calls `database.init_db()`, starts APScheduler via `scheduler.start_scheduler()`, and invokes `scheduler.hydrate_jobs_from_db()` to restore all pending alarms and timers from disk. **Shutdown:** Gracefully stops APScheduler via `scheduler.shutdown_scheduler()`. |
| `create_app()` | Factory Function | Instantiates `FastAPI(title="ChroNova API", lifespan=lifespan)`, attaches `CORSMiddleware` for private LAN web/display clients, and mounts `manager.router`, `chat.router`, and `ws.router`. |
| `health_check_route()` | `GET /health` | Returns live diagnostics: server status, current IST time, SQLite connectivity, count of armed APScheduler jobs, connected `/ws/clock` clients, and a quick reachability check against LM Studio (`localhost:1234/v1`). |

---

### 5.2 Service Layer Scripts (`app/services/`)

#### 5. `app/services/scheduler.py` — Asynchronous Job Scheduler & Boot Hydration
**Role:** Runs APScheduler's `AsyncIOScheduler` inside FastAPI's event loop to fire alarms and countdown timers with `< 1.0 s` drift, ensuring in-memory jobs stay strictly synchronized with `clock.db`.

| Function | Detailed Responsibility & Edge Cases |
| :--- | :--- |
| `start_scheduler()` / `shutdown_scheduler()` | Starts/stops the global `AsyncIOScheduler(timezone=settings.TIMEZONE)` safely without double-starting during tests. |
| `schedule_alarm_job(alarm: dict) -> str` | Selects `DateTrigger` for `once`, `CronTrigger(hour, minute)` for `daily`, or `CronTrigger(day_of_week="mon-fri", hour, minute)` for `weekdays`. Registers deterministic job ID `f"alarm_{alarm['id']}"` (`replace_existing=True`), persists `job_id` to SQLite, and returns it. |
| `schedule_timer_job(timer: dict) -> str` | Parses `timer["ends_at"]`, registers `DateTrigger` with job ID `f"timer_{timer['id']}"`, writes `job_id` back to SQLite, and returns it. |
| `cancel_job(job_id: str \| None) -> bool` | Removes a scheduled job from APScheduler; catches `JobLookupError` cleanly if the job already fired or was removed. |
| `hydrate_jobs_from_db() -> dict` | Runs once on server boot. Queries `database.get_hydratable_jobs()`, re-arms all enabled alarms and future active timers, and marks any timers that expired while the server was offline as `state="done"` so stale alerts never fire late. |
| `async on_alarm_triggered(alarm_id: int)` | Pre-fire DB check confirming `enabled == 1`; disables `once` alarms in SQLite to prevent double-firing; pushes `{"type": "alarm_ring", ...}` over `ws_manager.broadcast_json()`. |
| `async on_timer_triggered(timer_id: int)` | Pre-fire DB check confirming `state == "active"`; marks `state = "done"` in SQLite; pushes `{"type": "timer_done", ...}` over `ws_manager.broadcast_json()`. |
| `list_armed_jobs() -> list[dict]` | Returns active APScheduler job IDs and next run timestamps for `/health` and automated tests. |

---

#### 6. `app/services/tools.py` — SLM Tool Schemas & Deterministic Execution Layer
**Role:** Acts as the firewall between the probabilistic Local SLM and the deterministic backend. Defines the exact JSON schemas the SLM is allowed to call and executes validated Python functions that mutate `clock.db`, arm jobs, and sync connected UIs.

| Symbol | Detailed Responsibility |
| :--- | :--- |
| `TOOL_DEFINITIONS` | OpenAI-compatible JSON schema list passed to LM Studio's `tools` parameter, defining tool names, required fields, enums, and ISO-8601 examples. |
| `tool_create_task()` / `tool_complete_task()` | Validates via `TaskCreate`, writes/updates `tasks` in `clock.db`, and calls `broadcast_state_sync()`. |
| `tool_set_alarm()` | Validates via `AlarmCreate`, inserts into `alarms`, arms trigger via `scheduler.schedule_alarm_job()`, and broadcasts sync. |
| `tool_start_timer()` | Validates via `TimerCreate`, computes `ends_at = get_local_now() + timedelta(seconds=duration_sec)`, inserts into `timers`, arms `scheduler.schedule_timer_job()`, and broadcasts sync. |
| `tool_save_note()` / `tool_list_notes()` | Persists or searches notes in `clock.db` by optional `tag` or `keyword`. |
| `tool_list_schedule(scope="all")` | Reads `database.get_schedule_snapshot()` (or filtered subset) to answer conversational queries like *"What alarms do I have?"*. |
| `tool_delete_item(item_type, item_id)` | Deletes the target row from `clock.db`, cancels its APScheduler job if it is an alarm or timer, and broadcasts sync. |
| `TOOL_REGISTRY` | Dictionary mapping string tool names (`"set_alarm"`, `"start_timer"`, etc.) to their async Python callables. |
| `async execute_tool_call(tool_name, raw_arguments)` | Central dispatcher: parses JSON arguments safely, verifies `tool_name` is in `TOOL_REGISTRY`, catches `json.JSONDecodeError` and Pydantic `ValidationError` cleanly without crashing, executes the tool, and returns a structured result dict. |

---

#### 7. `app/services/llm_agent.py` — Local SLM Orchestrator & Temporal Grounding
**Role:** Communicates with LM Studio (`http://localhost:1234/v1`), injects live time context into every request, dispatches tool calls, and returns crisp confirmations within the `< 3.0 s` latency target.

| Function | Detailed Responsibility & Latency Optimization |
| :--- | :--- |
| `get_llm_client() -> AsyncOpenAI` | Returns an `AsyncOpenAI` client configured with `base_url=settings.LLM_BASE_URL`, `api_key=settings.LLM_API_KEY`, and `timeout=settings.LLM_TIMEOUT_SEC`. |
| `build_system_prompt(now: datetime) -> str` | Dynamically injects the exact current date (`YYYY-MM-DD`), 24-hour time (`HH:MM:SS`), weekday, and `Asia/Kolkata` timezone into the system prompt, instructing the SLM to resolve relative phrases (*"in 15 minutes"*, *"tomorrow at 7 AM"*) into strict ISO-8601 strings and ask for clarification if a command is ambiguous. |
| `format_tool_confirmation(action_name, result) -> str` | Deterministically generates a clean one-sentence confirmation (e.g., *"Alarm set for 6:00 PM labeled Lab notes submission."*) in Python immediately after tool execution. **Eliminates a second LLM round-trip**, cutting total response latency roughly in half. |
| `async parse_and_execute_command(user_text: str) -> ChatResponse` | Full pipeline: builds grounded prompt -> sends `[system, user]` + `TOOL_DEFINITIONS` at `temperature=0.1` -> dispatches tool call via `tools.execute_tool_call()` if present, or returns conversational/clarification reply -> catches `APIConnectionError` / `APITimeoutError` if LM Studio is offline and returns `ChatResponse(status="error", ...)`. |

---

#### 8. `app/services/audio.py` — Offline Speech-to-Text (`faster-whisper`)
**Role:** Transcribes uploaded English WAV voice clips completely offline while keeping FastAPI's async event loop non-blocking so live timers and WebSockets never stutter during transcription.

| Function | Detailed Responsibility |
| :--- | :--- |
| `load_stt_model() -> WhisperModel` | Lazy singleton loader initializing `WhisperModel(model_size, device=..., compute_type="int8")` once on first audio request to avoid repeated RAM/VRAM allocation. |
| `validate_audio_upload(file_bytes, filename)` | Rejects empty payloads, enforces `MAX_AUDIO_MB` limit, and checks RIFF/WAV header magic bytes, raising `ValueError` on corrupted or unsupported files. |
| `_run_whisper_sync(temp_wav_path) -> dict` | Synchronous worker executing `model.transcribe(temp_wav_path, language="en", vad_filter=True, beam_size=1)`. Joins segments, computes average confidence score, and strips silence via built-in VAD. |
| `async transcribe_audio_bytes(file_bytes, filename) -> dict` | Validates bytes, writes to a temporary file, runs `_run_whisper_sync()` inside `await asyncio.to_thread(...)`, guarantees temp file deletion in a `finally:` block, and rejects empty/inaudible transcripts cleanly. |

---

### 5.3 Router Layer Scripts (`app/routers/`)

#### 9. `app/routers/ws.py` — WebSocket Push Hub (`/ws/clock`)
**Role:** Maintains persistent RFC 6455 WebSocket connections to the Edge Desk Unit and browser test clients for instant alert delivery and live schedule synchronization.

| Symbol | Detailed Responsibility |
| :--- | :--- |
| `ConnectionManager` | Holds `active_connections: set[WebSocket]`. Implements `connect()`, `disconnect()`, `send_personal_json()`, and `broadcast_json()` (which iterates over active sockets and automatically prunes disconnected/broken clients). |
| `ws_manager` | Module-level singleton instance of `ConnectionManager` shared with `scheduler.py`, `tools.py`, and `manager.py`. |
| `async broadcast_state_sync()` | Queries `database.get_schedule_snapshot()` and broadcasts `{"type": "state_sync", "data": snapshot}` after any schedule mutation. |
| `websocket_clock_endpoint()` (`WS /ws/clock`) | Accepts client connection, immediately pushes an initial `state_sync` snapshot, listens for client frames (`ping` -> `pong`, `dismiss_alert`), and cleans up on `WebSocketDisconnect`. |

---

#### 10. `app/routers/manager.py` — Direct REST CRUD Endpoints
**Role:** Provides stateless HTTP REST routes for manual UI controls, Swagger `/docs` testing, and Stage-2 display actions. Every mutating route keeps SQLite, APScheduler, and `/ws/clock` clients in sync.

| Domain | Endpoints | Side Effects Handled |
| :--- | :--- | :--- |
| **Tasks** | `GET /api/tasks`, `POST /api/tasks`, `PATCH /api/tasks/{id}`, `DELETE /api/tasks/{id}` | Validates via Pydantic, mutates `clock.db`, broadcasts `state_sync`. |
| **Alarms** | `GET /api/alarms`, `POST /api/alarms`, `PATCH /api/alarms/{id}`, `DELETE /api/alarms/{id}` | Arms/re-arms/cancels APScheduler jobs whenever an alarm is created, toggled, edited, or deleted; broadcasts `state_sync`. |
| **Timers** | `GET /api/timers`, `POST /api/timers`, `PATCH /api/timers/{id}`, `DELETE /api/timers/{id}` | Calculates `ends_at`, arms countdown job on creation, cancels job on `cancelled`/`paused`/deletion; broadcasts `state_sync`. |
| **Notes** | `GET /api/notes`, `POST /api/notes`, `PATCH /api/notes/{id}`, `DELETE /api/notes/{id}` | Supports `?tag=` and `?keyword=` query filters. |
| **Snapshot** | `GET /api/schedule` | Returns consolidated `ScheduleSnapshot` (pending tasks, enabled alarms, active timers, server time). |

---

#### 11. `app/routers/chat.py` — Conversational AI & Voice Ingestion Routes
**Role:** Thin HTTP transport layer exposing ChroNova's natural language and voice command pipelines.

| Route Function | Endpoint | Execution Flow |
| :--- | :--- | :--- |
| `chat_command_route(payload: ChatRequest)` | `POST /api/chat` | Forwards `payload.text` to `llm_agent.parse_and_execute_command()` and returns `ChatResponse`. |
| `voice_command_route(file: UploadFile)` | `POST /api/voice` | Reads uploaded WAV bytes -> transcribes locally via `audio.transcribe_audio_bytes()` -> returns `HTTP 400` on invalid audio -> forwards transcript to `llm_agent.parse_and_execute_command()` -> returns `VoiceResponse`. |

---

### 5.4 Automated Test Scripts (`tests/`)

| Script | Stage-1 Test ID | What It Verifies |
| :--- | :--- | :--- |
| `tests/conftest.py` | Shared Fixtures | Creates isolated temporary SQLite databases per test (`monkeypatch`), mounts `TestClient(app)`, and provides mock LM Studio payloads for fast offline unit testing. |
| `tests/test_crud.py` | **TC-01** | Full create/read/update/delete lifecycles across `tasks`, `alarms`, `timers`, and `notes`; confirms invalid enums and zero/negative timer durations return `HTTP 422`. |
| `tests/test_tools_and_agent.py` | **TC-02, TC-03** | Unit-tests `execute_tool_call()` error handling and runs a 40+ prompt benchmark against live LM Studio to verify $\ge 95\%$ JSON validity and $< 3.0\text{ s}$ median latency. |
| `tests/test_scheduler_and_ws.py` | **TC-05, TC-06** | Connects a WebSocket test client to `/ws/clock`, verifies initial `state_sync`, measures real-time trigger drift ($< 1.0\text{ s}$), and simulates a mid-countdown server restart to verify boot hydration. |
| `tests/test_voice_pipeline.py` | **TC-04** | Verifies corrupted audio rejection and submits sample English WAV clips to `POST /api/voice` to validate the full offline `STT -> SLM -> SQLite` loop. |

---

## 6. Module Dependency Hierarchy

Imports flow strictly **downward** to guarantee zero circular import errors:

```text
Level 0:  app/config.py, app/models.py
Level 1:  app/database.py                     (imports: config)
Level 2:  app/routers/ws.py                   (imports: database, config)
Level 3:  app/services/scheduler.py           (imports: config, database, ws)
          app/services/audio.py               (imports: config)
Level 4:  app/services/tools.py               (imports: config, models, database, scheduler, ws)
Level 5:  app/services/llm_agent.py           (imports: config, models, tools)
Level 6:  app/routers/manager.py              (imports: models, database, scheduler, ws)
          app/routers/chat.py                 (imports: models, llm_agent, audio)
Level 7:  app/main.py                         (imports: database, scheduler, all routers)
```

---

## 7. Database Schema & Startup Hydration (`clock.db`)

SQLite runs with `PRAGMA journal_mode=WAL;` and `PRAGMA busy_timeout=5000;` so concurrent REST reads and APScheduler writes never lock the database.

| Table | Key Columns | Constraints / Enums |
| :--- | :--- | :--- |
| **`tasks`** | `id`, `title`, `due_at`, `priority`, `status`, `created_at` | `priority IN ('low','med','high')`; `status IN ('pending','done')` |
| **`alarms`** | `id`, `label`, `trigger_time`, `recurrence`, `enabled`, `job_id` | `recurrence IN ('once','daily','weekdays')`; `enabled IN (0,1)` |
| **`timers`** | `id`, `label`, `duration_sec`, `ends_at`, `state`, `job_id` | `duration_sec > 0`; `state IN ('active','paused','done','cancelled')` |
| **`notes`** | `id`, `title`, `content`, `tag`, `created_at`, `updated_at` | `content NOT NULL`; optional `title` and `tag` |

**Startup Job Hydration Policy:** On every server boot, `scheduler.hydrate_jobs_from_db()` queries `alarms (enabled = 1)` and `timers (state = 'active')`. Future triggers are automatically re-registered in APScheduler via `job_id`, while timers whose `ends_at <= now` are cleanly marked `done`.

---

## 8. API Endpoints & JSON Contracts

### Contract A — Natural Language Command (`POST /api/chat`)
**Request:**
```json
{
  "text": "Set an alarm for lab notes submission at 6 PM"
}
```
**Response (`HTTP 200`):**
```json
{
  "status": "ok",
  "action_executed": "set_alarm",
  "record": {
    "id": 12,
    "label": "Lab notes submission",
    "trigger_time": "2026-12-10T18:00:00",
    "recurrence": "once",
    "enabled": 1,
    "job_id": "alarm_12"
  },
  "reply": "Alarm set for 6:00 PM labeled Lab notes submission."
}
```

### Contract B — Real-Time Alert Push (`WS /ws/clock`)
```json
{
  "type": "alarm_ring",
  "id": 12,
  "label": "Lab notes submission",
  "triggered_at": "2026-12-10T18:00:00+05:30"
}
```

---

## 9. Local Setup & Installation Guide

### Prerequisites
- **Python 3.11+**
- **LM Studio** installed on the Fog Host machine with a 4-bit quantized SLM loaded (e.g., **Gemma 4 E2B**).
- Recommended LM Studio settings: Context length `4096`–`8192`, local server enabled on port `1234` (`http://localhost:1234/v1`).

### 1. Clone & Create Virtual Environment
```bash
git clone https://github.com/<your-username>/Ai-Personal-Manager.git
cd Ai-Personal-Manager

python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate
```

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure Environment (Optional `.env`)
```env
LLM_BASE_URL=http://localhost:1234/v1
LLM_API_KEY=lm-studio
LLM_MODEL_NAME=local-model
DB_PATH=clock.db
TIMEZONE=Asia/Kolkata
STT_MODEL_SIZE=base.en
STT_COMPUTE_TYPE=int8
```

### 4. Start the Fog Host Server
Make sure the LM Studio Local Server is running, then launch FastAPI:
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
- **Interactive Swagger API Docs:** `http://localhost:8000/docs`
- **Health Check:** `http://localhost:8000/health`
- **WebSocket Endpoint:** `ws://<host-lan-ip>:8000/ws/clock`

---

## 10. Verification & Testing Strategy

Run the automated test suite with:
```bash
pytest -v
```

| Test ID | Category | Metric Measured | Target Pass Criterion |
| :--- | :--- | :--- | :--- |
| **TC-01** | CRUD Integrity | HTTP status & SQLite row consistency | 100% pass; invalid inputs rejected with `HTTP 422` |
| **TC-02** | Tool-Call Accuracy | Valid JSON tool-call & parameter rate (40+ prompts) | >= 95% valid JSON schema; safe fallback on ambiguity |
| **TC-03** | Text-to-Action Latency | Wall-clock time (`POST /api/chat` -> `HTTP 200`) | Median < 3.0 s on Fog Host Server |
| **TC-04** | Voice-to-Action Loop | Offline WAV transcription & DB execution (10 clips) | >= 90% intended DB actions completed offline |
| **TC-05** | Alert Push Drift | Absolute drift `\|t_received - t_target\|` on `/ws/clock` | Trigger drift < 1.0 s over private Wi-Fi LAN |
| **TC-06** | Restart Hydration | Alert delivery after mid-countdown server reboot | 100% of active future jobs restored and fired on time |

---

## 11. Stage-2 Hardware Roadmap

With the Fog Host Server backend and JSON contracts locked in Stage-1, **Project Stage-2** integrates the physical **Edge Desk Unit**:
- **ESP32 DevKit V1** (Dual-core Wi-Fi/BLE microcontroller)
- **INMP441 MEMS I2S Microphone** (Digital omnidirectional voice capture)
- **MAX98357A I2S Class-D Amplifier + 3W Speaker** (Local alert chimes & audio feedback)
- **BH1750 Ambient Light & Proximity Sensor** (I2C auto-dimming and presence-triggered briefings)
- **Glanceable Clock Display Client & Desk Enclosure** (Subscribed directly to `/ws/clock`)