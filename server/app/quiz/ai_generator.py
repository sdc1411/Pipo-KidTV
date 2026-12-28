from __future__ import annotations

import json
import re
from typing import Any

import httpx


def _extract_json_array(text: str) -> list[dict[str, Any]]:
    cleaned = text.strip()
    # Strip markdown code fences if present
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


async def generate_questions_with_ai(
    *,
    provider: str,
    api_key: str,
    model: str,
    subject_name: str,
    grade_group: str,
    prompt_text: str,
    count: int = 5,
    tts_enabled: bool = False,
) -> list[dict[str, Any]]:
    if not api_key:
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

    async with httpx.AsyncClient(timeout=30.0) as client:
        if provider.lower() == "openai":
            resp = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model or "gpt-4o-mini",
                    "temperature": 0.6,
                    "messages": [
                        {"role": "system", "content": system_instruction},
                        {"role": "user", "content": user_prompt},
                    ],
                },
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
        else:
            gem_model = model or "gemini-2.0-flash"
            resp = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{gem_model}:generateContent",
                params={"key": api_key},
                json={
                    "systemInstruction": {"parts": [{"text": system_instruction}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {
                        "temperature": 0.6,
                        "responseMimeType": "application/json",
                    },
                },
            )
            resp.raise_for_status()
            content = resp.json()["candidates"][0]["content"]["parts"][0]["text"]

    raw_items = _extract_json_array(content)
    validated: list[dict[str, Any]] = []
    for item in raw_items:
        opts = item.get("options")
        if not isinstance(opts, list) or len(opts) < 4:
            continue
        ans_idx = int(item.get("answer_index", 0))
        if not (0 <= ans_idx <= 3):
            ans_idx = 0
        validated.append(
            {
                "topic": str(item.get("topic") or "AI tạo").strip(),
                "prompt": str(item.get("prompt") or "").strip(),
                "options": [str(o).strip() for o in opts[:4]],
                "answer_index": ans_idx,
                "explain": str(item.get("explain") or "").strip(),
                "tts_text": str(item["tts_text"]).strip() if item.get("tts_text") else None,
            }
        )
    return [v for v in validated if v["prompt"]]
