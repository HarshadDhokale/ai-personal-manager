import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app
from app.config import get_local_now, get_settings
from app.database import init_db
from app.routers import chat, manager, ws
from app.services.scheduler import (
    hydrate_jobs_from_db,
    list_armed_jobs,
    shutdown_scheduler,
    start_scheduler,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    start_scheduler()
    hydrate_jobs_from_db()
    yield
    shutdown_scheduler()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(ws.router)
    app.include_router(manager.router)
    app.include_router(chat.router)
    @app.get("/health", tags=["System"])
    async def health_check() -> dict[str, Any]:
        return {
            "status": "ok",
            "app": settings.APP_NAME,
            "server_time": get_local_now().isoformat(timespec="seconds"),
            "armed_jobs": list_armed_jobs(),
            "ws_clients": len(ws.ws_manager.active_connections),
        }

    return app


app = create_app()