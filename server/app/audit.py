from __future__ import annotations

import json
import uuid
from typing import Any

from app.security import Principal
from app.timeutil import now_iso


def actor_label(principal: Principal) -> str:
    return f"{principal.avatar_emoji} {principal.display_name}".strip() or principal.username


async def write_audit(
    db: Any,
    *,
    family_id: str,
    category: str,
    action: str,
    summary: str,
    actor_user_id: str = "",
    actor_name: str = "",
    actor_kind: str = "user",
    target_type: str = "",
    target_id: str = "",
    meta: dict[str, Any] | None = None,
    commit: bool = True,
) -> str:
    aid = f"aud_{uuid.uuid4().hex[:12]}"
    ts = now_iso(db.settings.timezone)
    meta_json = json.dumps(meta or {}, ensure_ascii=False)
    await db.conn.execute(
        """
        INSERT INTO audit_log (
            id, family_id, actor_user_id, actor_name, actor_kind,
            category, action, target_type, target_id, summary, meta_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            aid,
            family_id,
            actor_user_id,
            actor_name,
            actor_kind,
            category,
            action,
            target_type,
            target_id,
            summary,
            meta_json,
            ts,
        ),
    )
    if commit:
        await db.conn.commit()
    return aid


async def audit_from_principal(
    db: Any,
    principal: Principal,
    *,
    category: str,
    action: str,
    summary: str,
    target_type: str = "",
    target_id: str = "",
    meta: dict[str, Any] | None = None,
) -> str:
    return await write_audit(
        db,
        family_id=principal.family_id,
        category=category,
        action=action,
        summary=summary,
        actor_user_id=principal.user_id,
        actor_name=actor_label(principal),
        actor_kind="user",
        target_type=target_type,
        target_id=target_id,
        meta=meta,
        commit=True,
    )
