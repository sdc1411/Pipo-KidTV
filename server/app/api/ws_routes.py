from __future__ import annotations

import hmac

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.security import verify_parent_token
from app.ws.hub import parent_socket_token

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/tv")
async def ws_tv_endpoint(ws: WebSocket) -> None:
    token = ws.headers.get("x-tv-token", "")  # not from the URL, which ends up in access logs
    expected = ws.app.state.tv_token
    if not token or not hmac.compare_digest(token, expected):
        await ws.close(code=4401)
        return

    hub = ws.app.state.hub
    await hub.connect_tv(ws)
    try:
        while True:
            msg = await ws.receive_json()
            if msg.get("event") == "ping":
                await ws.send_json({"event": "pong", "payload": {}})
            elif msg.get("event") == "state" and isinstance(msg.get("payload"), dict):
                updated = hub.update_live(**msg["payload"])
                await hub.broadcast_to_parents("live_update", updated)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await hub.disconnect_tv(ws)


@router.websocket("/ws/parent")
async def ws_parent_endpoint(ws: WebSocket) -> None:
    token = parent_socket_token(ws)
    if not await verify_parent_token(token, ws.app.state):
        await ws.close(code=4401)
        return

    hub = ws.app.state.hub
    await hub.connect_parent(ws)
    try:
        while True:
            msg = await ws.receive_json()
            # The session can end while the socket is open (expiry, password reset from the CLI).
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
