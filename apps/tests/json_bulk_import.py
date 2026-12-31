"""Ultra-Fast Bulk JSON Test Importer + BMB Formats + Smart Validator & Dry-Run Preview (Stage 4).

Design guarantees:
- Zero N+1 save loops: bulk_create inside transaction.atomic() for ReadingPassage,
  Question, Choice, MatchingPrompt, MatchingOption, and MatchingPair.
- Supports all BMB formats:
    * MCQ (single_choice / mcq: A/B/C/D, case-insensitive keys a..d -> A..D)
    * Open short-answer (open / short / open_short: string or list of accepted variants)
    * Matching pairs (matching: list of {prompt, answer} or prompts/options/correct_pairs)
    * Optional passages/reading context blocks & enable_rash toggle
- Default imported full tests to paid (`is_free=False`, `PRO_ONLY`, `SUBSCRIBERS_ONLY`)
  unless explicitly flagged `is_free=True` by staff/admin.
- Smart normalization: Uzbek apostrophes (`‘`, `’`, `` ` ``, `ʻ`, `ʼ` -> `'`), UTF-8 BOM
  stripping, case-insensitive option keys, whitespace trimming, XSS sanitization, and
  strict DoS caps (2 MiB payload, max 200 questions).
- Structured localized (`uz`/`ru`/`en`) per-question validation errors & `preview=true`
  dry-run mode that writes ZERO database rows.
"""

from __future__ import annotations

import json
import re
from typing import Any

from django.db import transaction
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.access import is_platform_admin
from apps.core.locale import resolve_lang
from apps.tests.models import (
    Choice,
    MatchingOption,
    MatchingPair,
    MatchingPrompt,
    Question,
    ReadingPassage,
    Test,
)

MAX_JSON_PAYLOAD_BYTES = 2 * 1024 * 1024  # 2 MiB DoS cap
MAX_JSON_QUESTIONS = 200
OPTION_LETTERS = ("A", "B", "C", "D", "E", "F", "G", "H")
ALLOWED_SUBJECTS = frozenset({"uzbek", "english", "chemistry", "biology", "law"})

_UZBEK_APOSTROPHE_RE = re.compile(r"[‘’`ʻʼʹ′]")
_DANGEROUS_TAG_BLOCK_RE = re.compile(
    r"<\s*(script|style|iframe|object|embed|svg|form)\b[^>]*>.*?<\s*/\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_DANGEROUS_SINGLE_TAG_RE = re.compile(
    r"<\s*/?\s*(script|style|iframe|object|embed|svg|form|input|link|meta|base)\b[^>]*>",
    re.IGNORECASE,
)
_EVENT_HANDLER_RE = re.compile(
    r"""\bon[a-z]{2,20}\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
    re.IGNORECASE,
)
_JS_PROTOCOL_RE = re.compile(r"javascript\s*:", re.IGNORECASE)

_TYPE_MAP = {
    "mcq": "mcq",
    "single": "mcq",
    "single_choice": "mcq",
    "closed": "mcq",
    "y1": "mcq",
    "open": "open",
    "short": "open",
    "open_short": "open",
    "short_answer": "open",
    "text": "open",
    "o1": "open",
    "matching": "matching",
    "matching_matrix": "matching",
    "moslashtirish": "matching",
    "y2": "matching",
}

_ERR_TEMPLATES: dict[str, dict[str, str]] = {
    "root_not_object": {
        "uz": "JSON ildiz elementi obyekt ({ ... }) bo'lishi kerak.",
        "ru": "Корневой элемент JSON должен быть объектом ({ ... }).",
        "en": "JSON root element must be an object ({ ... }).",
    },
    "invalid_json": {
        "uz": "JSON sintaksisi noto'g'ri. Qavs va vergullarni tekshiring.",
        "ru": "Некорректный синтаксис JSON. Проверьте скобки и запятые.",
        "en": "Invalid JSON syntax. Please check brackets and commas.",
    },
    "payload_too_large": {
        "uz": "JSON hajmi 2 MB dan oshmasligi kerak.",
        "ru": "Размер JSON не должен превышать 2 МБ.",
        "en": "JSON payload must not exceed 2 MB.",
    },
    "questions_empty": {
        "uz": "'questions' ro'yxatida kamida 1 ta savol bo'lishi shart.",
        "ru": "Список 'questions' должен содержать хотя бы 1 вопрос.",
        "en": "'questions' must contain at least 1 question.",
    },
    "too_many_questions": {
        "uz": "Bir testda maksimal {max} ta savol import qilinadi.",
        "ru": "В одном тесте допускается не более {max} вопросов.",
        "en": "At most {max} questions can be imported per test.",
    },
    "q_not_object": {
        "uz": "{idx}-savol: obyekt ko'rinishida bo'lishi kerak.",
        "ru": "Вопрос {idx}: должен быть JSON-объектом.",
        "en": "Question {idx}: must be a JSON object.",
    },
    "q_text_missing": {
        "uz": "{idx}-savol: savol matni ('text') bo'sh bo'lmasligi kerak.",
        "ru": "Вопрос {idx}: текст вопроса ('text') не может быть пустым.",
        "en": "Question {idx}: question text ('text') is required.",
    },
    "q_options_missing": {
        "uz": "{idx}-savol: kamida 2 ta variant ('options') bo'lishi kerak.",
        "ru": "Вопрос {idx}: требуется минимум 2 варианта ('options').",
        "en": "Question {idx}: at least 2 options are required.",
    },
    "q_correct_missing": {
        "uz": "{idx}-savol: to‘g‘ri javob ko‘rsatilmagan ({allowed}).",
        "ru": "Вопрос {idx}: правильный ответ не указан ({allowed}).",
        "en": "Question {idx}: correct answer is missing or invalid ({allowed}).",
    },
    "q_open_answer_missing": {
        "uz": "{idx}-savol: ochiq savol uchun kamida 1 ta to'g'ri javob varianti kerak.",
        "ru": "Вопрос {idx}: для открытого вопроса нужен хотя бы 1 правильный вариант ответа.",
        "en": "Question {idx}: open question requires at least 1 accepted answer.",
    },
    "q_matching_invalid": {
        "uz": "{idx}-savol: moslashtirish (matching) uchun kamida 2 ta juftlik kerak.",
        "ru": "Вопрос {idx}: для сопоставления (matching) нужно минимум 2 пары.",
        "en": "Question {idx}: matching question requires at least 2 valid pairs.",
    },
    "q_points_invalid": {
        "uz": "{idx}-savol: ball 1 dan 100 gacha butun son bo'lishi kerak.",
        "ru": "Вопрос {idx}: балл должен быть целым числом от 1 до 100.",
        "en": "Question {idx}: points must be an integer between 1 and 100.",
    },
}


def _msg(key: str, lang: str, **kwargs: Any) -> str:
    table = _ERR_TEMPLATES.get(key) or {}
    tpl = table.get(lang) or table.get("uz") or key
    return tpl.format(**kwargs) if kwargs else tpl


def normalize_uzbek_text(raw: Any, *, max_len: int = 8000) -> str:
    """Normalize Uzbek apostrophes, trim whitespace, strip BOM & dangerous HTML/XSS."""
    if raw is None:
        return ""
    text = str(raw).lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    text = _UZBEK_APOSTROPHE_RE.sub("'", text)
    text = _DANGEROUS_TAG_BLOCK_RE.sub("", text)
    text = _DANGEROUS_SINGLE_TAG_RE.sub("", text)
    text = _EVENT_HANDLER_RE.sub("", text)
    text = _JS_PROTOCOL_RE.sub("", text)
    return text.strip()[:max_len]


def _normalize_option_key(raw_key: Any) -> str:
    cleaned = str(raw_key or "").strip().rstrip(").: ").upper()
    return cleaned


def _parse_raw_payload(raw_input: Any, *, lang: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    if isinstance(raw_input, bytes):
        if len(raw_input) > MAX_JSON_PAYLOAD_BYTES:
            return None, [{"question_index": None, "field": "payload", "message": _msg("payload_too_large", lang)}]
        try:
            raw_input = raw_input.decode("utf-8-sig")
        except UnicodeDecodeError:
            return None, [{"question_index": None, "field": "payload", "message": _msg("invalid_json", lang)}]

    if isinstance(raw_input, str):
        if len(raw_input.encode("utf-8")) > MAX_JSON_PAYLOAD_BYTES:
            return None, [{"question_index": None, "field": "payload", "message": _msg("payload_too_large", lang)}]
        cleaned = raw_input.lstrip("\ufeff").strip()
        try:
            parsed = json.loads(cleaned)
        except (ValueError, TypeError):
            return None, [{"question_index": None, "field": "payload", "message": _msg("invalid_json", lang)}]
    elif isinstance(raw_input, dict):
        parsed = raw_input
    else:
        return None, [{"question_index": None, "field": "payload", "message": _msg("root_not_object", lang)}]

    if not isinstance(parsed, dict):
        return None, [{"question_index": None, "field": "payload", "message": _msg("root_not_object", lang)}]
    return parsed, []


def validate_bulk_json_test(
    raw_input: Any,
    *,
    lang: str = "uz",
) -> dict[str, Any]:
    """Validate and normalize a BMB JSON test payload WITHOUT writing anything to the DB."""
    safe_lang = lang if lang in ("uz", "ru", "en") else "uz"
    payload, parse_errors = _parse_raw_payload(raw_input, lang=safe_lang)
    if parse_errors or payload is None:
        return {
            "valid": False,
            "preview": True,
            "question_count": 0,
            "counts_by_type": {"mcq": 0, "open": 0, "matching": 0},
            "warnings": [],
            "errors": parse_errors,
            "normalized": None,
        }

    raw_questions = payload.get("questions")
    if not isinstance(raw_questions, list) or len(raw_questions) == 0:
        return {
            "valid": False,
            "preview": True,
            "question_count": 0,
            "counts_by_type": {"mcq": 0, "open": 0, "matching": 0},
            "warnings": [],
            "errors": [{"question_index": None, "field": "questions", "message": _msg("questions_empty", safe_lang)}],
            "normalized": None,
        }

    if len(raw_questions) > MAX_JSON_QUESTIONS:
        return {
            "valid": False,
            "preview": True,
            "question_count": len(raw_questions),
            "counts_by_type": {"mcq": 0, "open": 0, "matching": 0},
            "warnings": [],
            "errors": [
                {
                    "question_index": None,
                    "field": "questions",
                    "message": _msg("too_many_questions", safe_lang, max=MAX_JSON_QUESTIONS),
                }
            ],
            "normalized": None,
        }

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    counts_by_type = {"mcq": 0, "open": 0, "matching": 0}
    normalized_questions: list[dict[str, Any]] = []

    # Optional passages list
    normalized_passages: list[dict[str, Any]] = []
    raw_passages = payload.get("passages")
    if isinstance(raw_passages, list):
        for p_idx, p in enumerate(raw_passages, start=1):
            if isinstance(p, dict):
                content = normalize_uzbek_text(p.get("content") or p.get("text") or "", max_len=30000)
                if content:
                    normalized_passages.append(
                        {
                            "ref": normalize_uzbek_text(p.get("id") or p.get("ref") or f"P{p_idx}", max_len=80),
                            "title": normalize_uzbek_text(p.get("title") or f"Matn {p_idx}", max_len=255),
                            "content": content,
                        }
                    )
    elif isinstance(payload.get("passage"), str) and payload["passage"].strip():
        normalized_passages.append(
            {
                "ref": "P1",
                "title": normalize_uzbek_text(payload.get("passage_title") or "Matn 1", max_len=255),
                "content": normalize_uzbek_text(payload["passage"], max_len=30000),
            }
        )

    for idx, raw_q in enumerate(raw_questions, start=1):
        if not isinstance(raw_q, dict):
            errors.append({"question_index": idx, "field": "question", "message": _msg("q_not_object", safe_lang, idx=idx)})
            continue

        q_text = normalize_uzbek_text(raw_q.get("text") or raw_q.get("question") or "", max_len=3000)
        if not q_text:
            errors.append({"question_index": idx, "field": "text", "message": _msg("q_text_missing", safe_lang, idx=idx)})
            continue

        raw_type = str(raw_q.get("type") or raw_q.get("question_type") or "").strip().lower()
        if not raw_type:
            if raw_q.get("pairs") or raw_q.get("prompts") or raw_q.get("correct_pairs"):
                raw_type = "matching"
            elif raw_q.get("options") or raw_q.get("choices"):
                raw_type = "mcq"
            else:
                raw_type = "open"
        q_type = _TYPE_MAP.get(raw_type, "mcq")

        raw_points = raw_q.get("points", 1)
        if isinstance(raw_points, bool) or not isinstance(raw_points, int) or not (1 <= raw_points <= 100):
            errors.append({"question_index": idx, "field": "points", "message": _msg("q_points_invalid", safe_lang, idx=idx)})
            continue

        explanation = normalize_uzbek_text(raw_q.get("explanation") or "", max_len=3000)
        passage_ref = normalize_uzbek_text(raw_q.get("passage_ref") or raw_q.get("passage_id") or "", max_len=80)
        inline_passage = normalize_uzbek_text(raw_q.get("passage") or "", max_len=15000)

        if q_type == "mcq":
            raw_opts = raw_q.get("options") if raw_q.get("options") is not None else raw_q.get("choices")
            parsed_opts: list[tuple[str, str]] = []
            key_set: set[str] = set()
            if isinstance(raw_opts, dict):
                sorted_items = sorted(
                    raw_opts.items(),
                    key=lambda kv: (
                        OPTION_LETTERS.index(_normalize_option_key(kv[0]))
                        if _normalize_option_key(kv[0]) in OPTION_LETTERS
                        else 99,
                        str(kv[0]),
                    ),
                )
                for k, v in sorted_items:
                    letter = _normalize_option_key(k)
                    val = normalize_uzbek_text(v, max_len=500)
                    if letter in OPTION_LETTERS and val and letter not in key_set:
                        key_set.add(letter)
                        parsed_opts.append((letter, val))
            elif isinstance(raw_opts, list):
                for o_idx, item in enumerate(raw_opts[: len(OPTION_LETTERS)]):
                    if isinstance(item, dict):
                        letter = _normalize_option_key(item.get("key") or OPTION_LETTERS[o_idx])
                        val = normalize_uzbek_text(item.get("text") or item.get("label") or "", max_len=500)
                    else:
                        letter = OPTION_LETTERS[o_idx]
                        val = normalize_uzbek_text(item, max_len=500)
                    if val and letter not in key_set:
                        key_set.add(letter)
                        parsed_opts.append((letter, val))

            if len(parsed_opts) < 2:
                errors.append({"question_index": idx, "field": "options", "message": _msg("q_options_missing", safe_lang, idx=idx)})
                continue

            raw_correct = raw_q.get("correct")
            if raw_correct is None or raw_correct == "":
                raw_correct = raw_q.get("answer")
            if raw_correct is None or raw_correct == "":
                raw_correct = raw_q.get("correct_answer")
            correct_letter = _normalize_option_key(raw_correct)
            allowed_keys = [k for k, _ in parsed_opts]
            if not correct_letter or correct_letter not in allowed_keys:
                errors.append(
                    {
                        "question_index": idx,
                        "field": "correct",
                        "message": _msg("q_correct_missing", safe_lang, idx=idx, allowed="/".join(allowed_keys)),
                    }
                )
                continue

            counts_by_type["mcq"] += 1
            normalized_questions.append(
                {
                    "number": idx,
                    "type": "mcq",
                    "text": q_text,
                    "options": parsed_opts,
                    "correct": correct_letter,
                    "points": raw_points,
                    "explanation": explanation,
                    "passage_ref": passage_ref,
                    "passage": inline_passage,
                }
            )

        elif q_type == "open":
            raw_ans = raw_q.get("accepted_answers")
            if raw_ans is None:
                raw_ans = raw_q.get("answers")
            if raw_ans is None:
                raw_ans = raw_q.get("correct")
            if raw_ans is None:
                raw_ans = raw_q.get("answer")

            if isinstance(raw_ans, list):
                accepted = [normalize_uzbek_text(a, max_len=300) for a in raw_ans]
            elif isinstance(raw_ans, (str, int, float)) and not isinstance(raw_ans, bool):
                accepted = [normalize_uzbek_text(part, max_len=300) for part in str(raw_ans).split(";")]
            else:
                accepted = []
            accepted = [a for a in accepted if a]
            if not accepted:
                errors.append(
                    {
                        "question_index": idx,
                        "field": "correct",
                        "message": _msg("q_open_answer_missing", safe_lang, idx=idx),
                    }
                )
                continue

            counts_by_type["open"] += 1
            normalized_questions.append(
                {
                    "number": idx,
                    "type": "open",
                    "text": q_text,
                    "accepted_answers": accepted,
                    "points": raw_points,
                    "explanation": explanation,
                    "passage_ref": passage_ref,
                    "passage": inline_passage,
                }
            )

        elif q_type == "matching":
            prompts_out: list[tuple[str, str]] = []
            options_out: list[tuple[str, str]] = []
            correct_pairs: dict[str, str] = {}

            raw_pairs = raw_q.get("pairs")
            if isinstance(raw_pairs, list) and raw_pairs:
                opt_seen: dict[str, str] = {}
                for p_i, pair in enumerate(raw_pairs, start=1):
                    if not isinstance(pair, dict):
                        continue
                    p_txt = normalize_uzbek_text(pair.get("prompt") or pair.get("left") or "", max_len=500)
                    a_txt = normalize_uzbek_text(pair.get("answer") or pair.get("right") or "", max_len=500)
                    if not p_txt or not a_txt:
                        continue
                    p_key = str(p_i)
                    prompts_out.append((p_key, p_txt))
                    if a_txt not in opt_seen:
                        if len(options_out) >= len(OPTION_LETTERS):
                            break
                        o_key = OPTION_LETTERS[len(options_out)]
                        opt_seen[a_txt] = o_key
                        options_out.append((o_key, a_txt))
                    correct_pairs[p_key] = opt_seen[a_txt]
                # Optional distractor options
                for extra in (raw_q.get("extra_options") or []):
                    e_txt = normalize_uzbek_text(extra, max_len=500)
                    if e_txt and e_txt not in opt_seen and len(options_out) < len(OPTION_LETTERS):
                        o_key = OPTION_LETTERS[len(options_out)]
                        opt_seen[e_txt] = o_key
                        options_out.append((o_key, e_txt))
            else:
                raw_prompts = raw_q.get("prompts") or []
                raw_mopts = raw_q.get("options") or raw_q.get("matching_options") or []
                raw_cpairs = raw_q.get("correct_pairs") or raw_q.get("correct") or {}
                if isinstance(raw_prompts, list):
                    for p_i, pr in enumerate(raw_prompts, start=1):
                        if isinstance(pr, dict):
                            pk = str(pr.get("key") or p_i).strip()
                            pt = normalize_uzbek_text(pr.get("text") or "", max_len=500)
                        else:
                            pk = str(p_i)
                            pt = normalize_uzbek_text(pr, max_len=500)
                        if pt:
                            prompts_out.append((pk, pt))
                if isinstance(raw_mopts, dict):
                    for k, v in raw_mopts.items():
                        ok = _normalize_option_key(k)
                        ot = normalize_uzbek_text(v, max_len=500)
                        if ok and ot:
                            options_out.append((ok, ot))
                elif isinstance(raw_mopts, list):
                    for o_i, mo in enumerate(raw_mopts[: len(OPTION_LETTERS)]):
                        if isinstance(mo, dict):
                            ok = _normalize_option_key(mo.get("key") or OPTION_LETTERS[o_i])
                            ot = normalize_uzbek_text(mo.get("text") or "", max_len=500)
                        else:
                            ok = OPTION_LETTERS[o_i]
                            ot = normalize_uzbek_text(mo, max_len=500)
                        if ok and ot:
                            options_out.append((ok, ot))
                if isinstance(raw_cpairs, dict):
                    valid_pkeys = {k for k, _ in prompts_out}
                    valid_okeys = {k for k, _ in options_out}
                    for pk, pv in raw_cpairs.items():
                        pk_s = str(pk).strip()
                        pv_s = _normalize_option_key(pv)
                        if pk_s in valid_pkeys and pv_s in valid_okeys:
                            correct_pairs[pk_s] = pv_s

            if len(prompts_out) < 2 or len(options_out) < 2 or len(correct_pairs) < 2:
                errors.append(
                    {
                        "question_index": idx,
                        "field": "pairs",
                        "message": _msg("q_matching_invalid", safe_lang, idx=idx),
                    }
                )
                continue

            counts_by_type["matching"] += 1
            normalized_questions.append(
                {
                    "number": idx,
                    "type": "matching",
                    "text": q_text,
                    "prompts": prompts_out,
                    "options": options_out,
                    "correct_pairs": correct_pairs,
                    "points": raw_points,
                    "explanation": explanation,
                    "passage_ref": passage_ref,
                    "passage": inline_passage,
                }
            )

    title = normalize_uzbek_text(payload.get("title") or "BMB JSON Test", max_len=255) or "BMB JSON Test"
    subj = str(payload.get("subject") or "uzbek").strip().lower()
    if subj not in ALLOWED_SUBJECTS:
        subj = "uzbek"
    raw_dur = payload.get("duration_minutes")
    if raw_dur is None:
        raw_dur = payload.get("time_limit_minutes", 60)
    try:
        duration_minutes = max(0, min(600, int(raw_dur))) if not isinstance(raw_dur, bool) else 60
    except (TypeError, ValueError):
        duration_minutes = 60

    enable_rash = bool(payload.get("enable_rash", payload.get("enable_rasch", False)))
    requested_is_free = bool(payload.get("is_free", False))

    valid = len(errors) == 0 and len(normalized_questions) > 0
    return {
        "valid": valid,
        "preview": True,
        "title": title,
        "subject": subj,
        "duration_minutes": duration_minutes,
        "enable_rash": enable_rash,
        "is_free": requested_is_free,
        "question_count": len(normalized_questions),
        "counts_by_type": counts_by_type,
        "passage_count": len(normalized_passages),
        "warnings": warnings,
        "errors": errors,
        "normalized": {
            "title": title,
            "description": normalize_uzbek_text(payload.get("description") or "", max_len=2000),
            "subject": subj,
            "duration_minutes": duration_minutes,
            "enable_rash": enable_rash,
            "is_free": requested_is_free,
            "passages": normalized_passages,
            "questions": normalized_questions,
        }
        if valid
        else None,
    }


def bulk_import_json_test(
    raw_input: Any,
    *,
    actor: Any,
    preview: bool = False,
    lang: str = "uz",
) -> dict[str, Any]:
    """Validate and optionally commit a JSON test using zero-N+1 bulk_create inside transaction.atomic()."""
    report = validate_bulk_json_test(raw_input, lang=lang)
    if preview or not report["valid"] or report["normalized"] is None:
        return {k: v for k, v in report.items() if k != "normalized"}

    from apps.tests.mock_service import _get_or_create_mock_course

    norm = report["normalized"]
    is_staff = bool(getattr(actor, "is_superuser", False) or is_platform_admin(actor))
    # Full tests default to PAID (is_free=False) unless explicitly flagged free by staff!
    explicit_free = bool(norm["is_free"] and is_staff)

    with transaction.atomic():
        course = _get_or_create_mock_course(actor)
        test = Test.objects.create(
            title=norm["title"],
            description=norm["description"],
            course=course,
            created_by=actor,
            subject=norm["subject"],
            exam_type=Test.ExamType.NATIONAL_CERT if norm["enable_rash"] else Test.ExamType.GENERAL,
            assessment_category=(
                Test.AssessmentCategory.NATIONAL_CERT
                if norm["enable_rash"]
                else Test.AssessmentCategory.FULL_MOCK
            ),
            enable_rash=norm["enable_rash"],
            scoring_type=(
                Test.ScoringType.RASCH_DYNAMIC if norm["enable_rash"] else Test.ScoringType.STANDARD
            ),
            time_limit_minutes=norm["duration_minutes"],
            status=Test.Status.PUBLISHED,
            is_active=True,
            is_free=explicit_free,
            access_type=Test.AccessType.PUBLIC if explicit_free else Test.AccessType.PRO_ONLY,
            audience_mode=(
                Test.AudienceMode.PUBLIC_FREE
                if explicit_free
                else Test.AudienceMode.SUBSCRIBERS_ONLY
            ),
            shuffle_questions=False,
            shuffle_choices=False,
        )

        # 1. Bulk-create ReadingPassages
        passage_specs = norm["passages"]
        passage_objs = [
            ReadingPassage(
                test=test,
                title=p["title"],
                content=p["content"],
                order=p_i,
                stimulus_ref=p["ref"],
            )
            for p_i, p in enumerate(passage_specs, start=1)
        ]
        if passage_objs:
            passage_objs = ReadingPassage.objects.bulk_create(passage_objs)
        passage_by_ref = {p["ref"]: rp for p, rp in zip(passage_specs, passage_objs, strict=False)}

        # 2. Bulk-create Questions
        question_objs: list[Question] = []
        q_specs = norm["questions"]
        for q in q_specs:
            rp_obj = passage_by_ref.get(q["passage_ref"])
            cfg: dict[str, Any] = {"import_format": "bmb_json_v1", "question_kind": q["type"]}
            correct_text = ""
            if q["type"] == "mcq":
                mtype = Question.QuestionType.SINGLE_CHOICE
            elif q["type"] == "open":
                mtype = Question.QuestionType.SHORT_ANSWER
                cfg["accepted_answers"] = q["accepted_answers"]
                correct_text = "; ".join(q["accepted_answers"])[:500]
            else:
                mtype = Question.QuestionType.MATCHING_MATRIX
                cfg["partial_credit"] = True
                cfg["matching_pairs"] = q["correct_pairs"]
                correct_text = ", ".join(f"{k}-{v}" for k, v in q["correct_pairs"].items())[:500]

            question_objs.append(
                Question(
                    test=test,
                    reading_passage=rp_obj,
                    passage="" if rp_obj else q["passage"],
                    text=q["text"],
                    question_type=mtype,
                    correct_text=correct_text,
                    points=q["points"],
                    max_score=q["points"],
                    position=q["number"],
                    explanation=q["explanation"],
                    config=cfg,
                )
            )
        created_questions = Question.objects.bulk_create(question_objs)

        # 3. Bulk-create Choices, MatchingPrompts, MatchingOptions, MatchingPairs
        choices_buf: list[Choice] = []
        prompts_buf: list[MatchingPrompt] = []
        prompts_meta: list[tuple[int, str]] = []
        options_buf: list[MatchingOption] = []
        options_meta: list[tuple[int, str]] = []
        matching_specs: list[tuple[int, dict[str, str]]] = []

        for q_idx, (q_obj, q) in enumerate(zip(created_questions, q_specs, strict=False)):
            if q["type"] == "mcq":
                for c_idx, (letter, opt_text) in enumerate(q["options"]):
                    choices_buf.append(
                        Choice(
                            question=q_obj,
                            text=opt_text,
                            is_correct=(letter == q["correct"]),
                            position=c_idx,
                        )
                    )
            elif q["type"] == "matching":
                for p_i, (pk_key, p_txt) in enumerate(q["prompts"], start=1):
                    prompts_buf.append(MatchingPrompt(question=q_obj, text=p_txt, position=p_i))
                    prompts_meta.append((q_idx, pk_key))
                for o_i, (ok_key, o_txt) in enumerate(q["options"], start=1):
                    options_buf.append(MatchingOption(question=q_obj, text=o_txt, position=o_i))
                    options_meta.append((q_idx, ok_key))
                matching_specs.append((q_idx, q["correct_pairs"]))

        if choices_buf:
            Choice.objects.bulk_create(choices_buf)
        if prompts_buf or options_buf:
            created_prompts = MatchingPrompt.objects.bulk_create(prompts_buf) if prompts_buf else []
            created_options = MatchingOption.objects.bulk_create(options_buf) if options_buf else []
            prompt_map = dict(zip(prompts_meta, created_prompts, strict=False))
            option_map = dict(zip(options_meta, created_options, strict=False))
            pairs_buf: list[MatchingPair] = []
            for q_idx, cpairs in matching_specs:
                for pk_key, ok_key in cpairs.items():
                    mp = prompt_map.get((q_idx, pk_key))
                    mo = option_map.get((q_idx, ok_key))
                    if mp is not None and mo is not None:
                        pairs_buf.append(MatchingPair(prompt=mp, correct_option=mo))
            if pairs_buf:
                MatchingPair.objects.bulk_create(pairs_buf)

    return {
        "valid": True,
        "preview": False,
        "test_id": test.pk,
        "title": test.title,
        "subject": test.subject,
        "is_free": test.is_free,
        "audience_mode": test.audience_mode,
        "enable_rash": test.enable_rash,
        "question_count": len(created_questions),
        "counts_by_type": report["counts_by_type"],
        "passage_count": report["passage_count"],
        "warnings": report["warnings"],
        "errors": [],
    }


def _can_import_json(user: Any) -> bool:
    if user is None or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return False
    if getattr(user, "is_superuser", False) or is_platform_admin(user):
        return True
    return getattr(user, "role", "") in ("teacher", "admin", "center_admin")


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def bulk_json_test_import_view(request: Request) -> Response:
    """POST /api/v1/tests/import-json/[?preview=true] — Fast bulk JSON test validator & importer."""
    if not _can_import_json(request.user):
        return Response(
            {"detail": "Faqat ustozlar va administratorlar JSON test import qila oladi.", "code": "FORBIDDEN"},
            status=status.HTTP_403_FORBIDDEN,
        )

    lang = resolve_lang(request)
    q_preview = str(request.query_params.get("preview") or "").strip().lower() in ("1", "true", "yes")
    body = request.data if isinstance(request.data, dict) else {}
    b_preview = bool(body.get("preview") in (True, "1", "true", "yes"))
    preview = q_preview or b_preview

    raw_payload: Any = body.get("raw_json") if "raw_json" in body else body
    result = bulk_import_json_test(raw_payload, actor=request.user, preview=preview, lang=lang)
    if not result["valid"]:
        return Response(result, status=status.HTTP_400_BAD_REQUEST)
    return Response(result, status=status.HTTP_200_OK if preview else status.HTTP_201_CREATED)
