"""Translate the reviewable subset of Schema 1.0 into Smart Builder blocks."""

import json

from apps.tests.models import Question
from apps.tests.package_service import MAX_PACKAGE_BYTES, TYPE_MAP, validate_exam_package
from apps.tests.studio_parser import LETTERS, SECTIONS, TF_LABELS, YN_LABELS, normalize_choices, normalize_tf
from apps.tests.studio_service import MAX_OPTIONS, StudioError, normalize_blocks

TYPES = {
    Question.QuestionType.SINGLE_CHOICE: "mcq",
    Question.QuestionType.MULTIPLE_CHOICE: "mcq",
    Question.QuestionType.TRUE_FALSE_NOT_GIVEN: "tfng",
    Question.QuestionType.MATCHING: "matching",
    Question.QuestionType.HEADING_MATCHING: "matching",
    Question.QuestionType.INLINE_GAP_FILL: "short",
    Question.QuestionType.SHORT_ANSWER: "short",
    Question.QuestionType.WRITTEN: "written",
}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("invalid JSON number")


def _unsupported(raw, *keys):
    if any(raw.get(key) for key in keys):
        raise StudioError("json_studio_layout_unsupported")


def _text(value, maximum):
    if not isinstance(value, str) or len(value) > maximum:
        raise StudioError("invalid_exam_json")
    return value


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "ha", "on")
    return bool(value)


def _options(question, btype, qtype):
    raw_options = question.get("options") or question.get("choices")
    if not isinstance(raw_options, list) or len(raw_options) > MAX_OPTIONS:
        raise StudioError("invalid_exam_json")
    options = [_text(opt.get("text") or opt.get("label") or "", 500) if isinstance(opt, dict) else _text(opt, 500)
               for opt in raw_options]
    if any(isinstance(opt, dict) and "isCorrect" in opt and type(opt["isCorrect"]) is not bool for opt in raw_options):
        raise StudioError("invalid_exam_json")
    marked = [LETTERS[i] for i, opt in enumerate(raw_options) if isinstance(opt, dict) and opt.get("isCorrect") is True]
    key = _text(question.get("answer") or question.get("correctAnswer") or "", 500)
    if btype == "tfng":
        if tuple(options) not in (tuple(TF_LABELS), tuple(YN_LABELS)):
            raise StudioError("json_studio_layout_unsupported")
        answer = options[LETTERS.index(marked[0])] if len(marked) == 1 else ""
        letter = key.strip().upper()
        explicit = options[LETTERS.index(letter)] if len(letter) == 1 and letter in LETTERS[:len(options)] else normalize_tf(key, options)
        if len(marked) > 1 or (key and (not explicit or (answer and explicit != answer))):
            raise StudioError("invalid_exam_json")
        return options, answer or explicit or ""
    letters = normalize_choices(key, len(options))
    explicit = letters.split(",") if letters else []
    if key and not explicit:
        explicit = [LETTERS[i] for i, option in enumerate(options) if option.strip().casefold() == key.strip().casefold()]
    if (key and not explicit) or (marked and explicit and set(marked) != set(explicit)):
        raise StudioError("invalid_exam_json")
    answers = marked or explicit
    if len(answers) > 1 and (btype == "matching" or qtype == Question.QuestionType.SINGLE_CHOICE):
        raise StudioError("invalid_exam_json")
    return options, ",".join(answers)


def _question_item(raw, number):
    _unsupported(raw, "audioStartSec", "imageUrl", "imagePath", "audioUrl", "blanks", "pairs", "evidenceText", "cefrLevel", "skillTags")
    qtype = TYPE_MAP.get(str(raw.get("questionType") or raw.get("type") or "MULTIPLE_CHOICE").strip().upper())
    btype = TYPES.get(qtype)
    if not btype:
        raise StudioError("json_studio_layout_unsupported")
    number = raw.get("number", raw.get("position", number))
    points = raw.get("points", 1)
    if type(number) is not int or not 1 <= number <= 999 or type(points) is not int or not 1 <= points <= 100:
        raise StudioError("invalid_exam_json")
    if raw.get("maxScore") not in (None, points):
        raise StudioError("json_studio_layout_unsupported")
    options, answer = [], ""
    if btype == "short":
        accepted = raw.get("acceptedAnswers") or ([raw["answer"]] if raw.get("answer") else [])
        if not isinstance(accepted, list) or any("|" in _text(value, 200) for value in accepted):
            raise StudioError("invalid_exam_json")
        answer = _text("|".join(accepted), 500)
    elif btype != "written":
        options, answer = _options(raw, btype, qtype)
    item = {
        "number": number, "source_number": number,
        "text": _text(raw["text"], 3000), "points": points,
        "explanation": _text(raw.get("explanation") or "", 3000),
        "options": options if btype == "mcq" else [], "answer": answer,
        "min_words": raw.get("minWords"), "max_words": raw.get("maxWords"),
    }
    return btype, options if btype in {"matching", "tfng"} else [], item


def _review_rash_manifest(payload: dict) -> dict:
    passages_by_id = {
        str(p.get("identifier") or "").strip(): str(p.get("text") or "")
        for p in (payload.get("passages") or [])
        if isinstance(p, dict) and str(p.get("identifier") or "").strip()
    }
    raw_questions = payload.get("questions") or []
    if not isinstance(raw_questions, list) or not raw_questions:
        raise StudioError("invalid_exam_json")

    blocks: list[dict] = []
    warnings: list[dict] = []
    for raw in raw_questions:
        if not isinstance(raw, dict):
            raise StudioError("invalid_exam_json")
        num = raw.get("number")
        if type(num) is not int or not 1 <= num <= 999:
            raise StudioError("invalid_exam_json")
        options = [str(opt or "")[:500] for opt in (raw.get("options") or [])][:MAX_OPTIONS]
        subparts = [str(sp or "")[:500] for sp in (raw.get("subparts") or [])]
        raw_answers = raw.get("answers") or []
        passage_id = str(raw.get("passage") or "").strip()
        passage_text = passages_by_id.get(passage_id, "")
        topic = str(raw.get("topic") or "")[:120]
        if subparts:
            btype = "multipart"
            ans_a = "|".join(str(x).strip() for x in (raw_answers[0] if len(raw_answers) > 0 else []))
            ans_b = "|".join(str(x).strip() for x in (raw_answers[1] if len(raw_answers) > 1 else []))
            q_item = {
                "number": num,
                "source_number": num,
                "source_page": int(raw.get("page") or 1),
                "text": _text(str(raw.get("text") or ""), 3000),
                "options": [],
                "subparts": subparts[:2],
                "answers": [ans_a, ans_b],
                "answer": "|".join(part for part in (ans_a, ans_b) if part),
                "points": 2,
                "explanation": _text(str(raw.get("explanation") or ""), 3000),
            }
        elif options:
            btype = "mcq"
            first_ans = raw_answers[0] if raw_answers and isinstance(raw_answers[0], list) else []
            q_item = {
                "number": num,
                "source_number": num,
                "source_page": int(raw.get("page") or 1),
                "text": _text(str(raw.get("text") or ""), 3000),
                "options": options,
                "answer": ",".join(str(x).strip().upper() for x in first_ans if str(x).strip()),
                "points": 1,
                "explanation": _text(str(raw.get("explanation") or ""), 3000),
            }
        else:
            btype = "short"
            first_ans = raw_answers[0] if raw_answers and isinstance(raw_answers[0], list) else []
            q_item = {
                "number": num,
                "source_number": num,
                "source_page": int(raw.get("page") or 1),
                "text": _text(str(raw.get("text") or ""), 3000),
                "options": [],
                "answer": "|".join(str(x).strip() for x in first_ans if str(x).strip()),
                "points": 1,
                "explanation": _text(str(raw.get("explanation") or ""), 3000),
            }

        if blocks and (
            blocks[-1]["type"] == btype
            and blocks[-1].get("stimulus_ref", "") == passage_id
            and blocks[-1].get("topic", "") == topic
            and btype != "multipart"
        ):
            blocks[-1]["questions"].append(q_item)
        else:
            blocks.append({
                "type": btype,
                "section": "GENERAL",
                "title": passage_id or "",
                "topic": topic,
                "instructions": "",
                "passage": passage_text,
                "stimulus_ref": passage_id,
                "options": [],
                "questions": [q_item],
            })

    if payload.get("mode") == "full" and str(payload.get("essay_prompt") or "").strip():
        blocks.append({
            "type": "written",
            "section": "GENERAL",
            "title": _text(str(payload.get("essay_title") or "Esse"), 255),
            "instructions": "",
            "passage": "",
            "options": [],
            "questions": [{
                "number": 45,
                "source_number": 45,
                "text": _text(str(payload.get("essay_prompt") or ""), 3000),
                "options": [],
                "answer": "",
                "points": 24,
                "explanation": "",
            }],
        })
    for issue in payload.get("editorial_issues") or []:
        warnings.append({"code": "editorial_issue", "message": str(issue)})
    return {
        "title": _text(str(payload.get("title") or "RASH Exam"), 255),
        "blocks": normalize_blocks(blocks),
        "warnings": warnings,
    }


_SIMPLE_SUBJECTS = frozenset({"uzbek", "chemistry", "biology", "law", "english"})


def _review_simple_json_test(payload: dict) -> dict:
    """Validate and convert ultra-easy JSON test schema into Smart Builder blocks."""
    raw_questions = payload.get("questions")
    if not isinstance(raw_questions, list) or not raw_questions:
        raise StudioError(
            "invalid_exam_json",
            detail="JSON ichida kamida 1 ta savoldan iborat 'questions' ro'yxati bo'lishi kerak.",
            issues=["'questions' ro'yxati bo'sh yoki noto'g'ri."],
        )

    errors: list[str] = []
    items: list[dict] = []
    for idx, q in enumerate(raw_questions, start=1):
        if not isinstance(q, dict):
            errors.append(f"{idx}-savol obyekt ko'rinishida bo'lishi kerak.")
            continue
        q_text = str(q.get("text") or "").strip()
        if not q_text:
            errors.append(f"{idx}-savolda 'text' maydoni bo'sh bo'lmasligi kerak.")
            continue
        if len(q_text) > 3000:
            errors.append(f"{idx}-savolda 'text' 3000 belgidan oshmasligi kerak.")
            continue

        raw_opts = q.get("options")
        options: list[str] = []
        allowed_letters: list[str] = []
        key_to_slot: dict[str, str] = {}
        if isinstance(raw_opts, dict):
            ordered_keys = sorted(
                raw_opts.keys(),
                key=lambda k: (LETTERS.index(str(k).strip().upper()) if str(k).strip().upper() in LETTERS else 99, str(k)),
            )
            for k in ordered_keys:
                key_u = str(k).strip().upper()
                val = str(raw_opts[k] if raw_opts[k] is not None else "").strip()
                if key_u in LETTERS[:MAX_OPTIONS] and val:
                    slot = LETTERS[len(options)]
                    allowed_letters.append(key_u)
                    key_to_slot[key_u] = slot
                    options.append(val[:500])
        elif isinstance(raw_opts, list):
            for opt in raw_opts[:MAX_OPTIONS]:
                val = str(opt.get("text") or opt.get("label") or "" if isinstance(opt, dict) else (opt or "")).strip()
                if val:
                    slot = LETTERS[len(options)]
                    allowed_letters.append(slot)
                    key_to_slot[slot] = slot
                    options.append(val[:500])
        else:
            errors.append(f"{idx}-savolda 'options' {{A, B, C, D}} yoki ro'yxat bo'lishi kerak.")
            continue

        if len(options) < 2:
            errors.append(f"{idx}-savolda kamida 2 ta bo'sh bo'lmagan variant bo'lishi kerak.")
            continue

        raw_correct_val = q.get("correct")
        if raw_correct_val is None or raw_correct_val == "":
            raw_correct_val = q.get("answer")
        if raw_correct_val is None or raw_correct_val == "":
            raw_correct_val = q.get("correct_answer")
        raw_correct = raw_correct_val.strip().strip(".)").upper() if isinstance(raw_correct_val, str) else ""
        expected_str = "/".join(allowed_letters)
        if not raw_correct or raw_correct not in key_to_slot:
            errors.append(f"{idx}-savolda 'correct' maydoni {expected_str} bo'lishi kerak.")
            continue
        mapped_correct = key_to_slot[raw_correct]

        raw_points = q.get("points", 1)
        if type(raw_points) is not int or not 1 <= raw_points <= 100:
            errors.append(f"{idx}-savolda 'points' 1 dan 100 gacha butun son bo'lishi kerak.")
            continue

        explanation = str(q.get("explanation") or "").strip()[:3000]
        num = q.get("number")
        if type(num) is not int or not 1 <= num <= 999:
            num = idx
        items.append({
            "number": num,
            "source_number": num,
            "text": q_text,
            "points": raw_points,
            "explanation": explanation,
            "options": options,
            "answer": mapped_correct,
        })

    if errors:
        raise StudioError("invalid_exam_json", detail=errors[0], issues=errors[:20])

    title = str(payload.get("title") or "").strip()[:255] or "JSON Test"
    subj_raw = str(payload.get("subject") or "uzbek").strip().lower()
    subject = subj_raw if subj_raw in _SIMPLE_SUBJECTS else "uzbek"
    raw_duration = payload.get("duration_minutes")
    if raw_duration is None or raw_duration == "":
        raw_duration = payload.get("time_limit_minutes")
    try:
        duration_minutes = max(0, min(600, int(raw_duration))) if raw_duration is not None and raw_duration != "" and not isinstance(raw_duration, bool) else 30
    except (TypeError, ValueError):
        duration_minutes = 30
    enable_rash = _as_bool(payload.get("enable_rash", False))

    blocks = [{
        "type": "mcq",
        "section": "GENERAL",
        "title": "",
        "instructions": "",
        "passage": str(payload.get("passage") or "").strip()[:30000],
        "options": [],
        "questions": items,
    }]
    return {
        "title": title,
        "subject": subject,
        "duration_minutes": duration_minutes,
        "enable_rash": enable_rash,
        "blocks": normalize_blocks(blocks),
        "warnings": [],
    }


def review_exam_json(data):
    if len(data) > MAX_PACKAGE_BYTES:
        raise StudioError("package_too_large")
    try:
        payload = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique_object, parse_constant=_reject_constant)
        if isinstance(payload, dict) and payload.get("schema_version") == "rash-manifest-1.0":
            return _review_rash_manifest(payload)
        if isinstance(payload, dict) and "questions" in payload and "sections" not in payload:
            return _review_simple_json_test(payload)
        validation = validate_exam_package(payload, allow_keyless=True)
    except StudioError:
        raise
    except (TypeError, ValueError, RecursionError):
        raise StudioError("invalid_exam_json", detail="JSON formati noto'g'ri. Qavs va vergullarni tekshiring.") from None
    if not validation["valid"]:
        raise StudioError("invalid_exam_json", issues=validation["errors"])

    blocks = []
    sequence = 0
    for section in payload["sections"]:
        code = str(section.get("code") or "GENERAL").upper().strip()
        if code not in {*SECTIONS, "WRITING"} or code == "LISTENING":
            raise StudioError("json_studio_layout_unsupported")
        _unsupported(section, "audioUrl", "audio_url")
        for part in section["parts"]:
            _unsupported(part, "audioUrl", "audio_url", "audioPlayLimit", "transcript")
            for group in part["groups"]:
                _unsupported(group, "imageUrl", "imagePath", "eachOptionOnce", "optionsLabel")
                if group.get("contentLayout") not in (None, "", "passage", "matching"):
                    raise StudioError("json_studio_layout_unsupported")
                passage = group.get("passage") or {}
                if not isinstance(passage, dict):
                    raise StudioError("invalid_exam_json")
                _unsupported(passage, "imageUrl", "imagePath")
                if not passage.get("content") and (passage.get("stimulusRef") or group.get("stimulusRef")):
                    raise StudioError("json_studio_layout_unsupported")
                instructions = "\n\n".join(_text(field, 3000) for field in (
                    part.get("instructions"), group.get("instructions"), group.get("answerRule") or group.get("answer_rule"),
                ) if field)
                block = None
                for question in group["questions"]:
                    sequence += 1
                    btype, options, item = _question_item(question, sequence)
                    if code == "WRITING" and btype != "written":
                        raise StudioError("json_studio_layout_unsupported")
                    if block is None or (block["type"], block["options"]) != (btype, options):
                        block = {
                            "type": btype, "section": code if code != "WRITING" else "GENERAL",
                            "title": _text(group.get("title") or passage.get("title") or part.get("title") or "", 255),
                            "instructions": _text(instructions, 3000),
                            "passage": _text(passage.get("content") or "", 30000),
                            "options": options, "questions": [],
                        }
                        blocks.append(block)
                    block["questions"].append(item)
    return {"title": _text(payload["title"], 255), "blocks": normalize_blocks(blocks), "warnings": validation["warnings"]}
