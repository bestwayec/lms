"""Printable examination papers, answer sheets and teacher answer keys (ReportLab).

* ``exam_paper``  — student booklet: numbered questions, options, each shared
  passage printed once before its questions, group images. Never contains
  correctness information.
* ``answer_sheet`` — bubble sheet with one row per question (A–E bubbles for
  choice questions, a write-in line otherwise), name and ID fields.
* ``answer_key``  — teacher-only key, a separate document.

Every page carries the same version code, derived from the test id and its
question content, so a sheet can be matched to the paper it belongs to and a
changed test gets a new code. Layouts are GRANDEC practice formats; they do not
claim compatibility with official UZBMB booklets or scanners.

Module-level code avoids Django models so the container runtime check can
import ``font_available`` before ``django.setup()``.
"""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
from typing import Any

FONT_NAME = "DejaVuSans"
FONT_BOLD = "DejaVuSans-Bold"
# Bundled copy (static/fonts/dejavu) keeps printable exams working on Windows/macOS
# developer machines where the Linux fonts-dejavu-core package is absent.
BUNDLED_FONT_DIR = str(Path(__file__).resolve().parents[2] / "static" / "fonts" / "dejavu")
FONT_DIRS = (
    "/usr/share/fonts/truetype/dejavu",
    "/usr/share/fonts/dejavu",
    BUNDLED_FONT_DIR,
    "C:/Windows/Fonts",
    "/Library/Fonts",
    "/System/Library/Fonts",
)
LETTERS = "ABCDEFGHIJ"
CHOICE_TYPES = {"single", "multiple", "MULTIPLE_CHOICE", "TRUE_FALSE_NOT_GIVEN", "MATCHING", "matching",
                "HEADING_MATCHING", "MAP_LABELING"}


def _font_path(name: str) -> Path | None:
    override = os.environ.get("GRANDEC_FONT_DIR", "").strip()
    folders = ((override,) if override else ()) + FONT_DIRS
    for folder in folders:
        candidate = Path(folder) / f"{name}.ttf"
        if candidate.is_file():
            return candidate
    return None


def font_available() -> bool:
    return _font_path(FONT_NAME) is not None and _font_path(FONT_BOLD) is not None


def _register_fonts() -> tuple[str, str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if not font_available():
        raise RuntimeError("DejaVu Sans is not installed; printable exams need a Unicode font (fonts-dejavu-core).")
    if FONT_NAME not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT_NAME, str(_font_path(FONT_NAME))))
        pdfmetrics.registerFont(TTFont(FONT_BOLD, str(_font_path(FONT_BOLD))))
    return FONT_NAME, FONT_BOLD


def _questions(test) -> list[Any]:
    return list(
        test.questions.select_related("group", "reading_passage", "section")
        .prefetch_related("choices", "gap_blanks")
        .order_by("position", "pk")
    )


def version_code(test) -> str:
    digest = hashlib.sha256()
    digest.update(str(test.pk).encode())
    for q in _questions(test):
        digest.update(f"{q.pk}|{q.question_type}|{q.text}".encode())
        for c in sorted(q.choices.all(), key=lambda c: (c.position, c.pk)):
            digest.update(f"{c.pk}:{c.text}".encode())
    return f"T{test.pk}-{digest.hexdigest()[:6].upper()}"


def _number(q, index: int) -> int:
    return int((q.config or {}).get("number") or index)


def _options(q) -> list[str]:
    return [c.text.strip() for c in sorted(q.choices.all(), key=lambda c: (c.position, c.pk))]


def _escape(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")


def _styles():
    from reportlab.lib.styles import ParagraphStyle

    regular, bold = _register_fonts()
    return {
        "title": ParagraphStyle("title", fontName=bold, fontSize=14, leading=18, spaceAfter=4),
        "meta": ParagraphStyle("meta", fontName=regular, fontSize=8.5, leading=11, textColor="#444444"),
        "passage": ParagraphStyle("passage", fontName=regular, fontSize=10, leading=14, leftIndent=8,
                                  borderPadding=6, backColor="#f3f3f3", spaceBefore=6, spaceAfter=6),
        "question": ParagraphStyle("question", fontName=regular, fontSize=10.5, leading=14, spaceBefore=6),
        "option": ParagraphStyle("option", fontName=regular, fontSize=10, leading=13, leftIndent=18),
        "small": ParagraphStyle("small", fontName=regular, fontSize=9, leading=12),
        "bold": ParagraphStyle("bold", fontName=bold, fontSize=10, leading=13),
    }


def _doc(buffer, title: str):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate

    return SimpleDocTemplate(buffer, pagesize=A4, title=title[:200], leftMargin=16 * mm, rightMargin=16 * mm,
                             topMargin=16 * mm, bottomMargin=16 * mm)


def _footer(code: str, label: str):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont(FONT_NAME, 8)
        canvas.drawString(doc.leftMargin, 10, f"GRANDEC · {label} · {code} · {doc.page}")
        canvas.restoreState()
    return draw


def _header(test, code: str, kind_label: str, st) -> list:
    from reportlab.platypus import Paragraph

    from apps.tests.exam_profiles import profile_for_test

    profile = profile_for_test(test)
    note = "GRANDEC practice format"
    if profile is not None:
        note = f"GRANDEC practice paper · profile {profile.version} ({profile.status.replace('_', ' ')})"
    minutes = f" · {test.time_limit_minutes} min" if test.time_limit_minutes else ""
    return [
        Paragraph(_escape(test.title), st["title"]),
        Paragraph(_escape(f"{kind_label} · {code}{minutes} · {note}"), st["meta"]),
    ]


def exam_paper(test) -> bytes:
    """Student booklet. Contains no answers or correctness information."""
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, KeepTogether, Paragraph, Spacer

    st = _styles()
    code = version_code(test)
    buffer = io.BytesIO()
    story = _header(test, code, "Exam paper", st) + [
        Paragraph("Name: ______________________   ID: ____________", st["small"]), Spacer(1, 6),
    ]
    seen_passages: set[int] = set()
    seen_images: set[int] = set()
    for index, q in enumerate(_questions(test), start=1):
        passage = q.reading_passage
        if passage is not None and passage.pk not in seen_passages:
            seen_passages.add(passage.pk)
            story.append(Paragraph(_escape(passage.content), st["passage"]))
        group = q.group
        if group is not None and getattr(group, "image", None) and group.pk not in seen_images:
            seen_images.add(group.pk)
            try:
                story.append(Image(group.image.open("rb"), width=120 * mm, height=70 * mm, kind="proportional"))
            except Exception:  # noqa: BLE001 - a missing image never blocks printing
                story.append(Paragraph("[image unavailable]", st["small"]))
        block = [Paragraph(f"<b>{_number(q, index)}.</b> {_escape(q.text)}", st["question"])]
        if q.question_type in CHOICE_TYPES:
            block += [Paragraph(f"{LETTERS[i]}) {_escape(text)}", st["option"])
                      for i, text in enumerate(_options(q)) if i < len(LETTERS)]
        elif q.question_type == "written":
            words = (q.config or {}).get("min_words")
            hint = f" (≥ {words} words)" if words else ""
            block.append(Paragraph(_escape(f"Write your answer on separate lined paper{hint}."), st["option"]))
        else:
            block.append(Paragraph("Answer: ____________________________", st["option"]))
        story.append(KeepTogether(block))
    doc = _doc(buffer, f"{test.title} — paper")
    doc.build(story, onFirstPage=_footer(code, "paper"), onLaterPages=_footer(code, "paper"))
    return buffer.getvalue()


def answer_sheet(test) -> bytes:
    """Bubble sheet matching the paper's numbering and version code."""
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

    st = _styles()
    code = version_code(test)
    rows = []
    for index, q in enumerate(_questions(test), start=1):
        if q.question_type in CHOICE_TYPES:
            count = min(max(len(_options(q)), 2), len(LETTERS))
            rows.append([str(_number(q, index))] + [f"○ {LETTERS[i]}" for i in range(count)] + [""] * (5 - count))
        elif q.question_type == "written":
            rows.append([str(_number(q, index)), "written — separate sheet", "", "", "", ""])
        else:
            rows.append([str(_number(q, index)), "____________________", "", "", "", ""])
    story = _header(test, code, "Answer sheet", st) + [
        Paragraph("Name: ______________________   ID: ____________   Version: " + code, st["small"]), Spacer(1, 6),
    ]
    for start in range(0, len(rows), 25):
        chunk = rows[start:start + 25]
        style = [
            ("FONTNAME", (0, 0), (-1, -1), FONT_NAME),
            ("FONTSIZE", (0, 0), (-1, -1), 10),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]
        # Write-in rows use the whole answer area instead of the bubble columns.
        style += [("SPAN", (1, r), (5, r)) for r, row in enumerate(chunk) if not row[1].startswith("○")]
        table = Table(chunk, colWidths=[28] + [58] * 5, repeatRows=0)
        table.setStyle(TableStyle(style))
        story += [table, Spacer(1, 8)]
    buffer = io.BytesIO()
    doc = _doc(buffer, f"{test.title} — answer sheet")
    doc.build(story, onFirstPage=_footer(code, "answer sheet"), onLaterPages=_footer(code, "answer sheet"))
    return buffer.getvalue()


def _key_text(q) -> str:
    options = sorted(q.choices.all(), key=lambda c: (c.position, c.pk))
    letters = [LETTERS[i] for i, c in enumerate(options) if c.is_correct and i < len(LETTERS)]
    if letters:
        return ", ".join(letters)
    if q.correct_text:
        return q.correct_text.replace("|", " / ")
    blanks = [b.answer_text for b in q.gap_blanks.all() if b.answer_text]
    if blanks:
        return " / ".join(blanks)
    return "teacher-graded" if q.question_type == "written" else "— no key —"


def answer_key(test) -> bytes:
    """Teacher-only key, separate from the student paper."""
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

    st = _styles()
    code = version_code(test)
    rows = [["No", "Key", "Points"]] + [
        [str(_number(q, i)), _key_text(q), str(q.points)] for i, q in enumerate(_questions(test), start=1)
    ]
    table = Table(rows, colWidths=[40, 360, 60], repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT_NAME),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")),
    ]))
    story = _header(test, code, "Answer key — TEACHER ONLY", st) + [Spacer(1, 6), table]
    buffer = io.BytesIO()
    doc = _doc(buffer, f"{test.title} — answer key")
    doc.build(story, onFirstPage=_footer(code, "answer key"), onLaterPages=_footer(code, "answer key"))
    return buffer.getvalue()


KINDS = {"paper": exam_paper, "sheet": answer_sheet, "key": answer_key}
