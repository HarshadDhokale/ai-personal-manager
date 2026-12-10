import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.database import get_schedule_snapshot

logger = logging.getLogger(__name__)
router = APIRouter(tags=["WebSocket"])


class ConnectionManager:
    def __init__(self) -> None:
        self.active_connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.add(websocket)
        logger.info("WS client connected. Active clients: %d", len(self.active_connections))

    def disconnect(self, websocket: WebSocket) -> None:
        self.active_connections.discard(websocket)
        logger.info("WS client disconnected. Active clients: %d", len(self.active_connections))

    async def send_personal_json(self, websocket: WebSocket, payload: dict[str, Any]) -> None:
        await websocket.send_json(payload)

    async def broadcast_json(self, payload: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        for ws in list(self.active_connections):
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(ws)


ws_manager = ConnectionManager()


async def broadcast_state_sync() -> None:
    """Push the latest tasks, alarms, and timers snapshot to all connected clock UIs."""
    snapshot = get_schedule_snapshot()
    await ws_manager.broadcast_json({"type": "state_sync", "data": snapshot})


@router.websocket("/ws/clock")
async def websocket_clock_endpoint(websocket: WebSocket) -> None:
    await ws_manager.connect(websocket)
    try:
        # Send immediate initial state snapshot on connect
        await ws_manager.send_personal_json(
            websocket,
            {"type": "state_sync", "data": get_schedule_snapshot()},
        )
        while True:
            message = await websocket.receive_text()
            if message.strip().lower() == "ping":
                await ws_manager.send_personal_json(websocket, {"type": "pong"})
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)