from __future__ import annotations

import asyncio
import hmac
import logging
from typing import Any

from app.db.database import OWNER_FAMILY_ID
from app.integrations.telegram_bot import TelegramBotWorker
from app.integrations.zalo_bot import ZaloBotWorker
from app.licensing import compute_effective_family_status
from app.timeutil import today_str

logger = logging.getLogger(__name__)


async def is_family_active(db: Any, family_id: str) -> bool:
    row = await db.fetch_one(
        "SELECT status, expires_at FROM families WHERE id = ?",
        (family_id,),
    )
    if not row:
        return False
    eff = compute_effective_family_status(
        str(row["status"]),
        row["expires_at"],
        today_str(db.settings.timezone),
    )
    return eff == "active"


async def find_duplicate_bot_token_owner(
    db: Any,
    key: str,
    plain_token: str,
    exclude_family_id: str,
) -> str | None:
    """Return another family_id already using plain_token for setting `key`, else None.

    Tokens are Fernet-encrypted with random IVs, so we decrypt each row in Python and
    compare using hmac.compare_digest rather than SQL equality.
    """
    clean = (plain_token or "").strip()
    if not clean:
        return None
    rows = await db.fetch_all(
        "SELECT family_id, value FROM family_settings WHERE key = ? AND family_id != ? AND value != ''",
        (key, exclude_family_id),
    )
    for row in rows:
        dec = db.decrypt_value(str(row["value"])).strip()
        if dec and hmac.compare_digest(dec, clean):
            return str(row["family_id"])
    return None


def _is_worker_running(worker: Any) -> bool:
    task = getattr(worker, "_task", None)
    return task is not None and not task.done()


class BotManager:
    """Manages per-family Telegram and Zalo long-polling workers."""

    def __init__(self, app_state: Any) -> None:
        self.app_state = app_state
        self.telegram_workers: dict[str, TelegramBotWorker] = {}
        self.zalo_workers: dict[str, ZaloBotWorker] = {}
        self._started = False

    def get_telegram_worker(self, family_id: str) -> Any:
        if family_id == OWNER_FAMILY_ID:
            return self.app_state.telegram
        worker = self.telegram_workers.get(family_id)
        if worker is None:
            worker = TelegramBotWorker(self.app_state, family_id=family_id)
            self.telegram_workers[family_id] = worker
        return worker

    def get_zalo_worker(self, family_id: str) -> Any:
        if family_id == OWNER_FAMILY_ID:
            return self.app_state.zalo
        worker = self.zalo_workers.get(family_id)
        if worker is None:
            worker = ZaloBotWorker(self.app_state, family_id=family_id)
            self.zalo_workers[family_id] = worker
        return worker

    def active_counts(self) -> dict[str, int]:
        tg_count = 1 if _is_worker_running(self.app_state.telegram) else 0
        tg_count += sum(1 for w in self.telegram_workers.values() if _is_worker_running(w))
        zalo_count = 1 if _is_worker_running(self.app_state.zalo) else 0
        zalo_count += sum(1 for w in self.zalo_workers.values() if _is_worker_running(w))
        return {
            "telegram": tg_count,
            "zalo": zalo_count,
            "total": tg_count + zalo_count,
        }

    async def start(self) -> None:
        self._started = True
        await self.sync_all()

    async def stop(self) -> None:
        self._started = False
        stops = []
        for owner_worker in (self.app_state.telegram, self.app_state.zalo):
            stop_fn = getattr(owner_worker, "stop", None)
            if stop_fn is not None:
                stops.append(stop_fn())
        for w in list(self.telegram_workers.values()):
            stops.append(w.stop())
        for w in list(self.zalo_workers.values()):
            stops.append(w.stop())
        if stops:
            await asyncio.gather(*stops, return_exceptions=True)
        self.telegram_workers.clear()
        self.zalo_workers.clear()

    async def _desired_bots(self) -> list[tuple[str, str]]:
        db = self.app_state.db
        today_s = today_str(db.settings.timezone)
        families = await db.fetch_all(
            """
            SELECT id, status, expires_at
            FROM families
            ORDER BY CASE WHEN id = ? THEN 0 ELSE 1 END, created_at ASC
            """,
            (OWNER_FAMILY_ID,),
        )
        desired: list[tuple[str, str]] = []
        for fam in families:
            fid = str(fam["id"])
            eff = compute_effective_family_status(
                str(fam["status"]), fam["expires_at"], today_s
            )
            if eff != "active":
                continue

            for channel in ("telegram", "zalo"):
                enabled_raw = await db.get_family_setting(fid, f"{channel}_enabled", "")
                if not enabled_raw and fid == OWNER_FAMILY_ID:
                    enabled_raw = await db.get_setting(f"{channel}_enabled", "false")
                token = (await db.get_family_setting(fid, f"{channel}_token", "")).strip()
                if not token and fid == OWNER_FAMILY_ID:
                    token = (await db.get_setting(f"{channel}_token", "")).strip()
                if enabled_raw.lower() == "true" and token:
                    desired.append((fid, channel))
        return desired

    async def sync_all(self) -> dict[str, int]:
        desired = await self._desired_bots()
        desired_set = set(desired)

        # Stop workers that are no longer desired (disabled, token cleared, suspended, expired, deleted)
        to_stop = []
        if _is_worker_running(self.app_state.telegram) and (OWNER_FAMILY_ID, "telegram") not in desired_set:
            to_stop.append(self.app_state.telegram.stop())
        if _is_worker_running(self.app_state.zalo) and (OWNER_FAMILY_ID, "zalo") not in desired_set:
            to_stop.append(self.app_state.zalo.stop())

        for fid, worker in list(self.telegram_workers.items()):
            if (fid, "telegram") not in desired_set:
                to_stop.append(worker.stop())
                self.telegram_workers.pop(fid, None)
        for fid, worker in list(self.zalo_workers.items()):
            if (fid, "zalo") not in desired_set:
                to_stop.append(worker.stop())
                self.zalo_workers.pop(fid, None)

        if to_stop:
            await asyncio.gather(*to_stop, return_exceptions=True)

        if self._started:
            max_bots = max(1, int(self.app_state.db.settings.max_active_bots))
            running_total = self.active_counts()["total"]
            for fid, channel in desired:
                worker = (
                    self.get_telegram_worker(fid)
                    if channel == "telegram"
                    else self.get_zalo_worker(fid)
                )
                if _is_worker_running(worker):
                    continue
                if running_total >= max_bots:
                    logger.warning(
                        "BotManager reached max_active_bots=%s; skipping %s bot for family %s",
                        max_bots,
                        channel,
                        fid,
                    )
                    continue
                start_fn = getattr(worker, "start", None)
                if start_fn is not None:
                    start_fn()
                    running_total += 1

        return self.active_counts()

    async def reload_family(self, family_id: str) -> None:
        await self.stop_family(family_id)
        if self._started:
            await self.sync_all()

    async def stop_family(self, family_id: str) -> None:
        stops = []
        if family_id == OWNER_FAMILY_ID:
            for w in (self.app_state.telegram, self.app_state.zalo):
                if _is_worker_running(w):
                    stop_fn = getattr(w, "stop", None)
                    if stop_fn is not None:
                        stops.append(stop_fn())
        else:
            tg = self.telegram_workers.pop(family_id, None)
            if tg is not None:
                stops.append(tg.stop())
            zl = self.zalo_workers.pop(family_id, None)
            if zl is not None:
                stops.append(zl.stop())
        if stops:
            await asyncio.gather(*stops, return_exceptions=True)

    async def send_message(
        self,
        family_id: str,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        if not await is_family_active(self.app_state.db, family_id):
            return
        tg = self.get_telegram_worker(family_id)
        zl = self.get_zalo_worker(family_id)
        tg_coro = (
            tg.send_message(text, reply_markup=reply_markup)
            if reply_markup is not None
            else tg.send_message(text)
        )
        results = await asyncio.gather(tg_coro, zl.send_message(text), return_exceptions=True)
        for res in results:
            if isinstance(res, Exception):
                logger.warning("BotManager send_message error for %s: %s", family_id, res)

    async def notify_overtime_request(self, family_id: str, req: dict[str, Any]) -> None:
        if not await is_family_active(self.app_state.db, family_id):
            return
        tg = self.get_telegram_worker(family_id)
        zl = self.get_zalo_worker(family_id)
        results = await asyncio.gather(
            tg.notify_overtime_request(req),
            zl.notify_overtime_request(req),
            return_exceptions=True,
        )
        for res in results:
            if isinstance(res, Exception):
                logger.warning("BotManager notify_overtime_request error for %s: %s", family_id, res)

    async def notify_reward_redemption(self, family_id: str, rd: dict[str, Any]) -> None:
        if not await is_family_active(self.app_state.db, family_id):
            return
        tg = self.get_telegram_worker(family_id)
        zl = self.get_zalo_worker(family_id)
        results = await asyncio.gather(
            tg.notify_reward_redemption(rd),
            zl.notify_reward_redemption(rd),
            return_exceptions=True,
        )
        for res in results:
            if isinstance(res, Exception):
                logger.warning("BotManager notify_reward_redemption error for %s: %s", family_id, res)
