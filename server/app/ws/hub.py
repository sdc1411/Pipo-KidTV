from __future__ import annotations

import logging
from typing import Any

from fastapi import WebSocket

from app.db.database import OWNER_FAMILY_ID
from app.security import SESSION_COOKIE_NAME
from app.timeutil import now_iso

logger = logging.getLogger(__name__)


def parent_socket_token(ws: WebSocket) -> str:
    return ws.cookies.get(SESSION_COOKIE_NAME) or ws.query_params.get("token", "")


def _default_device_state(
    device_id: str,
    device_name: str = "FPT Play 650",
    device_type: str = "tv",
    *,
    family_id: str = OWNER_FAMILY_ID,
) -> dict[str, Any]:
    return {
        "device_id": device_id,
        "family_id": family_id,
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
        self.tv_sockets_by_family: dict[str, set[WebSocket]] = {}
        self.device_sockets: dict[str, set[WebSocket]] = {}
        self.socket_device_map: dict[WebSocket, str] = {}
        self.socket_family_map: dict[WebSocket, str] = {}
        self.device_family_map: dict[str, str] = {"dev_default": OWNER_FAMILY_ID}
        self.parent_sockets: set[WebSocket] = set()
        self.parent_sockets_by_family: dict[str, set[WebSocket]] = {}
        self.parent_socket_users: dict[WebSocket, str] = {}
        self.device_states: dict[str, dict[str, Any]] = {
            "dev_default": _default_device_state(
                "dev_default", "FPT Play 650", "tv", family_id=OWNER_FAMILY_ID
            )
        }
        self.tv_live_state: dict[str, Any] = dict(self.device_states["dev_default"])

    def _ensure_device_state(
        self,
        device_id: str,
        device_name: str | None = None,
        device_type: str | None = None,
        *,
        family_id: str = OWNER_FAMILY_ID,
    ) -> dict[str, Any]:
        st = self.device_states.get(device_id)
        if st is None:
            st = _default_device_state(
                device_id,
                device_name or device_id,
                device_type or "phone",
                family_id=family_id,
            )
            self.device_states[device_id] = st
        else:
            st["family_id"] = family_id
            if device_name:
                st["device_name"] = device_name
            if device_type:
                st["device_type"] = device_type
        self.device_family_map[device_id] = family_id
        return st

    def list_device_states(self, *, family_id: str) -> list[dict[str, Any]]:
        return [
            dict(s)
            for s in self.device_states.values()
            if s.get("family_id") == family_id
        ]

    def active_family_ids(self) -> set[str]:
        return set(self.parent_sockets_by_family.keys()) | set(self.tv_sockets_by_family.keys())

    def snapshot_live(
        self, *, family_id: str, device_id: str | None = None
    ) -> dict[str, Any]:
        family_devices = self.list_device_states(family_id=family_id)
        base: dict[str, Any] | None = None
        if device_id:
            cand = self.device_states.get(device_id)
            if cand and cand.get("family_id") == family_id:
                base = dict(cand)
        if base is None:
            online_dev = next((d for d in family_devices if d.get("online")), None)
            if online_dev is not None:
                base = dict(online_dev)
            elif family_devices:
                base = dict(family_devices[0])
            else:
                base = _default_device_state("", "Chưa có thiết bị", "tv", family_id=family_id)
        base["devices"] = family_devices
        base["online_devices_count"] = sum(1 for d in family_devices if d.get("online"))
        return base

    async def connect_tv(
        self,
        ws: WebSocket,
        *,
        family_id: str,
        device_id: str = "dev_default",
        device_name: str = "FPT Play 650",
        device_type: str = "tv",
    ) -> None:
        await ws.accept()
        self.tv_sockets.add(ws)
        self.tv_sockets_by_family.setdefault(family_id, set()).add(ws)
        self.device_sockets.setdefault(device_id, set()).add(ws)
        self.socket_device_map[ws] = device_id
        self.socket_family_map[ws] = family_id
        self.device_family_map[device_id] = family_id

        st = self._ensure_device_state(
            device_id, device_name, device_type, family_id=family_id
        )
        st["online"] = True
        st["last_heartbeat_at"] = now_iso(self.timezone)
        if family_id == OWNER_FAMILY_ID:
            if device_id == "dev_default":
                self.tv_live_state.update(st)
            else:
                self.tv_live_state["online"] = bool(
                    self.tv_sockets_by_family.get(OWNER_FAMILY_ID)
                )
        await self.broadcast_to_parents(
            "live_update",
            self.snapshot_live(family_id=family_id, device_id=device_id),
            family_id=family_id,
        )

    async def disconnect_tv(self, ws: WebSocket) -> None:
        self.tv_sockets.discard(ws)
        dev_id = self.socket_device_map.pop(ws, "")
        fam_id = self.socket_family_map.pop(
            ws, self.device_family_map.get(dev_id, OWNER_FAMILY_ID)
        )
        fam_socks = self.tv_sockets_by_family.get(fam_id)
        if fam_socks is not None:
            fam_socks.discard(ws)
            if not fam_socks:
                self.tv_sockets_by_family.pop(fam_id, None)
        dev_socks = self.device_sockets.get(dev_id)
        if dev_socks is not None:
            dev_socks.discard(ws)
            if not dev_socks:
                self.device_sockets.pop(dev_id, None)
                if dev_id in self.device_states:
                    self.device_states[dev_id]["online"] = False
        if fam_id == OWNER_FAMILY_ID:
            if dev_id == "dev_default" and dev_id in self.device_states:
                self.tv_live_state["online"] = self.device_states[dev_id]["online"]
            elif not self.tv_sockets_by_family.get(OWNER_FAMILY_ID):
                self.tv_live_state["online"] = False
        await self.broadcast_to_parents(
            "live_update",
            self.snapshot_live(family_id=fam_id, device_id=dev_id or None),
            family_id=fam_id,
        )

    async def close_device(self, device_id: str) -> None:
        sockets = list(self.device_sockets.pop(device_id, set()))
        fam_id = self.device_family_map.get(device_id, OWNER_FAMILY_ID)
        for ws in sockets:
            self.tv_sockets.discard(ws)
            fam_socks = self.tv_sockets_by_family.get(fam_id)
            if fam_socks is not None:
                fam_socks.discard(ws)
                if not fam_socks:
                    self.tv_sockets_by_family.pop(fam_id, None)
            self.socket_device_map.pop(ws, None)
            self.socket_family_map.pop(ws, None)
            try:
                await ws.close(code=4401)
            except Exception:
                logger.debug("Device socket was already closed", exc_info=True)
        if device_id in self.device_states:
            self.device_states[device_id]["online"] = False
        if device_id == "dev_default" and fam_id == OWNER_FAMILY_ID:
            self.tv_live_state["online"] = False

    def drop_device_state(self, device_id: str) -> None:
        self.device_states.pop(device_id, None)
        self.device_family_map.pop(device_id, None)

    async def connect_parent(
        self, ws: WebSocket, *, family_id: str, user_id: str = ""
    ) -> None:
        await ws.accept()
        self.parent_sockets.add(ws)
        self.parent_sockets_by_family.setdefault(family_id, set()).add(ws)
        self.socket_family_map[ws] = family_id
        if user_id:
            self.parent_socket_users[ws] = user_id
        try:
            await ws.send_json(
                self._envelope("live_update", self.snapshot_live(family_id=family_id))
            )
        except Exception:
            self.disconnect_parent(ws)

    def disconnect_parent(self, ws: WebSocket) -> None:
        self.parent_sockets.discard(ws)
        fam_id = self.socket_family_map.pop(ws, None)
        if fam_id and fam_id in self.parent_sockets_by_family:
            self.parent_sockets_by_family[fam_id].discard(ws)
            if not self.parent_sockets_by_family[fam_id]:
                self.parent_sockets_by_family.pop(fam_id, None)
        self.parent_socket_users.pop(ws, None)

    async def close_parents(
        self, except_token: str | None = None, user_id: str | None = None
    ) -> None:
        """Drop parent sockets opened with another session than `except_token` (scoped to `user_id` if given)."""
        for ws in list(self.parent_sockets):
            if user_id and self.parent_socket_users.get(ws) != user_id:
                continue
            if except_token and parent_socket_token(ws) == except_token:
                continue
            self.disconnect_parent(ws)
            try:
                await ws.close(code=4401)
            except Exception:
                logger.debug("Parent socket was already closed", exc_info=True)

    def _envelope(self, event: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {"event": event, "payload": payload, "ts": now_iso(self.timezone)}

    async def _broadcast(
        self,
        sockets: set[WebSocket],
        event: str,
        payload: dict[str, Any],
        *,
        is_parent: bool = False,
    ) -> int:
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
            if is_parent:
                self.disconnect_parent(ws)
            else:
                self.tv_sockets.discard(ws)
                fam_id = self.socket_family_map.pop(ws, None)
                if fam_id and fam_id in self.tv_sockets_by_family:
                    self.tv_sockets_by_family[fam_id].discard(ws)
                    if not self.tv_sockets_by_family[fam_id]:
                        self.tv_sockets_by_family.pop(fam_id, None)
                dev_id = self.socket_device_map.pop(ws, None)
                if dev_id and dev_id in self.device_sockets:
                    self.device_sockets[dev_id].discard(ws)
        return sent

    async def broadcast_to_tv(
        self,
        event: str,
        payload: dict[str, Any],
        *,
        family_id: str,
        device_id: str | None = None,
    ) -> int:
        clean_id = (device_id or "").strip()
        if clean_id:
            if self.device_family_map.get(clean_id) != family_id:
                return 0
            return await self._broadcast(
                self.device_sockets.get(clean_id, set()), event, payload, is_parent=False
            )
        return await self._broadcast(
            self.tv_sockets_by_family.get(family_id, set()), event, payload, is_parent=False
        )

    async def broadcast_to_parents(
        self,
        event: str,
        payload: dict[str, Any],
        *,
        family_id: str,
    ) -> int:
        return await self._broadcast(
            self.parent_sockets_by_family.get(family_id, set()), event, payload, is_parent=True
        )

    async def broadcast_all_families(self, event: str, payload: dict[str, Any]) -> None:
        for fid in list(self.active_family_ids()):
            await self.broadcast_to_tv(event, payload, family_id=fid)
            await self.broadcast_to_parents(event, payload, family_id=fid)

    def update_live(
        self,
        *,
        family_id: str,
        device_id: str = "dev_default",
        device_name: str | None = None,
        device_type: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        st = self._ensure_device_state(
            device_id, device_name, device_type, family_id=family_id
        )
        st.update(kwargs)
        st["family_id"] = family_id
        st["last_heartbeat_at"] = now_iso(self.timezone)
        if self.device_sockets.get(device_id):
            st["online"] = True
        if family_id == OWNER_FAMILY_ID:
            owner_devs = self.list_device_states(family_id=OWNER_FAMILY_ID)
            if device_id == "dev_default":
                self.tv_live_state.update(st)
            elif not self.device_sockets.get("dev_default") and len(owner_devs) == 1:
                self.tv_live_state.update(st)
        return self.snapshot_live(family_id=family_id, device_id=device_id)
