"""
apps/tests/ai_analysis.py

AI Exam Result Analysis service powered by AIRouterService.

Privacy & cost guarantees:
  * Sends ONLY a compact anonymized summary JSON (never student PII, never raw
    question banks).
  * Validates output against a strict Pydantic schema:
      - 2 strengths
      - 2-3 weak topics
      - concise level explanation ("why this level")
      - 3-day study plan
      - optional practice test CTA label
  * Never hardcodes model IDs (delegates to AIRouterService / DB AIConfig).
  * Caches generated analysis per attempt/result ID.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from django.core.cache import cache
from pydantic import BaseModel, Field

from apps.essays.ai_router import AIRouterService
from apps.essays.pii import strip_pii_from_dict

logger = logging.getLogger(__name__)

ANALYSIS_CACHE_TTL = 60 * 60 * 24  # 24 hours


class ExamAnalysisSchema(BaseModel):
    strengths: list[str] = Field(min_length=1, max_length=3)
    weak_topics: list[str] = Field(min_length=1, max_length=4)
    level_explanation: str = Field(min_length=5, max_length=600)
    study_plan_3_days: list[str] = Field(min_length=1, max_length=3)
    practice_cta: str = Field(default="Tavsiya etilgan mashq testini boshlash", max_length=200)


def build_anonymized_summary(
    *,
    subject: str,
    raw_score: float,
    max_score: float,
    percentage: float,
    accuracy_pct: float | None = None,
    level: str = "",
    is_calibrated: bool = False,
    missed_topics: list[str] | None = None,
    strong_topics: list[str] | None = None,
    context_pii: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a compact zero-PII summary payload suitable for outbound LLM calls."""
    payload = {
        "subject": str(subject or "unknown"),
        "raw_score": round(float(raw_score), 2),
        "max_score": round(float(max_score), 2),
        "percentage": round(float(percentage), 2),
        "accuracy_pct": round(float(accuracy_pct if accuracy_pct is not None else percentage), 2),
        "level": str(level or ""),
        "scoring_mode": "calibrated_rasch" if is_calibrated else "Dastlabki hisob",
        "strong_topics": [str(t)[:80] for t in (strong_topics or [])[:5]],
        "missed_topics": [str(t)[:80] for t in (missed_topics or [])[:8]],
    }
    return strip_pii_from_dict(payload, context=context_pii)


def analyze_exam_result(
    *,
    cache_key_id: int | str,
    summary: dict[str, Any],
    router: AIRouterService | None = None,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Generate (or return cached) structured AI exam analysis.

    Returns a dict with ``ok: True`` and ``analysis`` on success, or
    ``ok: False`` and ``error_code`` on failure without crashing.
    """
    ck = f"ai_exam_analysis:v1:{cache_key_id}"
    if not force_refresh:
        cached = cache.get(ck)
        if isinstance(cached, dict) and cached.get("ok"):
            return {**cached, "cached": True}

    safe_summary = strip_pii_from_dict(summary)
    system_prompt = (
        "Siz GRANDEC ta'lim platformasining tajribali o'qituvchisi va tahlilchisisiz. "
        "Sizga o'quvchining anonim imtihon natijasi JSON beriladi. "
        "Faqat o'zbek tilida, qat'iy JSON formatida javob bering: "
        '{"strengths": [2 ta kuchli tomon], '
        '"weak_topics": [2-3 ta zaif mavzu], '
        '"level_explanation": "Nima uchun shu daraja chiqqani haqida qisqa tushuntirish", '
        '"study_plan_3_days": ["1-kun: ...", "2-kun: ...", "3-kun: ..."], '
        '"practice_cta": "Keyingi mashq tavsiyasi"}.'
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(safe_summary, ensure_ascii=False)},
    ]

    svc = router or AIRouterService(task_type="exam_analysis")
    res = svc.chat(
        messages=messages,
        schema=ExamAnalysisSchema,
    )

    if not res.success or res.parsed is None:
        return {
            "ok": False,
            "cached": False,
            "error_code": res.error_code or "ai_unavailable",
            "error_message": "AI tahlil vaqtincha mavjud emas. Keyinroq qayta urinib ko'ring.",
            "analysis": None,
        }

    data = res.parsed.model_dump() if hasattr(res.parsed, "model_dump") else dict(res.parsed)
    out = {
        "ok": True,
        "cached": False,
        "model_used": res.model_used,
        "fallback_used": res.fallback_used,
        "analysis": data,
    }
    cache.set(ck, out, timeout=ANALYSIS_CACHE_TTL)
    return out
