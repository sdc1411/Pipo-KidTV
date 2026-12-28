from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


def _parse_chat_ids(raw: str) -> list[str]:
    return [c.strip() for c in raw.replace(";", ",").split(",") if c.strip()]


class TelegramBotWorker:
    """Outbound long-polling Telegram Bot worker (no inbound port required)."""

    def __init__(self, app_state: Any) -> None:
        self.app_state = app_state
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._offset = 0

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run_loop(), name="pipo-kidtv-telegram")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _get_config(self) -> tuple[bool, str, list[str]]:
        db = self.app_state.db
        enabled = (await db.get_setting("telegram_enabled", "false")).lower() == "true"
        token = (await db.get_setting("telegram_token", "")).strip()
        chats = _parse_chat_ids(await db.get_setting("telegram_chat_ids", ""))
        return enabled, token, chats

    async def send_message(
        self,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        enabled, token, chats = await self._get_config()
        if not enabled or not token or not chats:
            return False
        ok = False
        async with httpx.AsyncClient(timeout=10.0) as client:
            for cid in chats:
                payload: dict[str, Any] = {"chat_id": cid, "text": text}
                if reply_markup:
                    payload["reply_markup"] = reply_markup
                try:
                    resp = await client.post(
                        f"https://api.telegram.org/bot{token}/sendMessage",
                        json=payload,
                    )
                    if resp.status_code == 200:
                        ok = True
                except Exception as exc:
                    logger.warning("Telegram sendMessage failed for %s: %s", cid, exc)
        return ok

    async def send_test(self, token: str, chat_ids_raw: str) -> dict[str, Any]:
        chats = _parse_chat_ids(chat_ids_raw)
        if not token or not chats:
            return {"ok": False, "detail": "Thiếu Telegram Bot Token hoặc Chat ID."}
        sent = 0
        async with httpx.AsyncClient(timeout=10.0) as client:
            for cid in chats:
                resp = await client.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    json={
                        "chat_id": cid,
                        "text": "✅ Kết nối Pipo KidTV Bot thành công! Bạn có thể dùng /status, /msg, /popup, /lock, /adult, /standby, /approve.",
                    },
                )
                if resp.status_code == 200:
                    sent += 1
        return {"ok": sent > 0, "sent": sent, "total": len(chats)}

    async def notify_overtime_request(self, req: dict[str, Any]) -> None:
        req_min = int(req["requested_minutes"])
        req_id = req["id"]
        custom_alt = 5 if req_min > 5 else 10
        text = (
            f"🙏 YÊU CẦU XIN THÊM GIỜ\n"
            f"• Bé: {req.get('child_name', req['child_id'])}\n"
            f"• Xin thêm: +{req_min} phút\n"
            f"• Lý do: {req.get('reason') or '(không ghi)'}\n"
            f"• Mã: {req_id}\n"
            f"💡 Duyệt số phút tùy chỉnh: /approve {req_id} <số_phút>"
        )
        markup = {
            "inline_keyboard": [
                [
                    {"text": f"✅ Duyệt +{req_min}p", "callback_data": f"ot:approve:{req_id}:{req_min}"},
                    {"text": f"✅ +{custom_alt}p", "callback_data": f"ot:approve:{req_id}:{custom_alt}"},
                    {"text": "❌ Từ chối", "callback_data": f"ot:deny:{req_id}:0"},
                ]
            ]
        }
        await self.send_message(text, reply_markup=markup)

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                enabled, token, chats = await self._get_config()
                if not enabled or not token:
                    await asyncio.sleep(5.0)
                    continue

                async with httpx.AsyncClient(timeout=30.0) as client:
                    resp = await client.get(
                        f"https://api.telegram.org/bot{token}/getUpdates",
                        params={"offset": self._offset, "timeout": 20},
                    )
                    if resp.status_code != 200:
                        await asyncio.sleep(5.0)
                        continue
                    data = resp.json()
                    for upd in data.get("result", []):
                        self._offset = max(self._offset, int(upd["update_id"]) + 1)
                        await self._handle_update(upd, set(chats), client, token)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Telegram polling error: %s", exc)
                await asyncio.sleep(5.0)

    async def _handle_update(
        self,
        upd: dict[str, Any],
        allowed_chats: set[str],
        client: httpx.AsyncClient,
        token: str,
    ) -> None:
        from app.services import decide_overtime_request, send_tv_message

        if "callback_query" in upd:
            cb = upd["callback_query"]
            chat_id = str(cb.get("message", {}).get("chat", {}).get("id", ""))
            if chat_id not in allowed_chats:
                return
            data = str(cb.get("data", ""))
            if data.startswith("ot:"):
                parts = data.split(":")
                if len(parts) == 4:
                    action, req_id, mins_str = parts[1], parts[2], parts[3]
                    try:
                        res = await decide_overtime_request(
                            self.app_state,
                            req_id,
                            "approve" if action == "approve" else "deny",
                            int(mins_str) if action == "approve" else None,
                            decided_by="telegram",
                        )
                        answer_txt = (
                            f"Đã duyệt +{res['approved_minutes']} phút"
                            if res["status"] == "approved"
                            else "Đã từ chối yêu cầu"
                        )
                    except Exception as exc:
                        answer_txt = f"Lỗi: {exc}"
                    await client.post(
                        f"https://api.telegram.org/bot{token}/answerCallbackQuery",
                        json={"callback_query_id": cb["id"], "text": answer_txt},
                    )
                    await self.send_message(f"📺 {answer_txt}")
            return

        msg = upd.get("message")
        if not msg:
            return
        chat_id = str(msg.get("chat", {}).get("id", ""))
        # An empty allow-list means nobody is allowed, not everybody.
        if chat_id not in allowed_chats:
            return
        text = str(msg.get("text", "")).strip()
        if not text.startswith("/"):
            return

        cmd, *rest = text.split(" ", 1)
        arg = rest[0].strip() if rest else ""
        cmd = cmd.split("@")[0].lower()

        if cmd == "/status":
            s = self.app_state.hub.tv_live_state
            reply = (
                f"📺 Trạng thái TV FPT Play 650\n"
                f"• Kết nối: {'Online' if s['online'] else 'Offline'}\n"
                f"• Chế độ: {s['mode']}\n"
                f"• Bé: {s.get('active_child_name') or '—'}\n"
                f"• Ứng dụng: {s.get('active_app_label') or '—'}\n"
                f"• Còn lại: {int(s.get('session_remaining_sec', 0)) // 60} phút"
            )
            await self.send_message(reply)
        elif cmd == "/msg" and arg:
            await send_tv_message(
                self.app_state,
                text=arg,
                display_type="banner",
                tts=True,
                duration_sec=20,
                sender="Bố Mẹ (Telegram)",
            )
            await self.send_message(f"💬 Đã gửi banner lên TV: {arg}")
        elif cmd == "/popup" and arg:
            await send_tv_message(
                self.app_state,
                text=arg,
                display_type="popup",
                tts=True,
                duration_sec=0,
                sender="Bố Mẹ (Telegram)",
            )
            await self.send_message(f"📢 Đã gửi popup bắt OK lên TV: {arg}")
        elif cmd == "/lock":
            await self.app_state.hub.broadcast_to_tv("control_command", {"command": "lock"})
            await self.send_message("🔒 Đã gửi lệnh khóa TV!")
        elif cmd == "/adult":
            await self.app_state.hub.broadcast_to_tv(
                "control_command", {"command": "adult_mode", "enabled": True, "duration_min": 120}
            )
            await self.send_message("👨‍👩‍👧 Đã bật Chế độ Người lớn (120 phút)!")
        elif cmd == "/standby":
            await self.app_state.hub.broadcast_to_tv("control_command", {"command": "standby"})
            await self.send_message("⏻ Đã gửi lệnh Standby (HDMI-CEC)!")
        elif cmd == "/approve":
            parts = arg.split()
            if len(parts) == 2 and parts[1].isdigit():
                try:
                    res = await decide_overtime_request(
                        self.app_state, parts[0], "approve", int(parts[1]), decided_by="telegram"
                    )
                    await self.send_message(f"✅ Đã duyệt +{res['approved_minutes']} phút cho {res.get('child_name', '')}!")
                except Exception as exc:
                    await self.send_message(f"❌ Không duyệt được: {exc}")
            else:
                await self.send_message("Cú pháp: /approve <mã_yêu_cầu> <số_phút>")
