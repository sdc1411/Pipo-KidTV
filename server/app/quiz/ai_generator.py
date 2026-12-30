from __future__ import annotations

import json
import re
from typing import Any

from app.quiz.ai_providers import AiCallResult, AiProviderError, call_provider_json


def _extract_json_array(text: str) -> list[dict[str, Any]]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\[[\s\S]*\]", cleaned)
        if not match:
            raise ValueError("AI không trả về định dạng JSON hợp lệ.") from None
        data = json.loads(match.group(0))
    if isinstance(data, dict) and "questions" in data:
        data = data["questions"]
    if not isinstance(data, list):
        raise ValueError("AI phải trả về danh sách câu hỏi JSON.")
    return data


async def call_with_fallback(
    *,
    connections: list[dict[str, Any]],
    system_prompt: str,
    user_prompt: str,
    thinking_level_override: str | None = None,
    media_bytes: bytes | None = None,
    media_mime: str | None = None,
    temperature: float = 0.3,
    timeout: float = 60.0,
) -> tuple[AiCallResult, dict[str, Any], list[str]]:
    if not connections:
        raise ValueError(
            "Chưa có kết nối AI nào đang bật. Vui lòng thêm API Key trong mục Hệ thống."
        )

    skipped: list[str] = []
    for conn in connections:
        chosen_level = (
            thinking_level_override.strip().lower()
            if thinking_level_override is not None and thinking_level_override.strip() != ""
            else str(conn.get("thinking_level") or "").strip().lower()
        )
        try:
            res = await call_provider_json(
                provider=str(conn["provider"]),
                api_key=str(conn["api_key"]),
                model=str(conn["model"]),
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                thinking_level=chosen_level,
                media_bytes=media_bytes,
                media_mime=media_mime,
                temperature=temperature,
                timeout=timeout,
            )
            used_conn = {
                "connection_id": conn.get("id"),
                "connection_name": conn.get("name") or conn["provider"],
                "provider": conn["provider"],
                "model": res.model_used,
                "thinking_level": chosen_level,
            }
            return res, used_conn, skipped
        except AiProviderError as exc:
            skipped.append(f"{conn.get('name') or conn['provider']}: {exc}")
            if not exc.retryable and len(connections) == 1:
                raise ValueError(str(exc)) from exc
            continue
    raise ValueError("Tất cả kết nối AI đều thất bại: " + "; ".join(skipped))


async def generate_questions_with_ai(
    *,
    subject_name: str,
    grade_group: str,
    prompt_text: str,
    count: int = 5,
    tts_enabled: bool = False,
    connections: list[dict[str, Any]] | None = None,
    thinking_level_override: str | None = None,
    provider: str = "gemini",
    api_key: str = "",
    model: str = "gemini-2.5-flash",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    active_conns = connections if connections is not None else (
        [{"id": "direct", "name": provider, "provider": provider, "api_key": api_key, "model": model, "thinking_level": ""}]
        if api_key
        else []
    )
    if not active_conns:
        raise ValueError("Chưa cấu hình AI API Key trong mục Hệ thống.")

    system_instruction = (
        "Bạn là giáo viên Việt Nam soạn câu hỏi trắc nghiệm 4 đáp án A/B/C/D ngắn gọn để đọc trên màn hình TV. "
        "CHỈ trả về một mảng JSON hợp lệ (không giải thích ngoài JSON), mỗi phần tử có khóa: "
        "topic (string), prompt (string), options (mảng đúng 4 string), answer_index (int 0..3), "
        "explain (string ngắn gọn 1 câu), tts_text (string hoặc null)."
    )
    user_prompt = (
        f"Hãy tạo đúng {count} câu hỏi môn {subject_name}, trình độ {grade_group}. "
        f"Chủ đề / yêu cầu: {prompt_text}. "
        f"{'Hãy điền tts_text là từ hoặc câu tiếng Anh ngắn để phát âm.' if tts_enabled else 'Đặt tts_text là null.'}"
    )

    res, used_conn, skipped = await call_with_fallback(
        connections=active_conns,
        system_prompt=system_instruction,
        user_prompt=user_prompt,
        thinking_level_override=thinking_level_override,
        temperature=0.6,
        timeout=45.0,
    )

    raw_items = _extract_json_array(res.text)
    validated: list[dict[str, Any]] = []
    for item in raw_items:
        opts = item.get("options")
        if not isinstance(opts, list) or len(opts) < 4:
            continue
        options = [str(o).strip() if o is not None else "" for o in opts[:4]]
        # Never guess the right answer: a wrong key would teach the child something false.
        raw_idx = str(item.get("answer_index")).strip()
        if raw_idx not in ("0", "1", "2", "3") or not all(options):
            continue
        ans_idx = int(raw_idx)
        validated.append(
            {
                "topic": str(item.get("topic") or "AI tạo").strip(),
                "prompt": str(item.get("prompt") or "").strip(),
                "options": options,
                "answer_index": ans_idx,
                "explain": str(item.get("explain") or "").strip(),
                "tts_text": str(item["tts_text"]).strip() if item.get("tts_text") else None,
            }
        )
    usage = {
        **used_conn,
        "input_tokens": res.input_tokens,
        "output_tokens": res.output_tokens,
        "cost_usd": res.cost_usd,
        "cost_vnd": res.cost_vnd,
        "fallback_notes": skipped,
    }
    return [v for v in validated if v["prompt"]], usage
