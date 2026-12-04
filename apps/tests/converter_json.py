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


def _options(question, btype, qtype):
    raw_options = question.get("options") or question.get("choices")
    if len(raw_options) > MAX_OPTIONS:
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


def review_exam_json(data):
    if len(data) > MAX_PACKAGE_BYTES:
        raise StudioError("package_too_large")
    try:
        payload = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique_object, parse_constant=_reject_constant)
        validation = validate_exam_package(payload, allow_keyless=True)
    except (TypeError, ValueError, RecursionError):
        raise StudioError("invalid_exam_json") from None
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
