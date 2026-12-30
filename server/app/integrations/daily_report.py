from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Any

from app.db.database import OWNER_FAMILY_ID
from app.licensing import compute_effective_family_status, sweep_expired_families
from app.services import build_daily_report_text, notify_parents
from app.timeutil import now_local, parse_hhmm

logger = logging.getLogger(__name__)


class DailyReportWorker:
    """Periodic background worker that sends one evening summary report per active family."""

    def __init__(self, app_state: Any) -> None:
        self.app_state = app_state
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run_loop(), name="pipo-kidtv-daily-report")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _check_once(self) -> bool:
        db = self.app_state.db
        expired_count = await sweep_expired_families(db)
        if expired_count > 0:
            bot_manager = getattr(self.app_state, "bot_manager", None)
            if bot_manager is not None:
                await bot_manager.sync_all()

        now_dt = now_local(db.settings.timezone)
        today = now_dt.strftime("%Y-%m-%d")
        today_date = date.fromisoformat(today)

        families = await db.fetch_all(
            "SELECT id, name, status, expires_at FROM families WHERE status = 'active' ORDER BY created_at ASC"
        )
        any_sent = False

        for fam in families:
            fid = str(fam["id"])
            if compute_effective_family_status(str(fam["status"]), fam["expires_at"], today) != "active":
                continue

            # 1) Daily summary report per family schedule
            enabled_raw = await db.get_family_setting(fid, "daily_report_enabled", "")
            if not enabled_raw and fid == OWNER_FAMILY_ID:
                enabled_raw = await db.get_setting("daily_report_enabled", "false")
            if enabled_raw.lower() == "true":
                time_raw = (await db.get_family_setting(fid, "daily_report_time", "")).strip()
                if not time_raw and fid == OWNER_FAMILY_ID:
                    time_raw = (await db.get_setting("daily_report_time", "21:00")).strip()
                time_raw = time_raw or "21:00"
                try:
                    target_h, target_m = divmod(parse_hhmm(time_raw), 60)
                except ValueError:
                    target_h, target_m = 21, 0

                if (now_dt.hour, now_dt.minute) >= (target_h, target_m):
                    last_sent = (await db.get_family_setting(fid, "daily_report_last_sent_date", "")).strip()
                    if not last_sent and fid == OWNER_FAMILY_ID:
                        last_sent = (await db.get_setting("daily_report_last_sent_date", "")).strip()
                    if last_sent != today:
                        # Claim today's slot before sending so transient restarts never double-send
                        await db.set_family_setting(fid, "daily_report_last_sent_date", today)
                        if fid == OWNER_FAMILY_ID:
                            await db.set_setting("daily_report_last_sent_date", today)
                        text = await build_daily_report_text(db, today, family_id=fid)
                        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
                        push_body = (
                            lines[1]
                            if len(lines) > 1
                            else "Xem báo cáo học tập & thời gian xem TV hôm nay."
                        )
                        notify_parents(
                            self.app_state,
                            text,
                            "📊 Tổng kết Pipo KidTV hôm nay",
                            push_body,
                            family_id=fid,
                        )
                        any_sent = True

            # 2) Expiry warnings (14, 7, 1 days before expiry)
            exp_raw = str(fam.get("expires_at") or "").strip()
            if exp_raw:
                try:
                    exp_str = exp_raw[:10]
                    days_left = (date.fromisoformat(exp_str) - today_date).days
                except ValueError:
                    days_left = None
                if days_left in (14, 7, 1):
                    last_warn = (await db.get_family_setting(fid, "expiry_warn_last_sent", "")).strip()
                    marker = f"{today}:{days_left}"
                    if last_warn != marker:
                        await db.set_family_setting(fid, "expiry_warn_last_sent", marker)
                        notify_parents(
                            self.app_state,
                            f"⏳ Tài khoản {fam['name']} còn {days_left} ngày sử dụng (hết hạn {exp_str}). Vui lòng liên hệ quản trị viên để gia hạn.",
                            "⏳ Pipo KidTV sắp hết hạn",
                            f"Còn {days_left} ngày sử dụng ({exp_str})",
                            family_id=fid,
                        )

        return any_sent

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self._check_once()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("DailyReportWorker error: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=45.0)
            except TimeoutError:
                pass
