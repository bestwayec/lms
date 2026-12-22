"""Teacher Studio — Smart Paste / Quick Import parser.

Turns text a teacher pastes (a passage, numbered questions, an answer key)
into editor *blocks*. One block = one question group of a single type:

    mcq       numbered questions, each with its own ``A) B) C)`` options
    tfng      True/False/Not Given (or Yes/No/Not Given) statements
    matching  numbered prompts sharing one ``A) B) C)`` option list
    gap       a text with inline gaps ``[1:answer]`` (``[1:bee|bees]`` = alternatives)
    short     numbered questions answered with a word or number
    written   an extended written response (essay task), graded through Essay Studio

The parser is pure (no database access) so the editor can call it on every
paste and the tests can pin its behaviour. It never guesses an answer: a
question without a marked answer (``*B)``), a key entry (``1: B``) or a gap
answer stays unanswered and publish validation reports it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
# Option letters as Russian/Uzbek-Cyrillic tests write them (А Б В Г Д Е Ж) and
# Cyrillic glyphs typed in place of Latin look-alikes (А В С Е). Mapping is
# by *position*: the letter must be the next expected option.
CYR_ORDER = "АБВГДЕЖ"
CYR_LOOKALIKE = {"А": "A", "В": "B", "С": "C", "Е": "E"}
# Every apostrophe Uzbek Latin uses for o‘ / g‘ / tutuq belgisi.
APOS = "['’‘ʻʼ`´′ʹ]"
MAX_TEXT_CHARS = 60_000

BLOCK_TYPES = ("mcq", "tfng", "matching", "gap", "short", "written", "multipart")
SECTIONS = ("GENERAL", "READING", "LISTENING")

TF_LABELS = ["TRUE", "FALSE", "NOT GIVEN"]
YN_LABELS = ["YES", "NO", "NOT GIVEN"]

QUESTION_RE = re.compile(
    r"^\s*(?:Q(?:uestion)?\s*|#|№\s*|(?:Savol|Савол)\s+)?(\d{1,3})"
    r"(?:\s*[-–]?\s*(?:savol|topshiriq|савол|топшириқ|вопрос|задание)\s*[.):\-–]?"
    r"|(?<=#\d)\s*[.):]?|(?<=#\d\d)\s*[.):]?|(?<=#\d\d\d)\s*[.):]?"
    r"|(?<=№\d)\s*[.):]?|(?<=№\d\d)\s*[.):]?|(?<=№\d\d\d)\s*[.):]?"
    r"|\s*[.)])\s+(\S.*)$",
    re.IGNORECASE,
)
# A line made only of "number-letter" answer pairs ("1-B", "1-B 2-C 3-A", "4) A,C").
KEY_ONLY_RE = re.compile(
    r"^\s*(?:\d{1,3}\s*[-–—.)]\s*[A-Ha-hА-Жа-ж](?:\s*,\s*[A-Ha-hА-Жа-ж])*\s*[,;]?\s*)+$"
)
KEY_NUMBERS_RE = re.compile(r"^\s*\d{1,3}(?:\s+\d{1,3})+\s*$")
OPTION_RE = re.compile(
    r"^\s*([*+])?\s*[\(\[]?([A-Ha-hА-Жа-жСс])\s*[.):\]]\s+(.+?)\s*([*])?\s*$"
)
INLINE_OPTION_RE = re.compile(r"(?:^|\s)([*+])?[\(\[]?([A-Ha-hА-Жа-жСс])[.)\]]\s+")
INLINE_KEY_TAG_RE = re.compile(
    r"(?:\s*(?:\[\s*(?:to" + APOS + r"?g" + APOS + r"?ri|correct|тўғри|верно|✓|✔|\+)\s*\]"
    r"|\(\s*(?:to" + APOS + r"?g" + APOS + r"?ri|correct|тўғри|верно|✓|✔|\+)\s*\)|[✓✔]))+\s*$",
    re.IGNORECASE,
)
GAP_RE = re.compile(r"\[(\d{1,3})(?:\s*:\s*([^\]]*))?\]")
KEY_HEADER_RE = re.compile(
    r"^\s*(?:answer\s*keys?|answers?|keys?|javoblar|javob\s*kaliti|kalitlar|kalit|"
    r"to" + APOS + r"?g" + APOS + r"?ri\s+javoblar|жавоблар|жавоб\s*калити|калитлар|калит|"
    r"тўғри\s+жавоблар|ответы|ключи?|ключ\s+ответов)\s*[:\-–—]?\s*(.*)$",
    re.IGNORECASE,
)
SINGLE_ANSWER_RE = re.compile(
    r"^\s*(?:answer|ans|javob|kalit|to" + APOS + r"?g" + APOS + r"?ri\s+javob|жавоб|калит|тўғри\s+жавоб|"
    r"правильный\s+ответ|ответ|correct(?:\s+answer)?)(?:\s*[:=\-–]\s*|\s+)(?:(?:Q\s*)?\d{1,3}\s*[:.\-–]\s*)?"
    r"(\S.*)$",
    re.IGNORECASE,
)
# "1: A, 2: bees" / "3=C"  (colon/equals: never a question line)
KEY_LINE_RE = re.compile(r"^\s*\d{1,3}\s*[:=]\s*\S")
KEY_PAIR_RE = re.compile(
    r"(\d{1,3})\s*[:=.)\-–]\s*(.+?)(?=\s*[,;]\s*\d{1,3}\s*[:=.)\-–]|\s+\d{1,3}\s*[:=.)\-–]\s*\S|\s*[,;]?\s*$)"
)
TFNG_RE = re.compile(
    r"\b(TRUE\s*/?\s*,?\s*FALSE\s*/?\s*,?\s*(?:OR\s+)?NOT\s+GIVEN|T\s*/\s*F\s*/\s*NG)\b", re.IGNORECASE
)
YNNG_RE = re.compile(r"\b(YES\s*/?\s*,?\s*NO\s*/?\s*,?\s*(?:OR\s+)?NOT\s+GIVEN|Y\s*/\s*N\s*/\s*NG)\b", re.IGNORECASE)
HEADING_RE = re.compile(
    r"^\s*(?:#+\s*)?(questions?\s+\d{1,3}\s*(?:[-–—]|to)\s*\d{1,3}|part\s+\d+|section\s+\d+|"
    r"(?:reading\s+)?passage(?:\s+\d+)?|reading(?:\s+part)?(?:\s+\d+)?|listening(?:\s+part)?(?:\s+\d+)?|"
    r"matn|text)\b\s*[:.]?\s*(.*)$",
    re.IGNORECASE,
)
_EXPLICIT_QUESTION_PREFIX_RE = re.compile(
    r"^\s*(?:Q(?:uestion)?\s*\d|#|№\s*\d|(?:Savol|Савол)\s+\d|\d{1,3}\s*[-–]?\s*(?:savol|topshiriq|савол|топшириқ|вопрос|задание)\b)",
    re.IGNORECASE,
)
SUBPART_RE = re.compile(r"^\s*([abаб])\s*[.)\]]\s+(.+?)\s*$")
RANGE_HEADING_RE = re.compile(
    r"^\s*(?:topshiriqlar|savollar|топшириқлар|саволлар)?\s*[\(\[]?\d{1,3}\s*[-–—]\s*\d{1,3}[\)\]]?\s*[-–—]?\s*(?:savol|topshiriq|савол|топшириқ|va\s+javob)",
    re.IGNORECASE,
)
UZ_PASSAGE_HEADING_RE = re.compile(
    r"^\s*(?:\d+\s*[-–.]?\s*(?:matn|матн)|(?:ilmiy(?:-ommabop)?|badiiy|adabiy)\s+matn|g"
    + APOS
    + r"?azal|и?лмий\s+матн|бадиий\s+матн|ғазал)\b[:.\-–—]?\s*(.*)$",
    re.IGNORECASE,
)
ESSAY_HEADING_RE = re.compile(
    r"^\s*(?:45\s*[.)]?\s*)?(?:esse|yozma\s+ish|essay|эссе|ёзма\s+иш)\s*[:\-–—]?\s*(.*)$",
    re.IGNORECASE,
)
INSTRUCTION_RE = re.compile(
    r"^\s*(choose|write|match|complete|read|listen|answer|label|look|decide|do the following|"
    r"which|tanlang|javob|moslang|to" + APOS + r"?ldiring|o" + APOS + r"?qing|tinglang|выберите|ответьте|заполните|прочитайте)\b",
    re.IGNORECASE,
)


def strip_inline_key_marker(body: str) -> tuple[str, bool]:
    """Strip inline correctness markers (``*``, ``[to'g'ri]``, ``[correct]``, ``(+)``, ``✓``) from an option."""
    text = (body or "").strip()
    marked = False
    if text.startswith("*"):
        marked = True
        text = text.lstrip("*").strip()
    if text.endswith("*"):
        marked = True
        text = text.rstrip("*").strip()
    cleaned, count = INLINE_KEY_TAG_RE.subn("", text)
    if count:
        marked = True
        text = cleaned.strip()
    return text, marked


def option_letter(raw: str, expected_index: int) -> str:
    """Latin letter for an option marker, or '' if it is not the expected next option."""
    up = (raw or "").upper()
    expected = LETTERS[expected_index] if 0 <= expected_index < len(LETTERS) else ""
    if up in LETTERS:
        return up
    russian = LETTERS[CYR_ORDER.index(up)] if up in CYR_ORDER else ""
    look = CYR_LOOKALIKE.get(up, "")
    if expected and expected in (russian, look):
        return expected
    return russian or look


def latin_answer(value: str, russian_order: bool) -> str:
    """A one-letter Cyrillic answer ("Б", "В") → Latin, consistent with the options' order."""
    v = str(value or "").strip().strip(".)").upper()
    if len(v) != 1 or v in LETTERS:
        return value
    if russian_order and v in CYR_ORDER:
        return LETTERS[CYR_ORDER.index(v)]
    if v in CYR_LOOKALIKE:
        return CYR_LOOKALIKE[v]
    if v in CYR_ORDER:
        return LETTERS[CYR_ORDER.index(v)]
    return value


def normalize_tf(value: str, labels: list[str]) -> str:
    """Map T/F/NG, Y/N/NG and spelled-out labels onto ``labels``; '' if unknown."""
    v = re.sub(APOS, "'", str(value or ""))
    v = re.sub(r"[\s_.\-]+", " ", v).strip().upper()
    if v in ("T", "TRUE", "Y", "YES", "TO'G'RI", "TOGRI", "ТЎҒРИ", "ВЕРНО", "ДА", "ҲА", "HA"):
        return labels[0]
    if v in ("F", "FALSE", "N", "NO", "NOTO'G'RI", "NOTOGRI", "НОТЎҒРИ", "НЕВЕРНО", "НЕТ", "ЙЎҚ", "YO'Q"):
        return labels[1]
    if v in ("NG", "NOT GIVEN", "N G", "NI", "NO INFORMATION", "NOT STATED", "BERILMAGAN", "БЕРИЛМАГАН", "БЕЗ ИНФОРМАЦИИ"):
        return labels[2]
    return ""


def normalize_letter(value: str, option_count: int) -> str:
    v = str(value or "").strip().strip(".)").upper()
    if len(v) == 1 and v in LETTERS[: max(option_count, 0)]:
        return v
    return ""


def normalize_choices(value: str, option_count: int, russian_order: bool = False) -> str:
    """Canonical comma-separated option letters, or empty for an invalid key."""
    text = re.sub(r"\b(?:and|va|и)\b", ",", str(value or ""), flags=re.IGNORECASE)
    parts = re.split(r"[,;/|+&\s]+", text.strip())
    letters = [normalize_letter(latin_answer(item, russian_order), option_count) for item in parts]
    return ",".join(sorted(set(letters))) if all(letters) else ""


def parse_answer_pairs(text: str) -> dict[int, str]:
    """``"1: A, 2: bees 3-C"`` → ``{1: "A", 2: "bees", 3: "C"}``."""
    out: dict[int, str] = {}
    for m in KEY_PAIR_RE.finditer(text):
        num = int(m.group(1))
        ans = m.group(2).strip().strip(",;").strip()
        if ans:
            out[num] = ans
    return out


def split_inline_options(text: str) -> tuple[str, list[tuple[str, str, bool]]]:
    """``"Q? A) x B) y *C) z"`` → (``"Q?"``, [(A, x, False), …, (C, z, True)]).

    Only when the letters run A, B, C… in order; otherwise the text is kept.
    """
    matches = list(INLINE_OPTION_RE.finditer(text))
    if len(matches) < 2:
        return text, []
    letters = [option_letter(m.group(2), i) for i, m in enumerate(matches)]
    if letters != list(LETTERS[: len(letters)]):
        return text, []
    head = text[: matches[0].start()].strip()
    opts = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        raw_body = text[m.end() : end].strip()
        cleaned, tagged = strip_inline_key_marker(raw_body)
        star = bool(m.group(1)) or tagged
        opts.append((letters[i], cleaned, star))
    return head, opts


@dataclass
class _Block:
    section: str
    title: str = ""
    instructions: list[str] = field(default_factory=list)
    passage: list[str] = field(default_factory=list)
    options: list[str] = field(default_factory=list)
    questions: list[dict[str, Any]] = field(default_factory=list)
    tf_labels: list[str] | None = None

    def empty(self) -> bool:
        return not (self.questions or self.passage or self.options)


def _gap_questions(gap_text: str) -> list[dict[str, Any]]:
    """One question per ``[n:answer]`` marker, in text order."""
    out = []
    for m in GAP_RE.finditer(gap_text):
        out.append({"number": int(m.group(1)), "text": "", "options": [], "answer": (m.group(2) or "").strip()})
    return out


def gap_sentence(gap_text: str, number: int) -> str:
    """The sentence/line holding gap ``number``: that gap as ``(n) ________``,
    every other gap as ``(m) …`` (so students see one input per question)."""
    for line in gap_text.splitlines():
        if not any(int(m.group(1)) == number for m in GAP_RE.finditer(line)):
            continue
        pieces = re.split(r"(?<=[.!?])\s+", line.strip()) if len(line) > 200 else [line.strip()]
        for piece in pieces:
            if any(int(m.group(1)) == number for m in GAP_RE.finditer(piece)):

                def repl(m: re.Match[str]) -> str:
                    n = int(m.group(1))
                    return f"({n}) ________" if n == number else f"({n}) …"

                return GAP_RE.sub(repl, piece)
    return f"({number}) ________"


def gap_context(gap_text: str) -> str:
    """Lines of a gap text that hold no gap (headings, labels) — shown as context."""
    return "\n".join(line for line in gap_text.splitlines() if line.strip() and not GAP_RE.search(line)).strip()


def _build_typed_block(
    block: _Block,
    btype: str,
    questions: list[dict[str, Any]],
    *,
    options: list[str] | None = None,
    title: str = "",
    instructions: str = "",
    passage: str = "",
) -> dict[str, Any]:
    block_opts = list(options or [])
    norm_questions = []
    for q in questions:
        opts = q.get("options") or []
        subparts = list(q.get("subparts") or [])
        answer = q.get("answer", "")
        if btype == "mcq":
            marked = ",".join(letter for letter, _, star in opts if star)
            answer = normalize_choices(answer, len(opts), q.get("russian_order", False)) if answer else marked
            if answer and marked and answer != marked:
                answer = ""
                q["conflicting_answer"] = True
        elif btype == "matching":
            answer = normalize_letter(answer, len(block_opts))
        elif btype == "tfng":
            answer = normalize_tf(answer, block_opts)
        entry: dict[str, Any] = {
            "number": q["number"],
            "text": q["text"].strip(),
            "options": [text for _, text, _ in opts] if btype == "mcq" else [],
            "answer": answer,
            **({"conflicting_answer": True} if q.get("conflicting_answer") else {}),
        }
        if btype == "multipart":
            entry["subparts"] = subparts[:2] if subparts else []
            existing_ans = list(q.get("answers") or [])
            if len(existing_ans) >= 2:
                entry["answers"] = [str(existing_ans[0]).strip(), str(existing_ans[1]).strip()]
            else:
                entry["answers"] = ["", ""]
        norm_questions.append(entry)
    return {
        "type": btype,
        "section": block.section,
        "title": title,
        "instructions": instructions,
        "passage": passage,
        "gap_text": "",
        "options": block_opts if btype in ("matching", "tfng") else [],
        "questions": norm_questions,
    }


def _is_gap_passage(passage: str, *, has_questions: bool, rash_mode: bool) -> bool:
    """True when ``[n]`` / ``[n:ans]`` markers in ``passage`` are gap-fill blanks rather than RASH fragment markers."""
    if not passage:
        return False
    matches = list(GAP_RE.finditer(passage))
    if not matches:
        return False
    if any(m.group(2) is not None for m in matches):
        return True
    if rash_mode:
        return False
    if has_questions:
        lines = [ln.strip() for ln in passage.splitlines() if ln.strip()]
        if all(re.match(r"^\[\d{1,3}\]\s+\S", ln) for ln in lines if GAP_RE.search(ln)):
            return False
    return True


def _finalize(block: _Block, *, rash_mode: bool = False) -> list[dict[str, Any]]:
    """Decide the block type(s); splits heterogeneous RASH runs into mcq/matching/short/multipart."""
    out: list[dict[str, Any]] = []
    passage = "\n".join(block.passage).strip()
    instructions = "\n".join(block.instructions).strip()
    if _is_gap_passage(passage, has_questions=bool(block.questions), rash_mode=rash_mode):
        out.append(
            {
                "type": "gap",
                "section": block.section,
                "title": block.title,
                "instructions": instructions,
                "passage": "",
                "gap_text": passage,
                "options": [],
                "questions": _gap_questions(passage),
            }
        )
        passage, instructions = "", ""
        if not block.questions:
            return out

    questions = block.questions
    options = list(block.options)
    # Matching written as statements first, then the shared option list.
    if (
        not options
        and block.tf_labels is None
        and len(questions) >= 2
        and questions[-1]["options"]
        and not any(q["options"] for q in questions[:-1])
        and not any(q.get("subparts") for q in questions)
    ):
        options = [text for _, text, _ in questions[-1]["options"]]
        questions[-1]["options"] = []

    if not questions:
        if passage or instructions or options:
            out.append(
                {
                    "type": "matching" if options else "mcq",
                    "section": block.section,
                    "title": block.title,
                    "instructions": instructions,
                    "passage": passage,
                    "gap_text": "",
                    "options": options,
                    "questions": [],
                }
            )
        return out

    if block.tf_labels is not None and not any(q["options"] for q in questions):
        out.append(
            _build_typed_block(
                block,
                "tfng",
                questions,
                options=list(block.tf_labels),
                title=block.title,
                instructions=instructions,
                passage=passage,
            )
        )
        return out

    if options and not any(q["options"] for q in questions) and not any(q.get("subparts") for q in questions):
        # In RASH mode, if shared options were for 33-35 and 36-44 also ended up in this block, split them.
        if rash_mode and any(q["number"] >= 36 for q in questions) and any(q["number"] <= 35 for q in questions):
            match_qs = [q for q in questions if q["number"] <= 35]
            rest_qs = [q for q in questions if q["number"] >= 36]
            out.append(
                _build_typed_block(
                    block,
                    "matching",
                    match_qs,
                    options=options,
                    title=block.title,
                    instructions=instructions,
                    passage=passage,
                )
            )
            rest_block = _Block(section=block.section, questions=rest_qs)
            out.extend(_finalize(rest_block, rash_mode=rash_mode))
            return out
        out.append(
            _build_typed_block(
                block,
                "matching",
                questions,
                options=options,
                title=block.title,
                instructions=instructions,
                passage=passage,
            )
        )
        return out

    # Partition questions into typed runs when mixed types (MCQ / Matching / Short / Multipart) coexist.
    def _q_shape(q: dict[str, Any]) -> str:
        if q.get("subparts") or (rash_mode and 40 <= q["number"] <= 44):
            return "multipart"
        if q.get("options"):
            return "options"
        return "plain"

    shapes = [_q_shape(q) for q in questions]
    if all(s == "options" for s in shapes):
        out.append(
            _build_typed_block(
                block, "mcq", questions, title=block.title, instructions=instructions, passage=passage,
            )
        )
        return out
    if all(s == "multipart" for s in shapes):
        out.append(
            _build_typed_block(
                block, "multipart", questions, title=block.title, instructions=instructions, passage=passage,
            )
        )
        return out
    if all(s == "plain" for s in shapes):
        out.append(
            _build_typed_block(
                block, "short", questions, title=block.title, instructions=instructions, passage=passage,
            )
        )
        return out

    # Heterogeneous block: group into clean typed sub-blocks without breaking MCQ missing-option detection.
    segments: list[tuple[str, list[dict[str, Any]], list[str]]] = []
    idx = 0
    total = len(questions)
    while idx < total:
        shape = shapes[idx]
        if shape == "multipart":
            run: list[dict[str, Any]] = []
            while idx < total and shapes[idx] == "multipart":
                run.append(questions[idx])
                idx += 1
            segments.append(("multipart", run, []))
            continue

        if shape == "plain":
            start = idx
            while idx < total and shapes[idx] == "plain":
                idx += 1
            plain_run = questions[start:idx]
            # Check if this plain run + the immediately following optioned question form a shared matching group
            # (e.g., Q33, Q34 optionless + Q35 carrying shared A-F options).
            if (
                idx < total
                and shapes[idx] == "options"
                and (
                    len(questions[idx]["options"]) >= 5
                    or (rash_mode and all(33 <= q["number"] <= 35 for q in plain_run) and questions[idx]["number"] == 35)
                )
            ):
                shared_opts = [text for _, text, _ in questions[idx]["options"]]
                tail_q = {**questions[idx], "options": []}
                segments.append(("matching", [*plain_run, tail_q], shared_opts))
                idx += 1
                continue
            # Decide whether optionless run is short-answer (RASH 36-39 or trailing open questions >= 36)
            # vs a broken MCQ missing options in the middle of an MCQ block.
            is_short_run = (
                rash_mode and all(q["number"] >= 36 for q in plain_run)
            ) or (
                all(q["number"] >= 36 for q in plain_run)
                and (idx == total or shapes[idx] == "multipart")
            )
            if is_short_run:
                segments.append(("short", plain_run, []))
            else:
                if segments and segments[-1][0] == "mcq":
                    segments[-1][1].extend(plain_run)
                else:
                    segments.append(("mcq", plain_run, []))
            continue

        # shape == "options"
        opt_run: list[dict[str, Any]] = []
        while idx < total and shapes[idx] == "options":
            opt_run.append(questions[idx])
            idx += 1
        if segments and segments[-1][0] == "mcq":
            segments[-1][1].extend(opt_run)
        else:
            segments.append(("mcq", opt_run, []))

    for seg_idx, (seg_type, seg_qs, seg_opts) in enumerate(segments):
        out.append(
            _build_typed_block(
                block,
                seg_type,
                seg_qs,
                options=seg_opts,
                title=block.title if seg_idx == 0 else "",
                instructions=instructions if seg_idx == 0 else "",
                passage=passage if seg_idx == 0 else "",
            )
        )
    return out


def apply_answer_key(
    blocks: list[dict[str, Any]],
    key: dict[int, str],
    russian_order: bool = False,
    *,
    multipart_keys: dict[int, tuple[str, str]] | None = None,
) -> list[int]:
    """Fill unanswered questions from ``key`` (and ``multipart_keys`` for a/b items).

    Returns integer key numbers that matched nothing.
    """
    used: set[int] = set()
    mp_keys = multipart_keys or {}
    for block in blocks:
        for q in block["questions"]:
            num = q["number"]
            if block["type"] == "multipart":
                mp = mp_keys.get(num)
                raw = key.get(num)
                if mp is None and raw is None:
                    continue
                used.add(num)
                if q.get("conflicting_answer"):
                    continue
                if mp is not None:
                    a_val, b_val = mp[0].strip(), mp[1].strip()
                else:
                    raw_str = str(raw or "").strip()
                    if "/" in raw_str:
                        p0, p1 = raw_str.split("/", 1)
                        a_val, b_val = p0.strip(), p1.strip()
                    elif "|" in raw_str:
                        p0, p1 = raw_str.split("|", 1)
                        a_val, b_val = p0.strip(), p1.strip()
                    else:
                        a_val, b_val = raw_str, ""
                cur_pair = list(q.get("answers") or ["", ""])
                while len(cur_pair) < 2:
                    cur_pair.append("")
                if (cur_pair[0] and a_val and cur_pair[0] != a_val) or (
                    cur_pair[1] and b_val and cur_pair[1] != b_val
                ):
                    q["answers"] = ["", ""]
                    q["answer"] = ""
                    q["conflicting_answer"] = True
                else:
                    final_a = cur_pair[0] or a_val
                    final_b = cur_pair[1] or b_val
                    q["answers"] = [final_a, final_b]
                    q["answer"] = (
                        f"{final_a} / {final_b}"
                        if (final_a and final_b)
                        else (final_a or final_b)
                    )
                continue

            raw = key.get(num)
            if raw is None:
                continue
            used.add(num)
            if q.get("conflicting_answer"):
                continue
            if block["type"] == "mcq":
                answer = normalize_choices(raw, len(q["options"]), russian_order)
                if answer and any(not q["options"][LETTERS.index(choice)].strip() for choice in answer.split(",")):
                    answer = ""
            elif block["type"] == "matching":
                answer = normalize_letter(raw, len(block["options"]))
            elif block["type"] == "tfng":
                answer = normalize_tf(raw, block["options"] or TF_LABELS)
            else:
                answer = raw.strip()
            if q.get("answer") and answer and q["answer"] != answer:
                q["answer"] = ""
                q["conflicting_answer"] = True
            elif not q.get("answer"):
                q["answer"] = answer
    return sorted((set(key) | set(mp_keys)) - used)


def parse_smart_paste(
    text: str,
    default_section: str = "GENERAL",
    *,
    rash_mode: bool = False,
) -> dict[str, Any]:
    """Parse pasted text into ``{"blocks": [...], "answer_key": {...}, "warnings": [...]}``."""
    raw_input = text or ""
    truncated = len(raw_input) > MAX_TEXT_CHARS
    text = raw_input[:MAX_TEXT_CHARS].replace("\r\n", "\n").replace("\r", "\n")
    section = default_section if default_section in SECTIONS else "GENERAL"
    blocks: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = [{"code": "text_truncated", "max": MAX_TEXT_CHARS}] if truncated else []
    key: dict[int, str] = {}
    cur = _Block(section=section)
    key_mode = False
    russian_order = False  # options lettered А Б В Г … (Cyrillic alphabet order)
    last_q: dict[str, Any] | None = None
    after_options = False  # a plain line after options opens the next block
    inner_list_last = 0  # tracks monotonic inner numbered statements (1., 2., 3., 4.) inside current question stem

    def flush(keep_passage: bool = False, final: bool = False) -> None:
        nonlocal cur, last_q, after_options, inner_list_last
        has_gaps = _is_gap_passage("\n".join(cur.passage), has_questions=bool(cur.questions), rash_mode=rash_mode)
        passage_only = not cur.questions and not cur.options and not has_gaps
        inherited = cur.passage if (keep_passage or passage_only) and not has_gaps else []
        if not passage_only or (final and cur.passage):
            blocks.extend(_finalize(cur, rash_mode=rash_mode))
        cur = _Block(section=section, passage=list(inherited))
        last_q = None
        after_options = False
        inner_list_last = 0

    lines = [(lineno, raw) for lineno, raw in enumerate(text.split("\n"), 1) if raw.strip()]
    last_number = 0
    skip: set[int] = set()

    def _is_two_part_subpart_block(start_idx: int, q_obj: dict[str, Any]) -> bool:
        """True when lowercase ``a)`` / ``b)`` lines represent two-part open subparts (not a 3-4 option MCQ)."""
        existing = q_obj.get("subparts") or []
        sub_m = SUBPART_RE.match(lines[start_idx][1].strip())
        if not sub_m:
            return False
        lbl = sub_m.group(1).lower()
        if existing:
            return len(existing) == 1 and lbl in ("b", "б")
        if lbl not in ("a", "а"):
            return False
        if rash_mode and 40 <= q_obj["number"] <= 44:
            return True
        if q_obj["number"] < 40:
            return False
        saw_b = False
        for _ln, ahead_raw in lines[start_idx + 1 : start_idx + 12]:
            ahead = ahead_raw.strip()
            if QUESTION_RE.match(ahead) or KEY_HEADER_RE.match(ahead) or HEADING_RE.match(ahead) or RANGE_HEADING_RE.match(ahead):
                break
            opt_ahead = OPTION_RE.match(ahead)
            if opt_ahead:
                letter_ahead = option_letter(opt_ahead.group(2), 1 if not saw_b else 2)
                if letter_ahead == "B" and opt_ahead.group(2).islower():
                    saw_b = True
                    continue
                if letter_ahead == "C":
                    return False
        return saw_b

    def _inner_list_leads_to_options_or_subparts(start_idx: int, cur_num: int, item_num: int) -> bool:
        """Look ahead from an inner list item ``item_num > cur_num`` to verify it precedes options/subparts of ``cur_num``."""
        expected_inner = item_num
        opt_start: int | None = None
        for offset, (_ln, ahead_raw) in enumerate(lines[start_idx + 1 : start_idx + 22], start=start_idx + 1):
            ahead = ahead_raw.strip()
            if KEY_HEADER_RE.match(ahead) or KEY_ONLY_RE.match(ahead) or RANGE_HEADING_RE.match(ahead) or UZ_PASSAGE_HEADING_RE.match(ahead):
                return False
            sub_m = SUBPART_RE.match(ahead)
            if sub_m and sub_m.group(1).lower() in ("a", "а"):
                opt_start = offset
                break
            opt_m = OPTION_RE.match(ahead)
            if opt_m and option_letter(opt_m.group(2), 0) == "A":
                opt_start = offset
                break
            qm = QUESTION_RE.match(ahead)
            if qm:
                if _EXPLICIT_QUESTION_PREFIX_RE.match(ahead):
                    return False
                next_n = int(qm.group(1))
                if next_n == expected_inner + 1:
                    expected_inner = next_n
                    continue
                return False
        if opt_start is None:
            return False
        # Scan past the options/subparts to check the next question number (if any).
        next_q_num: int | None = None
        for _ln, ahead_raw in lines[opt_start + 1 : opt_start + 20]:
            ahead = ahead_raw.strip()
            if KEY_HEADER_RE.match(ahead) or KEY_ONLY_RE.match(ahead) or RANGE_HEADING_RE.match(ahead) or UZ_PASSAGE_HEADING_RE.match(ahead):
                break
            if OPTION_RE.match(ahead) or SUBPART_RE.match(ahead) or SINGLE_ANSWER_RE.match(ahead):
                continue
            qm = QUESTION_RE.match(ahead)
            if qm:
                next_q_num = int(qm.group(1))
                break
        return next_q_num is None or next_q_num == cur_num + 1 or next_q_num != item_num + 1

    def _is_inner_numbered_item(idx: int, number: int, line_text: str) -> bool:
        """Context-aware monotonic check: distinguish inner numbered lists (1. ... 4.) from real questions."""
        if (
            last_q is None
            or cur.tf_labels is not None
            or _EXPLICIT_QUESTION_PREFIX_RE.match(line_text)
            or last_q["options"]
            or last_q.get("subparts")
            or after_options
        ):
            return False
        cur_num = last_q["number"]
        if number <= cur_num:
            # Guard against degenerate 2-line duplicate short-answer "1. Q1?\n1. Q2?" (no 2. and no A)/a) ahead)
            if number == 1 and cur_num == 1 and inner_list_last == 0:
                for _ln, ahead_raw in lines[idx + 1 : idx + 12]:
                    ahead = ahead_raw.strip()
                    if OPTION_RE.match(ahead) or SUBPART_RE.match(ahead):
                        return True
                    qm = QUESTION_RE.match(ahead)
                    if qm and int(qm.group(1)) == 2:
                        return True
                return False
            return True
        if inner_list_last > 0 and number == inner_list_last + 1:
            return _inner_list_leads_to_options_or_subparts(idx, cur_num, number)
        return False

    def stem_continues(start: int) -> bool:
        """True when an ``A)`` option or ``a)`` subpart follows before the next real question, key or heading."""
        sim_inner = inner_list_last
        for idx_ahead in range(start, min(len(lines), start + 24)):
            ahead = lines[idx_ahead][1].strip()
            if KEY_HEADER_RE.match(ahead) or KEY_ONLY_RE.match(ahead) or RANGE_HEADING_RE.match(ahead) or UZ_PASSAGE_HEADING_RE.match(ahead):
                return False
            qm = QUESTION_RE.match(ahead)
            if qm:
                num_ahead = int(qm.group(1))
                if last_q is not None and not _EXPLICIT_QUESTION_PREFIX_RE.match(ahead):
                    if num_ahead <= last_q["number"] or (sim_inner > 0 and num_ahead == sim_inner + 1):
                        sim_inner = num_ahead
                        continue
                return False
            if last_q is not None and (rash_mode or last_q["number"] >= 40):
                sub_m = SUBPART_RE.match(ahead)
                if sub_m and sub_m.group(1).lower() in ("a", "а"):
                    return True
            option = OPTION_RE.match(ahead)
            if option:
                return option_letter(option.group(2), 0) == "A"
        return False

    for index, (lineno, raw_line) in enumerate(lines):
        line = raw_line.strip()
        next_option = OPTION_RE.match(lines[index + 1][1]) if index + 1 < len(lines) else None

        # Single-question answer indicator directly below a question/choices (e.g. "ANSWER: B", "Javob: B")
        header = KEY_HEADER_RE.match(line)
        header_pairs = parse_answer_pairs(header.group(1)) if header else {}
        if last_q is not None and not header_pairs:
            single_ans = SINGLE_ANSWER_RE.match(line)
            if single_ans:
                ans_str = single_ans.group(1).strip()
                if ans_str:
                    last_q["answer"] = latin_answer(ans_str, last_q.get("russian_order", russian_order))
                    after_options = True
                    key_mode = False
                    inner_list_last = 0
                    continue

        if header and (header.group(1) == "" or header_pairs or len(line) < 40):
            key_mode = True
            key.update(header_pairs)
            continue
        if index in skip:
            continue
        if key_mode and KEY_NUMBERS_RE.match(line) and index + 1 < len(lines):
            # Tabular key: a row of question numbers above a row of answers.
            numbers = [int(n) for n in line.split()]
            answers = lines[index + 1][1].split()
            if len(answers) == len(numbers):
                key.update(zip(numbers, answers))
                skip.add(index + 1)
                continue
        if key_mode:
            pairs = parse_answer_pairs(line)
            if pairs:
                key.update(pairs)
                continue
            key_mode = False
        if KEY_ONLY_RE.match(line):
            pairs = parse_answer_pairs(line)
            known = {q["number"] for b in blocks for q in b["questions"]} | {q["number"] for q in cur.questions}
            if pairs and set(pairs) <= known:
                key.update(pairs)
                continue
        if KEY_LINE_RE.match(line) and not QUESTION_RE.match(line):
            pairs = parse_answer_pairs(line)
            if pairs:
                key.update(pairs)
                continue

        if RANGE_HEADING_RE.match(line) and len(line) <= 160 and not QUESTION_RE.match(line):
            if cur.questions or cur.options:
                flush(keep_passage=False)
            cur.instructions.append(line)
            continue

        uz_pass_heading = UZ_PASSAGE_HEADING_RE.match(line)
        if uz_pass_heading and len(line) <= 100 and not QUESTION_RE.match(line):
            flush(keep_passage=False)
            cur.section = "READING"
            cur.title = line.strip("#: ").strip()
            continue

        heading = HEADING_RE.match(line)
        if heading and len(line) <= 80 and not QUESTION_RE.match(line):
            word = heading.group(1).lower()
            keep = word.startswith("question")
            flush(keep_passage=keep)
            if word.startswith("listening"):
                section = "LISTENING"
                cur.section = section
            elif word.startswith(("reading", "passage")):
                section = "READING"
                cur.section = section
            cur.title = (heading.group(2) or "").strip() or line.strip("#: ").strip()
            if TFNG_RE.search(line):
                cur.tf_labels = list(TF_LABELS)
            elif YNNG_RE.search(line):
                cur.tf_labels = list(YN_LABELS)
            continue

        tf_hit = TFNG_RE.search(line) or YNNG_RE.search(line)
        if tf_hit and not QUESTION_RE.match(line):
            if cur.questions:
                flush(keep_passage=True)
            cur.tf_labels = list(TF_LABELS if TFNG_RE.search(line) else YN_LABELS)
            cur.instructions.append(line)
            continue

        q = QUESTION_RE.match(line)
        if q:
            number = int(q.group(1))
            if _is_inner_numbered_item(index, number, line):
                last_q["text"] = f"{last_q['text']}\n{line}".strip()
                inner_list_last = number
                continue
            last_number = max(last_number, number)
            inner_list_last = 0
            body = q.group(2).strip()
            if cur.tf_labels is not None:
                # "1. Bees can see red. FALSE" — a trailing label is the answer.
                m = re.search(r"\s+(TRUE|FALSE|NOT GIVEN|YES|NO|T|F|NG|Y|N)\s*$", body)
                answer = ""
                if m and len(body) > len(m.group(0)) + 3:
                    answer = m.group(1)
                    body = body[: m.start()].strip()
                last_q = {"number": number, "text": body, "options": [], "subparts": [], "answer": answer}
            else:
                head, inline = split_inline_options(body)
                last_q = {"number": number, "text": head, "options": inline, "subparts": [], "answer": ""}
            cur.questions.append(last_q)
            after_options = bool(last_q["options"])
            continue

        # Two-part a)/b) open subparts (RASH Q40-44) — MUST run before OPTION_RE!
        if (
            last_q is not None
            and cur.tf_labels is None
            and not last_q["options"]
            and SUBPART_RE.match(line)
            and _is_two_part_subpart_block(index, last_q)
        ):
            sub_m = SUBPART_RE.match(line)
            assert sub_m is not None
            last_q.setdefault("subparts", []).append(sub_m.group(2).strip())
            inner_list_last = 0
            after_options = True
            continue

        if cur.tf_labels is None and last_q is not None and not last_q["options"] and not last_q.get("subparts"):
            head, inline = split_inline_options(line)
            if not head and inline:
                last_q["options"].extend(inline)
                after_options = True
                inner_list_last = 0
                continue

        opt = OPTION_RE.match(line)
        if opt and cur.tf_labels is None:
            raw_letter = opt.group(2)
            body, tagged = strip_inline_key_marker(opt.group(3))
            star = bool(opt.group(1) or opt.group(4) or tagged)
            if raw_letter.upper() in "БГДЖ":
                russian_order = True
            if last_q is not None and not last_q.get("subparts"):
                letter = option_letter(raw_letter, len(last_q["options"]))
                expected = LETTERS[len(last_q["options"])] if len(last_q["options"]) < len(LETTERS) else ""
                if letter == expected:
                    last_q["options"].append((letter, body, star))
                    last_q["russian_order"] = last_q.get("russian_order", False) or raw_letter.upper() in "БГДЖ"
                    after_options = True
                    inner_list_last = 0
                    continue
            if not cur.questions:
                letter = option_letter(raw_letter, len(cur.options))
                expected = LETTERS[len(cur.options)] if len(cur.options) < len(LETTERS) else ""
                if letter == expected:
                    cur.options.append(body)
                    continue
            warnings.append({"code": "option_out_of_order", "line": lineno})
            continue

        continuing_stem = (
            last_q is not None and not after_options and not last_q["options"] and not last_q.get("subparts")
            and bool(line) and line[0].islower() and not re.search(r"[?.!:]$", last_q["text"])
        )
        if not continuing_stem and line.endswith("?") and next_option and option_letter(next_option.group(2), 0) == "A":
            last_number += 1
            inner_list_last = 0
            last_q = {"number": last_number, "text": line, "options": [], "subparts": [], "answer": ""}
            cur.questions.append(last_q)
            after_options = False
            continue

        if last_q and last_q["options"] and not last_q["answer"] and not INSTRUCTION_RE.match(line):
            opts = last_q["options"]
            wraps_to_next_option = next_option and bool(option_letter(next_option.group(2), len(opts)))
            if raw_line[:1].isspace() or wraps_to_next_option:
                letter, body, star = opts[-1]
                opts[-1] = (letter, f"{body}\n{line}", star)
                continue

        # Multiline continuation of a subpart a)/b)
        if last_q and last_q.get("subparts") and not ESSAY_HEADING_RE.match(line):
            next_is_b = (
                len(last_q["subparts"]) == 1
                and index + 1 < len(lines)
                and bool(SUBPART_RE.match(lines[index + 1][1].strip()))
            )
            if raw_line[:1].isspace() or next_is_b:
                last_q["subparts"][-1] = f"{last_q['subparts'][-1]}\n{line}"
                continue

        # Multiline stem: quoted text or a second sentence before the first option or subpart.
        if (
            last_q is not None
            and not last_q["options"]
            and not last_q.get("subparts")
            and cur.tf_labels is None
            and not GAP_RE.search(line)
            and stem_continues(index + 1)
        ):
            last_q["text"] = f"{last_q['text']}\n{line}".strip()
            continue

        # Short-answer multiline stem (e.g. RASH Q36-39 example sentence below the prompt).
        if (
            last_q is not None
            and not last_q["options"]
            and not last_q.get("subparts")
            and not after_options
            and cur.tf_labels is None
            and (rash_mode or last_q["number"] >= 36)
            and not ESSAY_HEADING_RE.match(line)
            and not GAP_RE.search(line)
        ):
            last_q["text"] = f"{last_q['text']}\n{line}".strip()
            continue

        # Plain text.
        if (
            last_q is not None
            and not last_q["options"]
            and not last_q.get("subparts")
            and not after_options
            and cur.tf_labels is None
            and not re.search(r"[?.!:]$", last_q["text"])
            and not INSTRUCTION_RE.match(line)
            and not GAP_RE.search(line)
        ):
            last_q["text"] = f"{last_q['text']}\n{line}".strip()
            continue
        if cur.questions:
            flush()
        if INSTRUCTION_RE.match(line) and len(line) <= 200 and not GAP_RE.search(line):
            cur.instructions.append(line)
        else:
            cur.passage.append(line)

    flush(final=True)

    blocks = [b for b in blocks if b["questions"] or b["passage"] or b["gap_text"]]
    key = {n: latin_answer(v, russian_order) for n, v in key.items()}
    unmatched = apply_answer_key(blocks, key, russian_order)
    for num in unmatched:
        warnings.append({"code": "key_unmatched", "number": num})

    seen: set[int] = set()
    seen_text: set[str] = set()
    for block in blocks:
        for qd in block["questions"]:
            if qd.pop("conflicting_answer", False):
                warnings.append({"code": "conflicting_answer", "number": qd["number"]})
            normalized_text = " ".join(qd["text"].casefold().split())
            if normalized_text and normalized_text in seen_text:
                warnings.append({"code": "duplicate_question_text", "number": qd["number"]})
            seen_text.add(normalized_text)
            if qd["number"] in seen:
                warnings.append({"code": "duplicate_number", "number": qd["number"]})
            seen.add(qd["number"])

    return {"blocks": blocks, "answer_key": {str(k): v for k, v in sorted(key.items())}, "warnings": warnings}
