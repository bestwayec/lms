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


def _finalize(block: _Block) -> list[dict[str, Any]]:
    """Decide the block type; a passage with gaps becomes its own gap block."""
    out: list[dict[str, Any]] = []
    passage = "\n".join(block.passage).strip()
    instructions = "\n".join(block.instructions).strip()
    if passage and GAP_RE.search(passage):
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
        btype = "tfng"
        options = list(block.tf_labels)
    elif options and not any(q["options"] for q in questions):
        btype = "matching"
    elif any(q["options"] for q in questions):
        btype = "mcq"
    else:
        btype = "short"

    norm_questions = []
    for q in questions:
        opts = q["options"]
        answer = q.get("answer", "")
        if btype == "mcq":
            marked = ",".join(letter for letter, _, star in opts if star)
            answer = normalize_choices(answer, len(opts), q.get("russian_order", False)) if answer else marked
            if answer and marked and answer != marked:
                answer = ""
                q["conflicting_answer"] = True
        elif btype == "matching":
            answer = normalize_letter(answer, len(options))
        elif btype == "tfng":
            answer = normalize_tf(answer, options)
        norm_questions.append(
            {
                "number": q["number"],
                "text": q["text"].strip(),
                "options": [text for _, text, _ in opts] if btype == "mcq" else [],
                "answer": answer,
                **({"conflicting_answer": True} if q.get("conflicting_answer") else {}),
            }
        )
    out.append(
        {
            "type": btype,
            "section": block.section,
            "title": block.title,
            "instructions": instructions,
            "passage": passage,
            "gap_text": "",
            "options": options if btype in ("matching", "tfng") else [],
            "questions": norm_questions,
        }
    )
    return out


def apply_answer_key(
    blocks: list[dict[str, Any]], key: dict[int, str], russian_order: bool = False,
) -> list[int]:
    """Fill unanswered questions from ``key``. Returns key numbers that matched nothing."""
    used: set[int] = set()
    for block in blocks:
        for q in block["questions"]:
            raw = key.get(q["number"])
            if raw is None:
                continue
            used.add(q["number"])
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
    return sorted(set(key) - used)


def parse_smart_paste(text: str, default_section: str = "GENERAL") -> dict[str, Any]:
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

    def flush(keep_passage: bool = False, final: bool = False) -> None:
        nonlocal cur, last_q, after_options
        has_gaps = bool(GAP_RE.search("\n".join(cur.passage)))
        passage_only = not cur.questions and not cur.options and not has_gaps
        inherited = cur.passage if (keep_passage or passage_only) and not has_gaps else []
        if not passage_only or (final and cur.passage):
            blocks.extend(_finalize(cur))
        cur = _Block(section=section, passage=list(inherited))
        last_q = None
        after_options = False

    lines = [(lineno, raw) for lineno, raw in enumerate(text.split("\n"), 1) if raw.strip()]
    last_number = 0
    skip: set[int] = set()

    def stem_continues(start: int) -> bool:
        """True when an ``A)`` option follows before the next question, key or heading."""
        for _ln, ahead in lines[start:start + 12]:
            if QUESTION_RE.match(ahead) or KEY_HEADER_RE.match(ahead) or KEY_ONLY_RE.match(ahead):
                return False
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
            last_number = max(last_number, number)
            body = q.group(2).strip()
            if cur.tf_labels is not None:
                # "1. Bees can see red. FALSE" — a trailing label is the answer.
                m = re.search(r"\s+(TRUE|FALSE|NOT GIVEN|YES|NO|T|F|NG|Y|N)\s*$", body)
                answer = ""
                if m and len(body) > len(m.group(0)) + 3:
                    answer = m.group(1)
                    body = body[: m.start()].strip()
                last_q = {"number": number, "text": body, "options": [], "answer": answer}
            else:
                head, inline = split_inline_options(body)
                last_q = {"number": number, "text": head, "options": inline, "answer": ""}
            cur.questions.append(last_q)
            after_options = bool(last_q["options"])
            continue

        if cur.tf_labels is None and last_q is not None and not last_q["options"]:
            head, inline = split_inline_options(line)
            if not head and inline:
                last_q["options"].extend(inline)
                after_options = True
                continue

        opt = OPTION_RE.match(line)
        if opt and cur.tf_labels is None:
            raw_letter = opt.group(2)
            body, tagged = strip_inline_key_marker(opt.group(3))
            star = bool(opt.group(1) or opt.group(4) or tagged)
            if raw_letter.upper() in "БГДЖ":
                russian_order = True
            if last_q is not None:
                letter = option_letter(raw_letter, len(last_q["options"]))
                expected = LETTERS[len(last_q["options"])] if len(last_q["options"]) < len(LETTERS) else ""
                if letter == expected:
                    last_q["options"].append((letter, body, star))
                    last_q["russian_order"] = last_q.get("russian_order", False) or raw_letter.upper() in "БГДЖ"
                    after_options = True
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
            last_q is not None and not after_options and not last_q["options"]
            and bool(line) and line[0].islower() and not re.search(r"[?.!:]$", last_q["text"])
        )
        if not continuing_stem and line.endswith("?") and next_option and option_letter(next_option.group(2), 0) == "A":
            last_number += 1
            last_q = {"number": last_number, "text": line, "options": [], "answer": ""}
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

        # Multiline stem: quoted text or a second sentence before the first option.
        if (
            last_q is not None
            and not last_q["options"]
            and cur.tf_labels is None
            and not GAP_RE.search(line)
            and stem_continues(index + 1)
        ):
            last_q["text"] = f"{last_q['text']}\n{line}".strip()
            continue

        # Plain text.
        if (
            last_q is not None
            and not last_q["options"]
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
