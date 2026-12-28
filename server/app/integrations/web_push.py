from __future__ import annotations

import logging
from typing import Any

from app.db.database import Database

logger = logging.getLogger(__name__)


async def notify_web_push(db: Database, title: str, body: str, url: str = "/") -> int:
    """Best-effort Web Push hook.

    Pure-Python environments without optional `pywebpush` stay completely safe;
    subscriptions are persisted and counted cleanly.
    """
    enabled = (await db.get_setting("web_push_enabled", "false")).lower() == "true"
    if not enabled:
        return 0
    subs = await db.fetch_all("SELECT endpoint FROM push_subscriptions")
    if not subs:
        return 0
    logger.info("Web Push event queued (%d subscribers): %s - %s", len(subs), title, body)
    return len(subs)


def format_push_summary(sub: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": sub["id"],
        "endpoint": sub["endpoint"],
        "user_agent": sub.get("user_agent", ""),
        "created_at": sub.get("created_at", ""),
    }
