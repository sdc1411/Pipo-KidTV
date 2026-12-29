from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.services import build_daily_report_text, notify_parents
from app.timeutil import now_local, parse_hhmm

logger = logging.getLogger(__name__)


class DailyReportWorker:
    """Periodic background worker that sends one evening summary report per day."""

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
        enabled = (await db.get_setting("daily_report_enabled", "false")).lower() == "true"
        if not enabled:
            return False

        time_raw = (await db.get_setting("daily_report_time", "21:00")).strip() or "21:00"
        try:
            target_h, target_m = divmod(parse_hhmm(time_raw), 60)
        except ValueError:
            target_h, target_m = 21, 0

        now_dt = now_local(db.settings.timezone)
        today = now_dt.strftime("%Y-%m-%d")
        if (now_dt.hour, now_dt.minute) < (target_h, target_m):
            return False

        last_sent = (await db.get_setting("daily_report_last_sent_date", "")).strip()
        if last_sent == today:
            return False

        # Claim today's slot before sending so transient restarts never double-send
        await db.set_setting("daily_report_last_sent_date", today)
        text = await build_daily_report_text(db, today)
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        push_body = lines[1] if len(lines) > 1 else "Xem báo cáo học tập & thời gian xem TV hôm nay."
        notify_parents(self.app_state, text, "📊 Tổng kết Pipo KidTV hôm nay", push_body)
        return True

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
