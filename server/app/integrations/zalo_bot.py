from __future__ import annotations

import asyncio
import logging
import re
import shlex
from collections import deque
from typing import Any

import httpx

from app.audit import write_audit
from app.db.database import OWNER_FAMILY_ID

logger = logging.getLogger(__name__)

ZALO_API_BASE = "https://bot-api.zaloplatforms.com"

_CMD_PATTERN = re.compile(
    r"(?:^|\s)(/(?:help|huongdan|status|trangthai|report|baocao|msg|nhan|popup|lock|khoa|adult|nguoilon|standby|approve|duyet|deny|tuchoi|qua|quatang|trao|fulfill|huyqua|refund|add|them)(?:@\S+)?(?:\s+[\s\S]*)?)$",
    re.IGNORECASE,
)


def _extract_command_text(text: str) -> str | None:
    clean = (text or "").strip()
    if not clean:
        return None
    if clean.startswith("/"):
        return clean
    if "@" in clean:
        m = _CMD_PATTERN.search(clean)
        if m:
            return m.group(1).strip()
    return None


def _parse_chat_ids(raw: str) -> list[str]:
    return [c.strip() for c in raw.replace(";", ",").split(",") if c.strip()]


def _extract_updates(data: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(data, dict) or not data.get("ok"):
        return []
    result = data.get("result")
    if isinstance(result, list):
        return [u for u in result if isinstance(u, dict)]
    if isinstance(result, dict):
        return [result]
    return []


class ZaloBotWorker:
    """Outbound long-polling Zalo Bot Platform worker (no inbound webhook port required)."""

    def __init__(
        self,
        app_state: Any,
        api_base: str = ZALO_API_BASE,
        *,
        family_id: str = OWNER_FAMILY_ID,
    ) -> None:
        self.app_state = app_state
        self.api_base = api_base.rstrip("/")
        self.family_id = family_id
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._poll_lock = asyncio.Lock()
        self._seen_ids: deque[str] = deque(maxlen=200)
        self._consecutive_errors = 0

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(
                self._run_loop(), name=f"pipo-kidtv-zalo-{self.family_id}"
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
        enabled_raw = await db.get_family_setting(self.family_id, "zalo_enabled", "")
        if not enabled_raw and self.family_id == OWNER_FAMILY_ID:
            enabled_raw = await db.get_setting("zalo_enabled", "false")
        token = (await db.get_family_setting(self.family_id, "zalo_token", "")).strip()
        if not token and self.family_id == OWNER_FAMILY_ID:
            token = (await db.get_setting("zalo_token", "")).strip()
        chats_raw = await db.get_family_setting(self.family_id, "zalo_chat_ids", "")
        if not chats_raw and self.family_id == OWNER_FAMILY_ID:
            chats_raw = await db.get_setting("zalo_chat_ids", "")
        return enabled_raw.lower() == "true", token, _parse_chat_ids(chats_raw)

    def _endpoint(self, token: str, method: str) -> str:
        return f"{self.api_base}/bot{token}/{method}"

    async def send_message(self, text: str) -> bool:
        enabled, token, chats = await self._get_config()
        if not enabled or not token or not chats:
            return False
        ok = False
        async with httpx.AsyncClient(timeout=12.0) as client:
            for cid in chats:
                try:
                    resp = await client.post(
                        self._endpoint(token, "sendMessage"),
                        json={"chat_id": cid, "text": text},
                    )
                    if resp.status_code == 200 and resp.json().get("ok"):
                        ok = True
                except Exception as exc:
                    logger.warning("Zalo sendMessage failed for %s: %s", cid, exc)
        return ok

    async def send_test(self, token: str, chat_ids_raw: str) -> dict[str, Any]:
        clean_token = (token or "").strip()
        chats = _parse_chat_ids(chat_ids_raw)
        if not clean_token or not chats:
            return {"ok": False, "detail": "Thiếu Zalo Bot Token hoặc Chat ID."}
        sent = 0
        async with httpx.AsyncClient(timeout=12.0) as client:
            for cid in chats:
                try:
                    resp = await client.post(
                        self._endpoint(clean_token, "sendMessage"),
                        json={
                            "chat_id": cid,
                            "text": (
                                "✅ Kết nối Pipo KidTV Zalo Bot thành công!\n"
                                "Các lệnh nhanh: /status, /duyet <mã> [phút], /tuchoi <mã>, /trao <mã_quà>, /huyqua <mã_quà>, /nhan <nội dung>, /popup <nội dung>, /khoa, /them <tên bé> <phút>\n"
                                "💡 Trong nhóm chung, hãy @tag Bot trước lệnh (VD: @Bot /status)."
                            ),
                        },
                    )
                    if resp.status_code == 200 and resp.json().get("ok"):
                        sent += 1
                except Exception as exc:
                    logger.warning("Zalo test failed for %s: %s", cid, exc)
        return {
            "ok": sent > 0,
            "sent": sent,
            "total": len(chats),
            "detail": f"Đã gửi thử thành công {sent}/{len(chats)} Zalo Chat ID." if sent > 0 else "Không gửi được tin Zalo — kiểm tra lại Token & Chat ID.",
        }

    async def discover_chat_ids(self, token: str, timeout_sec: int = 25) -> dict[str, Any]:
        clean_token = (token or "").strip()
        if not clean_token:
            return {"ok": False, "chats": [], "detail": "Vui lòng nhập Zalo Bot Token trước khi lấy ID."}
        wait_s = max(1, min(int(timeout_sec), 25))
        async with self._poll_lock:
            bot_name = ""
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    me_resp = await client.post(self._endpoint(clean_token, "getMe"), json={})
                    if me_resp.status_code in (401, 403):
                        return {"ok": False, "chats": [], "detail": "Token Zalo Bot không hợp lệ hoặc bị từ chối."}
                    if me_resp.status_code == 200:
                        me_data = me_resp.json()
                        if isinstance(me_data, dict) and me_data.get("ok") is False:
                            return {
                                "ok": False,
                                "chats": [],
                                "detail": f"Token Zalo Bot không hợp lệ (error_code: {me_data.get('error_code')}).",
                            }
                        me_res = (me_data or {}).get("result") or {}
                        if isinstance(me_res, dict):
                            bot_name = str(me_res.get("account_name") or me_res.get("display_name") or me_res.get("name") or "").strip()
            except Exception as exc:
                logger.warning("Zalo getMe check skipped: %s", exc)

            bot_label = f"Token hợp lệ (Bot: {bot_name})" if bot_name else "Token hợp lệ"
            timeout_msg = (
                f"{bot_label}, nhưng chưa nhận được tin nhắn mới trong {wait_s} giây. "
                "Hãy bấm 'Lấy ID' rồi nhắn ngay 1 tin (chat riêng: 'hi', hoặc trong Nhóm chung: '@tên_bot hi') lúc nút đang hiện 'Đang dò...'!"
            )

            try:
                async with httpx.AsyncClient(timeout=wait_s + 10.0) as client:
                    resp = await client.post(
                        self._endpoint(clean_token, "getUpdates"),
                        json={"timeout": wait_s},
                    )
                    if resp.status_code == 408:
                        return {"ok": False, "chats": [], "detail": timeout_msg}
                    if resp.status_code in (401, 403):
                        return {"ok": False, "chats": [], "detail": "Token Zalo Bot không hợp lệ hoặc bị từ chối."}
                    if resp.status_code != 200:
                        return {
                            "ok": False,
                            "chats": [],
                            "detail": f"Zalo Bot API trả lỗi HTTP {resp.status_code}.",
                        }
                    data = resp.json()
            except httpx.TimeoutException:
                return {"ok": False, "chats": [], "detail": timeout_msg}
            except Exception as exc:
                logger.warning("Zalo discover_chat_ids failed: %s", exc)
                return {"ok": False, "chats": [], "detail": "Không kết nối được Zalo Bot API."}

        if not data.get("ok"):
            err_code = data.get("error_code")
            if str(err_code) == "408":
                return {"ok": False, "chats": [], "detail": timeout_msg}
            return {
                "ok": False,
                "chats": [],
                "detail": f"Không lấy được tin nhắn từ Zalo Bot (error_code: {err_code}). Kiểm tra lại Token hoặc đảm bảo Bot chưa gắn Webhook.",
            }

        found: dict[str, dict[str, str]] = {}
        for upd in _extract_updates(data):
            msg = upd.get("message") or {}
            chat = msg.get("chat") or {}
            sender = msg.get("from") or {}
            cid = str(chat.get("id") or "").strip()
            if not cid:
                continue
            raw_type = str(chat.get("chat_type") or chat.get("type") or "").upper()
            is_group = raw_type in ("GROUP", "SUPERGROUP", "CHANNEL") or (
                not raw_type and bool(chat.get("title"))
            )
            chat_type = "GROUP" if is_group else "PRIVATE"
            if not is_group:
                name = str(sender.get("display_name") or sender.get("name") or "Zalo User").strip()
            else:
                grp_title = str(chat.get("title") or chat.get("name") or "").strip()
                sender_fallback = str(sender.get("display_name") or sender.get("name") or "Group").strip()
                name = f"[Nhóm] {grp_title or sender_fallback}"
            found[cid] = {"chat_id": cid, "display_name": name, "chat_type": chat_type}

        chats = list(found.values())
        if not chats:
            return {"ok": False, "chats": [], "detail": timeout_msg}
        return {
            "ok": True,
            "chats": chats,
            "detail": f"Đã tìm thấy {len(chats)} Zalo Chat ID!",
        }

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
            f"Duyệt nhanh:\n"
            f"• /duyet {req_id} {req_min}\n"
            f"• /duyet {req_id} {custom_alt}\n"
            f"• /tuchoi {req_id}\n"
            f"💡 Trong nhóm chung nhớ @tag Bot trước lệnh (VD: @Bot /duyet {req_id} {req_min})"
        )
        await self.send_message(text)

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
            f"Xử lý nhanh:\n"
            f"• /trao (hoặc /trao {rd_id})\n"
            f"• /huyqua (hoặc /huyqua {rd_id})\n"
            f"• /qua để xem tất cả yêu cầu chờ trao\n"
            f"💡 Trong nhóm chung nhớ @tag Bot trước lệnh (VD: @Bot /trao)"
        )
        await self.send_message(text)

    async def _reply(self, client: httpx.AsyncClient, token: str, chat_id: str, text: str) -> None:
        try:
            await client.post(
                self._endpoint(token, "sendMessage"),
                json={"chat_id": chat_id, "text": text},
            )
        except Exception as exc:
            logger.warning("Zalo reply failed for %s: %s", chat_id, exc)

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                enabled, token, chats = await self._get_config()
                if not enabled or not token:
                    await self._sleep_or_stop(5.0)
                    continue

                async with self._poll_lock:
                    async with httpx.AsyncClient(timeout=35.0) as client:
                        resp = await client.post(
                            self._endpoint(token, "getUpdates"),
                            json={"timeout": 20},
                        )
                        if resp.status_code != 200:
                            self._consecutive_errors += 1
                            delay = min(60.0, 5.0 * (2 ** min(self._consecutive_errors - 1, 4)))
                            logger.warning(
                                "Zalo polling HTTP %s for family %s; backing off %.1fs",
                                resp.status_code,
                                self.family_id,
                                delay,
                            )
                            await self._sleep_or_stop(delay)
                            continue
                        self._consecutive_errors = 0
                        data = resp.json()
                        for upd in _extract_updates(data):
                            await self._handle_update(upd, set(chats), client, token)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._consecutive_errors += 1
                delay = min(60.0, 5.0 * (2 ** min(self._consecutive_errors - 1, 4)))
                logger.warning(
                    "Zalo polling error for family %s: %s; backing off %.1fs",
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

        msg = upd.get("message") or {}
        if not isinstance(msg, dict):
            return
        chat = msg.get("chat") or {}
        chat_id = str(chat.get("id") or "").strip()
        if not chat_id:
            return
        # An empty allow-list means nobody is allowed, not everybody.
        if chat_id not in allowed_chats:
            return

        msg_id = str(msg.get("message_id") or upd.get("update_id") or "").strip()
        text = str(msg.get("text") or "").strip()
        if not text:
            return
        fingerprint = f"{chat_id}:{msg_id}:{text}" if msg_id else ""
        if fingerprint and fingerprint in self._seen_ids:
            return
        if fingerprint:
            self._seen_ids.append(fingerprint)

        cmd_text = _extract_command_text(text)
        if not cmd_text:
            return
        if not await self._is_family_active():
            await self._reply(
                client, token, chat_id, "⚠️ Tài khoản gia đình đã hết hạn hoặc đang tạm khóa."
            )
            return

        sender = msg.get("from") or {}
        sender_name = str(sender.get("display_name") or sender.get("name") or "").strip()
        raw_chat_type = str(chat.get("chat_type") or chat.get("type") or "PRIVATE").upper()
        is_group = raw_chat_type not in ("", "PRIVATE")
        actor = sender_name if (is_group and sender_name) else ""
        done_label = f"{actor} đã" if actor else "Đã"
        tv_sender = f"{sender_name} (Zalo)" if (is_group and sender_name) else "Bố Mẹ (Zalo)"
        decided_by = f"zalo:{sender_name}" if (is_group and sender_name) else "zalo"
        decided_by_name = f"Zalo ({sender_name})" if (is_group and sender_name) else "Zalo Bot"

        parts_top = cmd_text.split(" ", 1)
        cmd = parts_top[0].split("@")[0].lower()
        arg = parts_top[1].strip() if len(parts_top) > 1 else ""

        if cmd in ("/help", "/huongdan"):
            await self._reply(
                client,
                token,
                chat_id,
                "📺 Lệnh Pipo KidTV qua Zalo:\n"
                "• /status — xem trạng thái TV\n"
                "• /baocao — xem báo cáo tổng kết hôm nay\n"
                "• /duyet <mã> [phút] — duyệt xin thêm giờ\n"
                "• /tuchoi <mã> — từ chối xin thêm giờ\n"
                "• /qua — xem danh sách đổi quà đang chờ\n"
                "• /trao [mã|số] — xác nhận đã trao quà\n"
                "• /huyqua [mã|số] — hủy đổi quà & hoàn sao\n"
                "• /nhan <nội dung> — gửi banner + TTS lên TV\n"
                "• /popup <nội dung> — gửi popup bắt bé bấm OK\n"
                "• /them <tên bé> <phút> — cộng thêm phút\n"
                "• /khoa — khóa TV ngay\n"
                "• /nguoilon — bật chế độ người lớn (120p)\n"
                "• /standby — tắt TV qua HDMI-CEC\n"
                "💡 Trong nhóm chung, hãy @tag Bot trước lệnh (VD: @Bot /status).",
            )
            return

        if cmd in ("/report", "/baocao"):
            report_text = await build_daily_report_text(self.app_state.db, family_id=self.family_id)
            await self._reply(client, token, chat_id, report_text)
            return

        if cmd in ("/status", "/trangthai"):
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
            await self._reply(client, token, chat_id, reply)
        elif cmd in ("/msg", "/nhan") and arg:
            await send_tv_message(
                self.app_state,
                family_id=self.family_id,
                text=arg,
                display_type="banner",
                tts=True,
                duration_sec=20,
                sender=tv_sender,
                actor_kind="bot",
            )
            await self._reply(client, token, chat_id, f"💬 {done_label} gửi banner lên TV: {arg}")
        elif cmd == "/popup" and arg:
            await send_tv_message(
                self.app_state,
                family_id=self.family_id,
                text=arg,
                display_type="popup",
                tts=True,
                duration_sec=0,
                sender=tv_sender,
                actor_kind="bot",
            )
            await self._reply(client, token, chat_id, f"📢 {done_label} gửi popup bắt OK lên TV: {arg}")
        elif cmd in ("/lock", "/khoa"):
            await send_lock_command(self.app_state, family_id=self.family_id)
            await write_audit(
                self.app_state.db,
                family_id=self.family_id,
                category="control",
                action="lock",
                summary=f"{decided_by_name} gửi lệnh khóa màn hình TV",
                actor_name=decided_by_name,
                actor_kind="bot",
                target_type="device",
                target_id="all",
            )
            await self._reply(client, token, chat_id, f"🔒 {done_label} gửi lệnh khóa TV!")
        elif cmd in ("/adult", "/nguoilon"):
            await send_adult_mode_command(self.app_state, True, 120, family_id=self.family_id)
            await write_audit(
                self.app_state.db,
                family_id=self.family_id,
                category="control",
                action="adult_mode_on",
                summary=f"{decided_by_name} bật chế độ Người lớn (120 phút)",
                actor_name=decided_by_name,
                actor_kind="bot",
                target_type="device",
                target_id="all",
            )
            await self._reply(client, token, chat_id, f"👨‍👩‍👧 {done_label} bật Chế độ Người lớn (120 phút)!")
        elif cmd == "/standby":
            await send_standby_command(self.app_state, family_id=self.family_id)
            await write_audit(
                self.app_state.db,
                family_id=self.family_id,
                category="control",
                action="standby",
                summary=f"{decided_by_name} đưa TV về chế độ chờ (HDMI-CEC)",
                actor_name=decided_by_name,
                actor_kind="bot",
                target_type="device",
                target_id="all",
            )
            await self._reply(client, token, chat_id, f"⏻ {done_label} gửi lệnh Standby (HDMI-CEC)!")
        elif cmd in ("/approve", "/duyet"):
            toks = arg.split()
            if len(toks) == 1 and toks[0].startswith("rd_"):
                rd_id = toks[0]
                try:
                    res = await decide_reward_redemption(
                        self.app_state,
                        rd_id,
                        "fulfill",
                        decided_by=decided_by,
                        decided_by_name=decided_by_name,
                        actor_kind="bot",
                        family_id=self.family_id,
                    )
                    await self._reply(
                        client,
                        token,
                        chat_id,
                        f"✅ {done_label} trao {res['reward_icon']} {res['reward_title']} cho {res['child_name']}!",
                    )
                except Exception as exc:
                    await self._reply(client, token, chat_id, f"❌ Không duyệt được: {exc}")
            elif len(toks) == 1 or (len(toks) == 2 and toks[1].isdigit()):
                req_id = toks[0]
                mins = int(toks[1]) if len(toks) == 2 else None
                try:
                    res = await decide_overtime_request(
                        self.app_state,
                        req_id,
                        "approve",
                        mins,
                        decided_by=decided_by,
                        decided_by_name=decided_by_name,
                        actor_kind="bot",
                        family_id=self.family_id,
                    )
                    await self._reply(
                        client,
                        token,
                        chat_id,
                        f"✅ {done_label} duyệt +{res['approved_minutes']} phút cho {res.get('child_name', '')}!",
                    )
                except Exception as exc:
                    await self._reply(client, token, chat_id, f"❌ Không duyệt được: {exc}")
            else:
                await self._reply(client, token, chat_id, "Cú pháp: /duyet <mã_yêu_cầu> [số_phút]")
        elif cmd in ("/deny", "/tuchoi") and arg:
            req_id = arg.split()[0]
            if req_id.startswith("rd_"):
                try:
                    res = await decide_reward_redemption(
                        self.app_state,
                        req_id,
                        "reject",
                        decided_by=decided_by,
                        decided_by_name=decided_by_name,
                        actor_kind="bot",
                        family_id=self.family_id,
                    )
                    await self._reply(
                        client,
                        token,
                        chat_id,
                        f"↩️ {done_label} hủy đổi {res['reward_title']} và hoàn {res['refunded_stars']} ⭐ cho {res['child_name']}.",
                    )
                except Exception as exc:
                    await self._reply(client, token, chat_id, f"❌ Lỗi: {exc}")
            else:
                try:
                    res = await decide_overtime_request(
                        self.app_state,
                        req_id,
                        "deny",
                        None,
                        decided_by=decided_by,
                        decided_by_name=decided_by_name,
                        actor_kind="bot",
                        family_id=self.family_id,
                    )
                    await self._reply(
                        client, token, chat_id, f"❌ {done_label} từ chối yêu cầu của {res.get('child_name', '')}."
                    )
                except Exception as exc:
                    await self._reply(client, token, chat_id, f"❌ Lỗi: {exc}")
        elif cmd in ("/qua", "/quatang"):
            pending = await list_pending_redemptions(self.app_state.db, family_id=self.family_id)
            await self._reply(client, token, chat_id, format_pending_redemptions_text(pending))
        elif cmd in ("/trao", "/fulfill"):
            rd_id, err_msg = await resolve_pending_redemption_id(
                self.app_state.db, arg, family_id=self.family_id
            )
            if not rd_id:
                await self._reply(client, token, chat_id, err_msg)
                return
            try:
                res = await decide_reward_redemption(
                    self.app_state,
                    rd_id,
                    "fulfill",
                    decided_by=decided_by,
                    decided_by_name=decided_by_name,
                    actor_kind="bot",
                    family_id=self.family_id,
                )
                await self._reply(
                    client,
                    token,
                    chat_id,
                    f"✅ {done_label} trao {res['reward_icon']} {res['reward_title']} cho {res['child_name']}!",
                )
            except Exception as exc:
                await self._reply(client, token, chat_id, f"❌ Không xác nhận được: {exc}")
        elif cmd in ("/huyqua", "/refund"):
            rd_id, err_msg = await resolve_pending_redemption_id(
                self.app_state.db, arg, family_id=self.family_id
            )
            if not rd_id:
                await self._reply(client, token, chat_id, err_msg)
                return
            try:
                res = await decide_reward_redemption(
                    self.app_state,
                    rd_id,
                    "reject",
                    decided_by=decided_by,
                    decided_by_name=decided_by_name,
                    actor_kind="bot",
                    family_id=self.family_id,
                )
                await self._reply(
                    client,
                    token,
                    chat_id,
                    f"↩️ {done_label} hủy đổi {res['reward_title']} và hoàn {res['refunded_stars']} ⭐ cho {res['child_name']}.",
                )
            except Exception as exc:
                await self._reply(client, token, chat_id, f"❌ Lỗi: {exc}")
        elif cmd in ("/add", "/them") and arg:
            try:
                toks = shlex.split(arg)
            except ValueError:
                toks = arg.split()
            if len(toks) >= 2 and toks[-1].isdigit():
                target = " ".join(toks[:-1]).strip().lower()
                mins = int(toks[-1])
                if not (1 <= mins <= 180):
                    await self._reply(client, token, chat_id, "Số phút cộng thêm phải từ 1 đến 180.")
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
                    await self._reply(client, token, chat_id, f"Không tìm thấy hồ sơ bé '{' '.join(toks[:-1])}'.")
                    return
                await grant_bonus_minutes(
                    self.app_state, matched["id"], mins, family_id=self.family_id
                )
                await write_audit(
                    self.app_state.db,
                    family_id=self.family_id,
                    category="control",
                    action="add_minutes",
                    summary=f"{decided_by_name} cộng +{mins} phút cho {matched['name']}",
                    actor_name=decided_by_name,
                    actor_kind="bot",
                    target_type="child",
                    target_id=matched["id"],
                    meta={"minutes": mins},
                )
                await self.app_state.hub.broadcast_to_parents(
                    "config_updated", {"scope": "usage"}, family_id=self.family_id
                )
                await self._reply(client, token, chat_id, f"🎁 {done_label} cộng +{mins} phút cho {matched['name']}!")
            else:
                await self._reply(client, token, chat_id, 'Cú pháp: /them "Tên bé" <số_phút>')
