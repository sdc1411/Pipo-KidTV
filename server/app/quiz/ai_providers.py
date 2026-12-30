from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from typing import Any

import httpx

VND_PER_USD = 25_500
VALID_PROVIDERS = ("gemini", "openai", "claude")
ALL_THINKING_LEVELS = ("", "low", "medium", "high", "xhigh", "max")

THINKING_LABELS: dict[str, str] = {
    "": "Mặc định",
    "low": "Thấp",
    "medium": "Trung bình",
    "high": "Cao",
    "xhigh": "Rất cao",
    "max": "Tối đa",
}

PROVIDER_CATALOG: dict[str, dict[str, Any]] = {
    "gemini": {
        "id": "gemini",
        "label": "Google Gemini API",
        "default_model": "gemini-2.5-flash",
        "thinking_levels": ["", "low", "medium", "high", "xhigh"],
        "suggested_models": [
            "gemini-2.5-flash",
            "gemini-2.5-pro",
            "gemini-2.0-flash",
            "gemini-4-hydrogen",
            "gemini-4-neon",
            "gemini-3.5-flash-lite",
        ],
    },
    "openai": {
        "id": "openai",
        "label": "OpenAI API",
        "default_model": "gpt-4o-mini",
        "thinking_levels": ["", "low", "medium", "high", "xhigh"],
        "suggested_models": [
            "gpt-4o-mini",
            "gpt-4o",
            "o4-mini",
            "gpt-5-mini",
            "gpt-6-luna",
            "gpt-6.1-terra",
        ],
    },
    "claude": {
        "id": "claude",
        "label": "Anthropic Claude API",
        "default_model": "claude-sonnet-4-6",
        "thinking_levels": ["", "low", "medium", "high", "xhigh", "max"],
        "suggested_models": [
            "claude-sonnet-4-6",
            "claude-haiku-4-5",
            "claude-opus-4-6",
            "claude-sonnet-5-6",
            "claude-haiku-5-5",
            "claude-opus-5-6",
        ],
    },
}

# USD per 1M tokens: (input, output)
PRICING_PER_M: dict[str, tuple[float, float]] = {
    # Gemini
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-pro": (1.25, 10.0),
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-4-neon": (3.00, 15.0),
    "gemini-4-carbon": (4.00, 20.0),
    # OpenAI
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.0),
    "o4-mini": (1.10, 4.40),
    "gpt-5-mini": (0.25, 2.00),
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6.2-sol": (2.00, 10.0),
    "gpt-6.3-astra": (8.00, 40.0),
    # Claude
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-sonnet-4-6": (3.00, 15.0),
    "claude-opus-4-6": (5.00, 25.0),
    "claude-opus-4-7": (5.00, 25.0),
    "claude-opus-4-8": (5.00, 25.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5": (2.00, 10.0),
    "claude-sonnet-5-5": (2.00, 10.0),
    "claude-sonnet-5-6": (2.00, 10.0),
    "claude-opus-5": (5.00, 25.0),
    "claude-opus-5-5": (4.00, 20.0),
    "claude-opus-5-6": (4.00, 20.0),
}

_GEMINI_25_BUDGETS = {
    "low": 1024,
    "medium": 4096,
    "high": 8192,
    "xhigh": 16384,
    "max": 24576,
}

_SUFFIX_RE = re.compile(r"(?:-(?:20\d{2}-?\d{2}-?\d{2}|00\d|preview(?:-\d{2}-\d{2,4})?|latest))$")
_SAFE_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")


@dataclass
class AiCallResult:
    text: str
    model_used: str
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    cost_vnd: int | None


class AiProviderError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, retryable: bool = False) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


def mask_api_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "••••"
    return f"••••{k[-4:]}"


def _scrub_secret(text: str, secret: str) -> str:
    if not text:
        return ""
    return text.replace(secret, "[key]") if secret else text


def normalize_model_key(model: str | None) -> str:
    s = (model or "").strip().lower()
    if s.startswith("models/"):
        s = s[len("models/"):]
    while True:
        nxt = _SUFFIX_RE.sub("", s)
        if nxt == s:
            break
        s = nxt
    return s


def estimate_cost(model: str | None, input_tokens: int, output_tokens: int) -> tuple[float | None, int | None]:
    key = normalize_model_key(model)
    price = PRICING_PER_M.get(key)
    if not price:
        return None, None
    in_price, out_price = price
    if key == "claude-haiku-5-5" and input_tokens > 100_000:
        in_price, out_price = 0.50, 2.50
    usd = (max(0, int(input_tokens)) * in_price + max(0, int(output_tokens)) * out_price) / 1_000_000.0
    usd_rounded = round(usd, 6)
    vnd = round(usd * VND_PER_USD)
    return usd_rounded, vnd


def is_valid_thinking_level(provider: str, level: str | None) -> bool:
    val = (level or "").strip().lower()
    info = PROVIDER_CATALOG.get(provider)
    if not info:
        return False
    return val in info["thinking_levels"]


def _is_unsupported_thinking_error(status_code: int, body_text: str) -> bool:
    if status_code != 400:
        return False
    low = body_text.lower()
    return any(
        tok in low
        for tok in ("thinkingconfig", "thinkinglevel", "thinkingbudget", "thinking", "reasoning", "output_config", "effort")
    )


async def test_and_list_models(provider: str, api_key: str) -> dict[str, Any]:
    prov = (provider or "").strip().lower()
    key = (api_key or "").strip()
    if prov not in VALID_PROVIDERS:
        return {"ok": False, "status": "error", "models": [], "detail": "Nhà cung cấp AI không hợp lệ."}
    if len(key) < 8:
        return {"ok": False, "status": "invalid_key", "models": [], "detail": "API Key quá ngắn hoặc trống."}

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            if prov == "gemini":
                resp = await client.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    params={"pageSize": 200},
                    headers={"x-goog-api-key": key},
                )
            elif prov == "openai":
                resp = await client.get(
                    "https://api.openai.com/v1/models",
                    headers={"Authorization": f"Bearer {key}"},
                )
            else:
                resp = await client.get(
                    "https://api.anthropic.com/v1/models",
                    params={"limit": 100},
                    headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                )
    except httpx.TimeoutException:
        return {"ok": False, "status": "timeout", "models": [], "detail": "Kết nối kiểm tra quá thời gian chờ."}
    except Exception as exc:
        return {
            "ok": False,
            "status": "error",
            "models": [],
            "detail": _scrub_secret(f"Không kết nối được API: {exc}", key),
        }

    body_text = _scrub_secret(resp.text[:600], key)
    if resp.status_code in (401, 403) or (
        prov == "gemini"
        and resp.status_code == 400
        and ("API_KEY_INVALID" in body_text or "API key not valid" in body_text)
    ):
        return {"ok": False, "status": "invalid_key", "models": [], "detail": "API Key không hợp lệ hoặc bị từ chối."}
    if resp.status_code == 429:
        return {"ok": False, "status": "quota_exceeded", "models": [], "detail": "API Key đã chạm hạn mức (429)."}
    if resp.status_code >= 400:
        return {"ok": False, "status": "error", "models": [], "detail": f"Máy chủ AI trả lỗi HTTP {resp.status_code}."}

    try:
        data = resp.json()
    except ValueError:
        return {"ok": False, "status": "error", "models": [], "detail": "Phản hồi danh sách model không đúng JSON."}

    models: list[str] = []
    if prov == "gemini":
        for m in data.get("models") or []:
            methods = m.get("supportedGenerationMethods") or []
            if methods and "generateContent" not in methods:
                continue
            name = str(m.get("name") or "").removeprefix("models/")
            if _SAFE_MODEL_RE.fullmatch(name):
                models.append(name)
    else:
        for m in data.get("data") or []:
            name = str(m.get("id") or "")
            if _SAFE_MODEL_RE.fullmatch(name):
                models.append(name)

    deduped = sorted(dict.fromkeys(models))
    return {
        "ok": True,
        "status": "ok",
        "models": deduped,
        "detail": f"Kết nối hợp lệ ({len(deduped)} model khả dụng).",
    }


def _extract_openai_responses_text(data: dict[str, Any]) -> str:
    direct = data.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct
    chunks: list[str] = []
    for item in data.get("output") or []:
        if item.get("type") == "message":
            for part in item.get("content") or []:
                if part.get("type") == "output_text" and part.get("text"):
                    chunks.append(str(part["text"]))
    return "".join(chunks)


async def call_provider_json(
    *,
    provider: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    thinking_level: str = "",
    media_bytes: bytes | None = None,
    media_mime: str | None = None,
    temperature: float = 0.3,
    timeout: float = 60.0,
) -> AiCallResult:
    prov = (provider or "gemini").strip().lower()
    key = (api_key or "").strip()
    mdl = (model or "").strip() or PROVIDER_CATALOG.get(prov, PROVIDER_CATALOG["gemini"])["default_model"]
    level = (thinking_level or "").strip().lower()
    if not key:
        raise AiProviderError("Thiếu API Key cho kết nối AI.", status_code=401, retryable=False)

    async with httpx.AsyncClient(timeout=timeout) as client:
        if prov == "gemini":
            return await _call_gemini(
                client=client,
                api_key=key,
                model=mdl,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                thinking_level=level,
                media_bytes=media_bytes,
                media_mime=media_mime,
                temperature=temperature,
            )
        if prov == "openai":
            return await _call_openai(
                client=client,
                api_key=key,
                model=mdl,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                thinking_level=level,
                media_bytes=media_bytes,
                media_mime=media_mime,
            )
        if prov == "claude":
            return await _call_claude(
                client=client,
                api_key=key,
                model=mdl,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                thinking_level=level,
                media_bytes=media_bytes,
                media_mime=media_mime,
            )
    raise AiProviderError(f"Nhà cung cấp không hỗ trợ: {prov}", retryable=False)


async def _call_gemini(
    *,
    client: httpx.AsyncClient,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    thinking_level: str,
    media_bytes: bytes | None,
    media_mime: str | None,
    temperature: float,
) -> AiCallResult:
    parts: list[dict[str, Any]] = [{"text": user_prompt}]
    if media_bytes and media_mime:
        b64 = base64.b64encode(media_bytes).decode("ascii")
        parts.append({"inline_data": {"mime_type": media_mime, "data": b64}})

    def build_body(use_thinking: bool) -> dict[str, Any]:
        gen_cfg: dict[str, Any] = {
            "responseMimeType": "application/json",
            "maxOutputTokens": 8192,
        }
        if not use_thinking or not thinking_level:
            gen_cfg["temperature"] = temperature
        else:
            if model.lower().startswith("gemini-2.5"):
                budget = _GEMINI_25_BUDGETS.get(thinking_level, 4096)
                gen_cfg["thinkingConfig"] = {"thinkingBudget": budget}
                # Thinking tokens count towards maxOutputTokens: leave the full 8192 for the answer.
                gen_cfg["maxOutputTokens"] = 8192 + budget
            else:
                gen_cfg["thinkingConfig"] = {"thinkingLevel": thinking_level.upper()}
        return {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": gen_cfg,
        }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}

    try:
        resp = await client.post(url, headers=headers, json=build_body(use_thinking=bool(thinking_level)))
        if thinking_level and _is_unsupported_thinking_error(resp.status_code, resp.text):
            resp = await client.post(url, headers=headers, json=build_body(use_thinking=False))
    except httpx.TimeoutException as exc:
        raise AiProviderError("Gemini phản hồi quá thời gian chờ.", retryable=True) from exc
    except Exception as exc:
        raise AiProviderError(_scrub_secret(f"Lỗi mạng Gemini: {exc}", api_key), retryable=True) from exc

    if resp.status_code >= 400:
        retryable = resp.status_code in (429, 500, 502, 503, 504)
        detail = _scrub_secret(resp.text[:250], api_key)
        raise AiProviderError(f"Gemini HTTP {resp.status_code}: {detail}", status_code=resp.status_code, retryable=retryable)

    data = resp.json()
    cands = data.get("candidates") or []
    if not cands:
        raise AiProviderError("Gemini không trả về nội dung (có thể bị bộ lọc chặn).", retryable=False)
    cand_parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(str(p.get("text") or "") for p in cand_parts if not p.get("thought"))
    um = data.get("usageMetadata") or {}
    in_tok = int(um.get("promptTokenCount") or 0)
    out_tok = int(um.get("candidatesTokenCount") or 0) + int(um.get("thoughtsTokenCount") or 0)
    model_used = str(data.get("modelVersion") or model)
    cost_usd, cost_vnd = estimate_cost(model_used, in_tok, out_tok)
    return AiCallResult(text=text, model_used=model_used, input_tokens=in_tok, output_tokens=out_tok, cost_usd=cost_usd, cost_vnd=cost_vnd)


async def _call_openai(
    *,
    client: httpx.AsyncClient,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    thinking_level: str,
    media_bytes: bytes | None,
    media_mime: str | None,
) -> AiCallResult:
    content_parts: list[dict[str, Any]] = [{"type": "input_text", "text": user_prompt}]
    if media_bytes and media_mime:
        b64 = base64.b64encode(media_bytes).decode("ascii")
        if media_mime == "application/pdf":
            content_parts.append(
                {
                    "type": "input_file",
                    "filename": "exam.pdf",
                    "file_data": f"data:application/pdf;base64,{b64}",
                }
            )
        else:
            content_parts.append(
                {
                    "type": "input_image",
                    "image_url": f"data:{media_mime};base64,{b64}",
                }
            )

    def build_body(use_thinking: bool) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "store": False,
            "input": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": content_parts},
            ],
        }
        if use_thinking and thinking_level:
            body["reasoning"] = {"effort": thinking_level}
        return body

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    try:
        resp = await client.post(
            "https://api.openai.com/v1/responses",
            headers=headers,
            json=build_body(use_thinking=bool(thinking_level)),
        )
        if thinking_level and _is_unsupported_thinking_error(resp.status_code, resp.text):
            resp = await client.post(
                "https://api.openai.com/v1/responses",
                headers=headers,
                json=build_body(use_thinking=False),
            )
    except httpx.TimeoutException as exc:
        raise AiProviderError("OpenAI phản hồi quá thời gian chờ.", retryable=True) from exc
    except Exception as exc:
        raise AiProviderError(_scrub_secret(f"Lỗi mạng OpenAI: {exc}", api_key), retryable=True) from exc

    if resp.status_code >= 400:
        retryable = resp.status_code in (429, 500, 502, 503, 504)
        detail = _scrub_secret(resp.text[:250], api_key)
        raise AiProviderError(f"OpenAI HTTP {resp.status_code}: {detail}", status_code=resp.status_code, retryable=retryable)

    data = resp.json()
    text = _extract_openai_responses_text(data)
    u = data.get("usage") or {}
    in_tok = int(u.get("input_tokens") or 0)
    out_tok = int(u.get("output_tokens") or 0)
    model_used = str(data.get("model") or model)
    cost_usd, cost_vnd = estimate_cost(model_used, in_tok, out_tok)
    return AiCallResult(text=text, model_used=model_used, input_tokens=in_tok, output_tokens=out_tok, cost_usd=cost_usd, cost_vnd=cost_vnd)


async def _call_claude(
    *,
    client: httpx.AsyncClient,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    thinking_level: str,
    media_bytes: bytes | None,
    media_mime: str | None,
) -> AiCallResult:
    content_parts: list[dict[str, Any]] = []
    if media_bytes and media_mime:
        b64 = base64.b64encode(media_bytes).decode("ascii")
        if media_mime == "application/pdf":
            content_parts.append(
                {
                    "type": "document",
                    "source": {"type": "base64", "media_type": "application/pdf", "data": b64},
                }
            )
        else:
            content_parts.append(
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": media_mime, "data": b64},
                }
            )
    content_parts.append({"type": "text", "text": user_prompt})

    def build_body(use_thinking: bool) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": 8192,
            "system": system_prompt,
            "messages": [{"role": "user", "content": content_parts}],
        }
        if use_thinking and thinking_level:
            body["output_config"] = {"effort": thinking_level}
        return body

    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    try:
        resp = await client.post(
            "https://api.anthropic.com/v1/messages",
            headers=headers,
            json=build_body(use_thinking=bool(thinking_level)),
        )
        if thinking_level and _is_unsupported_thinking_error(resp.status_code, resp.text):
            resp = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                json=build_body(use_thinking=False),
            )
    except httpx.TimeoutException as exc:
        raise AiProviderError("Claude phản hồi quá thời gian chờ.", retryable=True) from exc
    except Exception as exc:
        raise AiProviderError(_scrub_secret(f"Lỗi mạng Claude: {exc}", api_key), retryable=True) from exc

    if resp.status_code >= 400:
        retryable = resp.status_code in (429, 500, 502, 503, 504)
        detail = _scrub_secret(resp.text[:250], api_key)
        raise AiProviderError(f"Claude HTTP {resp.status_code}: {detail}", status_code=resp.status_code, retryable=retryable)

    data = resp.json()
    text_parts = [str(b.get("text") or "") for b in (data.get("content") or []) if b.get("type") == "text"]
    text = "".join(text_parts)
    u = data.get("usage") or {}
    in_tok = int(u.get("input_tokens") or 0)
    out_tok = int(u.get("output_tokens") or 0)
    model_used = str(data.get("model") or model)
    cost_usd, cost_vnd = estimate_cost(model_used, in_tok, out_tok)
    return AiCallResult(text=text, model_used=model_used, input_tokens=in_tok, output_tokens=out_tok, cost_usd=cost_usd, cost_vnd=cost_vnd)


async def resolve_ai_connections(
    db: Any,
    connection_id: str | None = None,
    *,
    family_id: str | None = None,
    routing: str | None = None,
    include_pool: bool = True,
) -> list[dict[str, Any]]:
    """Return ordered list of usable AI connections (with decrypted/plain api_key for server-side call)."""
    def _decrypt(row: dict[str, Any]) -> dict[str, Any]:
        out = dict(row)
        out["is_pool"] = out.get("family_id") is None
        if hasattr(db, "decrypt_value"):
            out["api_key"] = db.decrypt_value(str(out.get("api_key") or ""))
        return out

    if connection_id and connection_id.strip():
        cid = connection_id.strip()
        if family_id:
            row = await db.fetch_one(
                "SELECT * FROM ai_connections WHERE id = ? AND (family_id = ? OR family_id IS NULL)",
                (cid, family_id),
            )
        else:
            row = await db.fetch_one("SELECT * FROM ai_connections WHERE id = ?", (cid,))
        if not row:
            raise ValueError("Không tìm thấy kết nối AI đã chọn.")
        if not include_pool and row.get("family_id") is None:
            raise ValueError("Kết nối AI thuộc pool hệ thống không khả dụng.")
        if not row["enabled"]:
            raise ValueError("Kết nối AI này đang bị tắt trong mục Hệ thống.")
        return [_decrypt(row)]

    def _build_legacy_conn(key: str, prov: str, model: str) -> dict[str, Any]:
        clean_prov = prov if prov in VALID_PROVIDERS else "gemini"
        return {
            "id": "legacy",
            "name": PROVIDER_CATALOG[clean_prov]["label"],
            "provider": clean_prov,
            "api_key": key,
            "model": model or "gemini-2.5-flash",
            "thinking_level": "",
            "priority": 1,
            "enabled": 1,
            "is_pool": False,
        }

    if family_id:
        own_rows = await db.fetch_all(
            """
            SELECT * FROM ai_connections
            WHERE enabled = 1 AND family_id = ?
            ORDER BY priority ASC, created_at ASC
            """,
            (family_id,),
        )
        pool_rows = (
            await db.fetch_all(
                """
                SELECT * FROM ai_connections
                WHERE enabled = 1 AND family_id IS NULL
                ORDER BY priority ASC, created_at ASC
                """
            )
            if include_pool
            else []
        )
        own_conns = [_decrypt(r) for r in own_rows]
        pool_conns = [_decrypt(r) for r in pool_rows]

        if not own_conns:
            legacy_key = ""
            legacy_prov = "gemini"
            legacy_model = "gemini-2.5-flash"
            if hasattr(db, "get_family_setting"):
                legacy_key = (await db.get_family_setting(family_id, "ai_api_key", "")).strip()
                if legacy_key:
                    legacy_prov = (await db.get_family_setting(family_id, "ai_provider", "gemini")).strip().lower()
                    legacy_model = (await db.get_family_setting(family_id, "ai_model", "gemini-2.5-flash")).strip() or "gemini-2.5-flash"
            if not legacy_key and family_id == "fam_owner":
                legacy_key = (await db.get_setting("ai_api_key", "")).strip()
                if legacy_key:
                    legacy_prov = (await db.get_setting("ai_provider", "gemini")).strip().lower()
                    legacy_model = (await db.get_setting("ai_model", "gemini-2.5-flash")).strip() or "gemini-2.5-flash"
            if legacy_key:
                own_conns = [_build_legacy_conn(legacy_key, legacy_prov, legacy_model)]

        eff_routing = (routing or "").strip().lower()
        if eff_routing not in ("own_first", "pool_first") and hasattr(db, "get_family_setting"):
            eff_routing = (await db.get_family_setting(family_id, "ai_routing", "own_first")).strip().lower()
        if eff_routing == "pool_first":
            return pool_conns + own_conns
        return own_conns + pool_conns

    rows = await db.fetch_all(
        "SELECT * FROM ai_connections WHERE enabled = 1 ORDER BY priority ASC, created_at ASC"
    )
    if rows:
        return [_decrypt(r) for r in rows]

    # Backward-compatibility fallback to legacy system_settings
    legacy_key = (await db.get_setting("ai_api_key", "")).strip()
    if legacy_key:
        legacy_prov = (await db.get_setting("ai_provider", "gemini")).strip().lower()
        legacy_model = (await db.get_setting("ai_model", "gemini-2.5-flash")).strip() or "gemini-2.5-flash"
        return [_build_legacy_conn(legacy_key, legacy_prov, legacy_model)]
    return []
