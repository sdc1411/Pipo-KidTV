from __future__ import annotations

import asyncio
import logging
import shlex
from typing import Any

import httpx

from app.audit import write_audit
from app.db.database import OWNER_FAMILY_ID

logger = logging.getLogger(__name__)


def _parse_chat_ids(raw: str) -> list[str]:
    return [c.strip() for c in raw.replace(";", ",").split(",") if c.strip()]


class TelegramBotWorker:
    """Outbound long-polling Telegram Bot worker (no inbound port required)."""

    def __init__(self, app_state: Any, *, family_id: str = OWNER_FAMILY_ID) -> None:
        self.app_state = app_state
        self.family_id = family_id
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._offset = 0
        self._consecutive_errors = 0

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(
                self._run_loop(), name=f"pipo-kidtv-telegram-{self.family_id}"
            )

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _sleep_or_stop(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=seconds)
        except TimeoutError:
            pass

    async def _is_family_active(self) -> bool:
        from app.integrations.bot_manager import is_family_active

        return await is_family_active(self.app_state.db, self.family_id)

    async def _get_config(self) -> tuple[bool, str, list[str]]:
        if not await self._is_family_active():
            return False, "", []
        db = self.app_state.db
        enabled_raw = await db.get_family_setting(self.family_id, "telegram_enabled", "")
        if not enabled_raw and self.family_id == OWNER_FAMILY_ID:
            enabled_raw = await db.get_setting("telegram_enabled", "false")
        token = (await db.get_family_setting(self.family_id, "telegram_token", "")).strip()
        if not token and self.family_id == OWNER_FAMILY_ID:
            token = (await db.get_setting("telegram_token", "")).strip()
        chats_raw = await db.get_family_setting(self.family_id, "telegram_chat_ids", "")
        if not chats_raw and self.family_id == OWNER_FAMILY_ID:
            chats_raw = await db.get_setting("telegram_chat_ids", "")
        return enabled_raw.lower() == "true", token, _parse_chat_ids(chats_raw)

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
                        "text": "✅ Kết nối Pipo KidTV Bot thành công! Bạn có thể dùng /status, /msg, /popup, /lock, /adult, /standby, /approve, /trao, /huyqua.",
                    },
                )
                if resp.status_code == 200:
                    sent += 1
        return {"ok": sent > 0, "sent": sent, "total": len(chats)}

    async def notify_overtime_request(self, req: dict[str, Any]) -> None:
        req_min = int(req["requested_minutes"])
        req_id = req["id"]
        custom_alt = 5 if req_min > 5 else 10
        dev_line = f"• Thiết bị: {req['device_name']}\n" if req.get("device_name") else ""
        text = (
            f"🙏 YÊU CẦU XIN THÊM GIỜ\n"
            f"• Bé: {req.get('child_name', req['child_id'])}\n"
            f"{dev_line}"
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

    async def notify_reward_redemption(self, rd: dict[str, Any]) -> None:
        rd_id = rd["id"]
        icon = rd.get("reward_icon") or "🎁"
        title = rd.get("reward_title") or "Quà tặng"
        cost = int(rd.get("star_cost") or 0)
        rem = rd.get("remaining_stars")
        rem_line = f" (còn {rem} ⭐)" if rem is not None else ""
        text = (
            f"🎁 YÊU CẦU ĐỔI QUÀ CHỜ TRAO\n"
            f"• Bé: {rd.get('child_name', rd.get('child_id', ''))}\n"
            f"• Quà: {icon} {title}\n"
            f"• Số sao trừ: -{cost} ⭐{rem_line}\n"
            f"• Mã: {rd_id}\n"
            f"💡 Bấm nút bên dưới hoặc gõ nhanh: /trao (không cần mã) · /huyqua"
        )
        markup = {
            "inline_keyboard": [
                [
                    {"text": "✅ Đã trao quà", "callback_data": f"rw:fulfill:{rd_id}"},
                    {"text": "↩️ Hủy & hoàn sao", "callback_data": f"rw:reject:{rd_id}"},
                ]
            ]
        }
        await self.send_message(text, reply_markup=markup)

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                enabled, token, chats = await self._get_config()
                if not enabled or not token:
                    await self._sleep_or_stop(5.0)
                    continue

                async with httpx.AsyncClient(timeout=30.0) as client:
                    resp = await client.get(
                        f"https://api.telegram.org/bot{token}/getUpdates",
                        params={"offset": self._offset, "timeout": 20},
                    )
                    if resp.status_code != 200:
                        self._consecutive_errors += 1
                        delay = min(60.0, 5.0 * (2 ** min(self._consecutive_errors - 1, 4)))
                        logger.warning(
                            "Telegram polling HTTP %s for family %s; backing off %.1fs",
                            resp.status_code,
                            self.family_id,
                            delay,
                        )
                        await self._sleep_or_stop(delay)
                        continue
                    self._consecutive_errors = 0
                    data = resp.json()
                    for upd in data.get("result", []):
                        self._offset = max(self._offset, int(upd["update_id"]) + 1)
                        await self._handle_update(upd, set(chats), client, token)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._consecutive_errors += 1
                delay = min(60.0, 5.0 * (2 ** min(self._consecutive_errors - 1, 4)))
                logger.warning(
                    "Telegram polling error for family %s: %s; backing off %.1fs",
                    self.family_id,
                    exc,
                    delay,
                )
                await self._sleep_or_stop(delay)

    async def _handle_update(
        self,
        upd: dict[str, Any],
        allowed_chats: set[str],
        client: httpx.AsyncClient,
        token: str,
    ) -> None:
        from app.services import (
            build_daily_report_text,
            decide_overtime_request,
            decide_reward_redemption,
            format_pending_redemptions_text,
            grant_bonus_minutes,
            list_pending_redemptions,
            resolve_pending_redemption_id,
            send_adult_mode_command,
            send_lock_command,
            send_standby_command,
            send_tv_message,
        )

        if "callback_query" in upd:
            cb = upd["callback_query"]
            chat_id = str(cb.get("message", {}).get("chat", {}).get("id", ""))
            if chat_id not in allowed_chats:
                return
            if not await self._is_family_active():
                await client.post(
                    f"https://api.telegram.org/bot{token}/answerCallbackQuery",
                    json={
                        "callback_query_id": cb["id"],
                        "text": "Tài khoản gia đình đã hết hạn hoặc đang tạm khóa.",
                    },
                )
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
                            decided_by_name="Telegram Bot",
                            actor_kind="bot",
                            family_id=self.family_id,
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
            elif data.startswith("rw:"):
                parts = data.split(":")
                if len(parts) == 3 and parts[1] in ("fulfill", "reject"):
                    action, rd_id = parts[1], parts[2]
                    try:
                        res = await decide_reward_redemption(
                            self.app_state,
                            rd_id,
                            action,
                            decided_by="telegram",
                            decided_by_name="Telegram Bot",
                            actor_kind="bot",
                            family_id=self.family_id,
                        )
                        answer_txt = (
                            f"Đã trao {res['reward_icon']} {res['reward_title']} cho {res['child_name']}"
                            if res["status"] == "fulfilled"
                            else f"Đã hủy & hoàn {res['refunded_stars']} ⭐ cho {res['child_name']}"
                        )
                    except Exception as exc:
                        answer_txt = f"Lỗi: {exc}"
                    await client.post(
                        f"https://api.telegram.org/bot{token}/answerCallbackQuery",
                        json={"callback_query_id": cb["id"], "text": answer_txt},
                    )
                    await self.send_message(f"🎁 {answer_txt}")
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
        if not await self._is_family_active():
            await self.send_message("⚠️ Tài khoản gia đình đã hết hạn hoặc đang tạm khóa.")
            return

        cmd, *rest = text.split(" ", 1)
        arg = rest[0].strip() if rest else ""
        cmd = cmd.split("@")[0].lower()

        if cmd in ("/help", "/huongdan"):
            await self.send_message(
                "📺 Lệnh Pipo KidTV qua Telegram:\n"
                "• /status (hoặc /trangthai) — xem trạng thái TV\n"
                "• /report (hoặc /baocao) — xem báo cáo tổng kết hôm nay\n"
                "• /duyet <mã> [phút] — duyệt xin thêm giờ\n"
                "• /tuchoi <mã> — từ chối xin thêm giờ\n"
                "• /qua — xem danh sách yêu cầu đổi quà đang chờ\n"
                "• /trao [mã|số] — xác nhận đã trao quà cho bé\n"
                "• /huyqua [mã|số] — hủy đổi quà & hoàn sao\n"
                "• /msg (hoặc /nhan) <nội dung> — gửi banner + TTS\n"
                "• /popup <nội dung> — gửi popup bắt bé bấm OK\n"
                "• /add (hoặc /them) \"Tên bé\" <phút> — cộng phút thưởng\n"
                "• /lock (hoặc /khoa) — khóa TV ngay\n"
                "• /adult (hoặc /nguoilon) — chế độ người lớn (120p)\n"
                "• /standby — tắt TV qua HDMI-CEC"
            )
        elif cmd in ("/report", "/baocao"):
            report_text = await build_daily_report_text(self.app_state.db, family_id=self.family_id)
            await self.send_message(report_text)
        elif cmd in ("/status", "/trangthai"):
            devs = self.app_state.hub.list_device_states(family_id=self.family_id)
            if len(devs) > 1:
                lines = ["📺 Trạng thái các thiết bị Pipo KidTV"]
                for d in devs:
                    icon = "📱" if d.get("device_type") in ("phone", "tablet") else "📺"
                    status_lbl = "Online" if d.get("online") else "Offline"
                    lines.append(
                        f"• {icon} {d.get('device_name')}: {status_lbl} ({d.get('mode')}) · "
                        f"Bé: {d.get('active_child_name') or '—'} · "
                        f"Còn: {int(d.get('session_remaining_sec', 0)) // 60}p"
                    )
                reply = "\n".join(lines)
            else:
                s = self.app_state.hub.snapshot_live(family_id=self.family_id)
                dev_name = str(s.get("device_name") or "FPT Play 650")
                header = (
                    f"📺 Trạng thái {dev_name}"
                    if "tv" in dev_name.lower()
                    else f"📺 Trạng thái TV {dev_name}"
                )
                reply = (
                    f"{header}\n"
                    f"• Kết nối: {'Online' if s['online'] else 'Offline'}\n"
                    f"• Chế độ: {s['mode']}\n"
                    f"• Bé: {s.get('active_child_name') or '—'}\n"
                    f"• Ứng dụng: {s.get('active_app_label') or '—'}\n"
                    f"• Còn lại: {int(s.get('session_remaining_sec', 0)) // 60} phút"
                )
            await self.send_message(reply)
        elif cmd in ("/msg", "/nhan") and arg:
            await send_tv_message(
                self.app_state,
                family_id=self.family_id,
                text=arg,
                display_type="banner",
                tts=True,
                duration_sec=20,
                sender="Bố Mẹ (Telegram)",
                actor_kind="bot",
            )
            await self.send_message(f"💬 Đã gửi banner lên TV: {arg}")
        elif cmd == "/popup" and arg:
            await send_tv_message(
                self.app_state,
                family_id=self.family_id,
                text=arg,
                display_type="popup",
                tts=True,
                duration_sec=0,
                sender="Bố Mẹ (Telegram)",
                actor_kind="bot",
            )
            await self.send_message(f"📢 Đã gửi popup bắt OK lên TV: {arg}")
        elif cmd in ("/lock", "/khoa"):
            await send_lock_command(self.app_state, family_id=self.family_id)
            await write_audit(
                self.app_state.db,
                family_id=self.family_id,
                category="control",
                action="lock",
                summary="Telegram Bot gửi lệnh khóa màn hình TV",
                actor_name="Telegram Bot",
                actor_kind="bot",
                target_type="device",
                target_id="all",
            )
            await self.send_message("🔒 Đã gửi lệnh khóa TV!")
        elif cmd in ("/adult", "/nguoilon"):
            await send_adult_mode_command(self.app_state, True, 120, family_id=self.family_id)
            await write_audit(
                self.app_state.db,
                family_id=self.family_id,
                category="control",
                action="adult_mode_on",
                summary="Telegram Bot bật chế độ Người lớn (120 phút)",
                actor_name="Telegram Bot",
                actor_kind="bot",
                target_type="device",
                target_id="all",
            )
            await self.send_message("👨‍👩‍👧 Đã bật Chế độ Người lớn (120 phút)!")
        elif cmd == "/standby":
            await send_standby_command(self.app_state, family_id=self.family_id)
            await write_audit(
                self.app_state.db,
                family_id=self.family_id,
                category="control",
                action="standby",
                summary="Telegram Bot đưa TV về chế độ chờ (HDMI-CEC)",
                actor_name="Telegram Bot",
                actor_kind="bot",
                target_type="device",
                target_id="all",
            )
            await self.send_message("⏻ Đã gửi lệnh Standby (HDMI-CEC)!")
        elif cmd in ("/approve", "/duyet"):
            parts = arg.split()
            if len(parts) == 1 and parts[0].startswith("rd_"):
                rd_id = parts[0]
                try:
                    res = await decide_reward_redemption(
                        self.app_state,
                        rd_id,
                        "fulfill",
                        decided_by="telegram",
                        decided_by_name="Telegram Bot",
                        actor_kind="bot",
                        family_id=self.family_id,
                    )
                    await self.send_message(
                        f"✅ Đã trao {res['reward_icon']} {res['reward_title']} cho {res['child_name']}!"
                    )
                except Exception as exc:
                    await self.send_message(f"❌ Không duyệt được: {exc}")
            elif len(parts) == 1 or (len(parts) == 2 and parts[1].isdigit()):
                req_id = parts[0]
                mins = int(parts[1]) if len(parts) == 2 else None
                try:
                    res = await decide_overtime_request(
                        self.app_state,
                        req_id,
                        "approve",
                        mins,
                        decided_by="telegram",
                        decided_by_name="Telegram Bot",
                        actor_kind="bot",
                        family_id=self.family_id,
                    )
                    await self.send_message(f"✅ Đã duyệt +{res['approved_minutes']} phút cho {res.get('child_name', '')}!")
                except Exception as exc:
                    await self.send_message(f"❌ Không duyệt được: {exc}")
            else:
                await self.send_message("Cú pháp: /duyet <mã_yêu_cầu> [số_phút]")
        elif cmd in ("/deny", "/tuchoi") and arg:
            req_id = arg.split()[0]
            if req_id.startswith("rd_"):
                try:
                    res = await decide_reward_redemption(
                        self.app_state,
                        req_id,
                        "reject",
                        decided_by="telegram",
                        decided_by_name="Telegram Bot",
                        actor_kind="bot",
                        family_id=self.family_id,
                    )
                    await self.send_message(
                        f"↩️ Đã hủy đổi {res['reward_title']} và hoàn {res['refunded_stars']} ⭐ cho {res['child_name']}."
                    )
                except Exception as exc:
                    await self.send_message(f"❌ Lỗi: {exc}")
            else:
                try:
                    res = await decide_overtime_request(
                        self.app_state,
                        req_id,
                        "deny",
                        None,
                        decided_by="telegram",
                        decided_by_name="Telegram Bot",
                        actor_kind="bot",
                        family_id=self.family_id,
                    )
                    await self.send_message(f"❌ Đã từ chối yêu cầu của {res.get('child_name', '')}.")
                except Exception as exc:
                    await self.send_message(f"❌ Lỗi: {exc}")
        elif cmd in ("/qua", "/quatang"):
            pending = await list_pending_redemptions(self.app_state.db, family_id=self.family_id)
            await self.send_message(format_pending_redemptions_text(pending))
        elif cmd in ("/trao", "/fulfill"):
            rd_id, err_msg = await resolve_pending_redemption_id(
                self.app_state.db, arg, family_id=self.family_id
            )
            if not rd_id:
                await self.send_message(err_msg)
                return
            try:
                res = await decide_reward_redemption(
                    self.app_state,
                    rd_id,
                    "fulfill",
                    decided_by="telegram",
                    decided_by_name="Telegram Bot",
                    actor_kind="bot",
                    family_id=self.family_id,
                )
                await self.send_message(
                    f"✅ Đã trao {res['reward_icon']} {res['reward_title']} cho {res['child_name']}!"
                )
            except Exception as exc:
                await self.send_message(f"❌ Không xác nhận được: {exc}")
        elif cmd in ("/huyqua", "/refund"):
            rd_id, err_msg = await resolve_pending_redemption_id(
                self.app_state.db, arg, family_id=self.family_id
            )
            if not rd_id:
                await self.send_message(err_msg)
                return
            try:
                res = await decide_reward_redemption(
                    self.app_state,
                    rd_id,
                    "reject",
                    decided_by="telegram",
                    decided_by_name="Telegram Bot",
                    actor_kind="bot",
                    family_id=self.family_id,
                )
                await self.send_message(
                    f"↩️ Đã hủy đổi {res['reward_title']} và hoàn {res['refunded_stars']} ⭐ cho {res['child_name']}."
                )
            except Exception as exc:
                await self.send_message(f"❌ Lỗi: {exc}")
        elif cmd in ("/add", "/them") and arg:
            try:
                toks = shlex.split(arg)
            except ValueError:
                toks = arg.split()
            if len(toks) >= 2 and toks[-1].isdigit():
                target = " ".join(toks[:-1]).strip().lower()
                mins = int(toks[-1])
                if not (1 <= mins <= 180):
                    await self.send_message("Số phút cộng thêm phải từ 1 đến 180.")
                    return
                profiles = await self.app_state.db.fetch_all(
                    "SELECT id, name FROM child_profiles WHERE family_id = ? AND archived = 0",
                    (self.family_id,),
                )
                matched = next(
                    (
                        p
                        for p in profiles
                        if p["id"].lower() == target or p["name"].strip().lower() == target
                    ),
                    None,
                )
                if not matched:
                    await self.send_message(f"Không tìm thấy hồ sơ bé '{' '.join(toks[:-1])}'.")
                    return
                await grant_bonus_minutes(
                    self.app_state, matched["id"], mins, family_id=self.family_id
                )
                await write_audit(
                    self.app_state.db,
                    family_id=self.family_id,
                    category="control",
                    action="add_minutes",
                    summary=f"Telegram Bot cộng +{mins} phút cho {matched['name']}",
                    actor_name="Telegram Bot",
                    actor_kind="bot",
                    target_type="child",
                    target_id=matched["id"],
                    meta={"minutes": mins},
                )
                await self.app_state.hub.broadcast_to_parents(
                    "config_updated", {"scope": "usage"}, family_id=self.family_id
                )
                await self.send_message(f"🎁 Đã cộng +{mins} phút cho {matched['name']}!")
            else:
                await self.send_message('Cú pháp: /them "Tên bé" <số_phút>')
