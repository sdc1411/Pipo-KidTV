from __future__ import annotations

import logging
from typing import Any

from fastapi import WebSocket

from app.security import SESSION_COOKIE_NAME
from app.timeutil import now_iso

logger = logging.getLogger(__name__)


def parent_socket_token(ws: WebSocket) -> str:
    return ws.cookies.get(SESSION_COOKIE_NAME) or ws.query_params.get("token", "")


def _default_device_state(
    device_id: str,
    device_name: str = "FPT Play 650",
    device_type: str = "tv",
) -> dict[str, Any]:
    return {
        "device_id": device_id,
        "device_name": device_name,
        "device_type": device_type,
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
        "accessibility_enabled": None,
        "overlay_enabled": None,
        "usage_stats_enabled": None,
        "last_heartbeat_at": None,
    }


class RealtimeHub:
    def __init__(self, timezone: str = "Asia/Ho_Chi_Minh") -> None:
        self.timezone = timezone
        self.tv_sockets: set[WebSocket] = set()
        self.device_sockets: dict[str, set[WebSocket]] = {}
        self.socket_device_map: dict[WebSocket, str] = {}
        self.parent_sockets: set[WebSocket] = set()
        self.device_states: dict[str, dict[str, Any]] = {
            "dev_default": _default_device_state("dev_default", "FPT Play 650", "tv")
        }
        self.tv_live_state: dict[str, Any] = dict(self.device_states["dev_default"])

    def _ensure_device_state(
        self,
        device_id: str,
        device_name: str | None = None,
        device_type: str | None = None,
    ) -> dict[str, Any]:
        st = self.device_states.get(device_id)
        if st is None:
            st = _default_device_state(
                device_id,
                device_name or device_id,
                device_type or "phone",
            )
            self.device_states[device_id] = st
        else:
            if device_name:
                st["device_name"] = device_name
            if device_type:
                st["device_type"] = device_type
        return st

    def list_device_states(self) -> list[dict[str, Any]]:
        return [dict(s) for s in self.device_states.values()]

    def snapshot_live(self, device_id: str | None = None) -> dict[str, Any]:
        base = (
            dict(self.device_states[device_id])
            if device_id and device_id in self.device_states
            else dict(self.tv_live_state)
        )
        base["devices"] = self.list_device_states()
        base["online_devices_count"] = sum(1 for s in self.device_states.values() if s.get("online"))
        return base

    async def connect_tv(
        self,
        ws: WebSocket,
        *,
        device_id: str = "dev_default",
        device_name: str = "FPT Play 650",
        device_type: str = "tv",
    ) -> None:
        await ws.accept()
        self.tv_sockets.add(ws)
        self.device_sockets.setdefault(device_id, set()).add(ws)
        self.socket_device_map[ws] = device_id

        st = self._ensure_device_state(device_id, device_name, device_type)
        st["online"] = True
        st["last_heartbeat_at"] = now_iso(self.timezone)
        if device_id == "dev_default":
            self.tv_live_state.update(st)
        else:
            self.tv_live_state["online"] = bool(self.tv_sockets)
        await self.broadcast_to_parents("live_update", self.snapshot_live(device_id))

    async def disconnect_tv(self, ws: WebSocket) -> None:
        self.tv_sockets.discard(ws)
        dev_id = self.socket_device_map.pop(ws, "dev_default")
        dev_socks = self.device_sockets.get(dev_id)
        if dev_socks is not None:
            dev_socks.discard(ws)
            if not dev_socks:
                self.device_sockets.pop(dev_id, None)
                if dev_id in self.device_states:
                    self.device_states[dev_id]["online"] = False
        if dev_id == "dev_default" and dev_id in self.device_states:
            self.tv_live_state["online"] = self.device_states[dev_id]["online"]
        elif not self.tv_sockets:
            self.tv_live_state["online"] = False
        await self.broadcast_to_parents("live_update", self.snapshot_live(dev_id))

    async def close_device(self, device_id: str) -> None:
        sockets = list(self.device_sockets.pop(device_id, set()))
        for ws in sockets:
            self.tv_sockets.discard(ws)
            self.socket_device_map.pop(ws, None)
            try:
                await ws.close(code=4401)
            except Exception:
                logger.debug("Device socket was already closed", exc_info=True)
        if device_id in self.device_states:
            self.device_states[device_id]["online"] = False
        if device_id == "dev_default":
            self.tv_live_state["online"] = False

    async def connect_parent(self, ws: WebSocket) -> None:
        await ws.accept()
        self.parent_sockets.add(ws)
        try:
            await ws.send_json(self._envelope("live_update", self.snapshot_live()))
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
            dev_id = self.socket_device_map.pop(ws, None)
            if dev_id and dev_id in self.device_sockets:
                self.device_sockets[dev_id].discard(ws)
        return sent

    async def broadcast_to_tv(
        self, event: str, payload: dict[str, Any], *, device_id: str | None = None
    ) -> int:
        clean_id = (device_id or "").strip()
        if clean_id:
            return await self._broadcast(self.device_sockets.get(clean_id, set()), event, payload)
        return await self._broadcast(self.tv_sockets, event, payload)

    async def broadcast_to_parents(self, event: str, payload: dict[str, Any]) -> int:
        return await self._broadcast(self.parent_sockets, event, payload)

    def update_live(
        self,
        *,
        device_id: str = "dev_default",
        device_name: str | None = None,
        device_type: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        st = self._ensure_device_state(device_id, device_name, device_type)
        st.update(kwargs)
        st["last_heartbeat_at"] = now_iso(self.timezone)
        if self.device_sockets.get(device_id):
            st["online"] = True
        if device_id == "dev_default":
            self.tv_live_state.update(st)
        elif not self.device_sockets.get("dev_default") and len(self.device_states) == 1:
            self.tv_live_state.update(st)
        return self.snapshot_live(device_id)
