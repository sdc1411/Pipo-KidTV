from __future__ import annotations

import logging
from typing import Any

from fastapi import WebSocket

from app.security import SESSION_COOKIE_NAME
from app.timeutil import now_iso

logger = logging.getLogger(__name__)


def parent_socket_token(ws: WebSocket) -> str:
    return ws.cookies.get(SESSION_COOKIE_NAME) or ws.query_params.get("token", "")


class RealtimeHub:
    def __init__(self, timezone: str = "Asia/Ho_Chi_Minh") -> None:
        self.timezone = timezone
        self.tv_sockets: set[WebSocket] = set()
        self.parent_sockets: set[WebSocket] = set()
        self.tv_live_state: dict[str, Any] = {
            "online": False,
            "mode": "lock",  # lock | quiz | watch | timeout | bedtime | adult
            "active_child_id": None,
            "active_child_name": None,
            "active_app_package": None,
            "active_app_label": "Chưa mở ứng dụng",
            "session_remaining_sec": 0,
            "adult_mode": False,
            "adult_expires_at": None,
            "apk_version": None,
            "last_heartbeat_at": None,
        }

    async def connect_tv(self, ws: WebSocket) -> None:
        await ws.accept()
        self.tv_sockets.add(ws)
        self.tv_live_state["online"] = True
        self.tv_live_state["last_heartbeat_at"] = now_iso(self.timezone)
        await self.broadcast_to_parents("live_update", dict(self.tv_live_state))

    async def disconnect_tv(self, ws: WebSocket) -> None:
        self.tv_sockets.discard(ws)
        if not self.tv_sockets:
            self.tv_live_state["online"] = False
            await self.broadcast_to_parents("live_update", dict(self.tv_live_state))

    async def connect_parent(self, ws: WebSocket) -> None:
        await ws.accept()
        self.parent_sockets.add(ws)
        # Push current snapshot immediately
        try:
            await ws.send_json(self._envelope("live_update", dict(self.tv_live_state)))
        except Exception:
            self.parent_sockets.discard(ws)

    def disconnect_parent(self, ws: WebSocket) -> None:
        self.parent_sockets.discard(ws)

    async def close_parents(self, except_token: str | None = None) -> None:
        """Drop the parent sockets opened with another session than `except_token`."""
        for ws in list(self.parent_sockets):
            if except_token and parent_socket_token(ws) == except_token:
                continue
            self.parent_sockets.discard(ws)
            try:
                await ws.close(code=4401)
            except Exception:
                logger.debug("Parent socket was already closed", exc_info=True)

    def _envelope(self, event: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {"event": event, "payload": payload, "ts": now_iso(self.timezone)}

    async def _broadcast(self, sockets: set[WebSocket], event: str, payload: dict[str, Any]) -> int:
        msg = self._envelope(event, payload)
        dead: list[WebSocket] = []
        sent = 0
        for ws in list(sockets):
            try:
                await ws.send_json(msg)
                sent += 1
            except Exception:
                dead.append(ws)
        for ws in dead:
            sockets.discard(ws)
        return sent

    async def broadcast_to_tv(self, event: str, payload: dict[str, Any]) -> int:
        return await self._broadcast(self.tv_sockets, event, payload)

    async def broadcast_to_parents(self, event: str, payload: dict[str, Any]) -> int:
        return await self._broadcast(self.parent_sockets, event, payload)

    def update_live(self, **kwargs: Any) -> dict[str, Any]:
        self.tv_live_state.update(kwargs)
        self.tv_live_state["last_heartbeat_at"] = now_iso(self.timezone)
        if self.tv_sockets:
            self.tv_live_state["online"] = True
        return dict(self.tv_live_state)
