from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.db.database import OWNER_FAMILY_ID
from app.security import resolve_device_by_token, verify_parent_token
from app.ws.hub import parent_socket_token

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/tv")
async def ws_tv_endpoint(ws: WebSocket) -> None:
    token = ws.headers.get("x-tv-token", "")  # not from the URL, which ends up in access logs
    dev = await resolve_device_by_token(token, ws.app.state)
    if not dev:
        await ws.close(code=4401)
        return

    hub = ws.app.state.hub
    dev_id = str(dev["id"])
    fam_id = str(dev.get("family_id") or OWNER_FAMILY_ID)
    await hub.connect_tv(
        ws,
        family_id=fam_id,
        device_id=dev_id,
        device_name=str(dev["name"]),
        device_type=str(dev["device_type"]),
    )
    try:
        while True:
            msg = await ws.receive_json()
            if msg.get("event") == "ping":
                await ws.send_json({"event": "pong", "payload": {}})
            elif msg.get("event") == "state" and isinstance(msg.get("payload"), dict):
                # Never allow client payload to override server-assigned identity
                safe_payload = {
                    k: v
                    for k, v in msg["payload"].items()
                    if k not in ("family_id", "device_id")
                }
                updated = hub.update_live(
                    family_id=fam_id, device_id=dev_id, **safe_payload
                )
                await hub.broadcast_to_parents("live_update", updated, family_id=fam_id)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await hub.disconnect_tv(ws)


@router.websocket("/ws/parent")
async def ws_parent_endpoint(ws: WebSocket) -> None:
    token = parent_socket_token(ws)
    principal = await verify_parent_token(token, ws.app.state)
    if not principal:
        await ws.close(code=4401)
        return

    hub = ws.app.state.hub
    await hub.connect_parent(ws, family_id=principal.family_id, user_id=principal.user_id)
    try:
        while True:
            msg = await ws.receive_json()
            # The session can end while the socket is open (expiry, password reset, user disabled).
            if not await verify_parent_token(token, ws.app.state):
                await ws.close(code=4401)
                break
            if msg.get("event") == "ping":
                await ws.send_json({"event": "pong", "payload": {}})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        hub.disconnect_parent(ws)
