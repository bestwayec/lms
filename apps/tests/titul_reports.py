"""2-Page Uzbek PDF Group Report & Hardened 2-Sheet Excel Generator (apps/tests/titul_reports.py).

- PDF: ReportLab + matplotlib (Agg backend) + bundled DejaVuSans, zero Chromium.
  * Page 1+: auto-paginated ranked table (``repeatRows=1``, colored grade badges, Top-3 highlight).
  * Summary page: 4 KPI cards (``O'quvchilar``, ``O'rtacha``, ``Eng yuqori``, ``Mediana``),
    color-coded question accuracy bar chart (``70%+`` green, ``40-70%`` blue,
    ``15-40%`` orange, ``<15%`` red), and 3-column difficulty breakdown
    (``Eng qiyin``, ``O'rtachadan ortda``, ``O'rtachadan ustun``).
- Excel (.xlsx): 2 sheets (``Natijalar`` + ``Savollar tahlili``) with live
  ``AVERAGE``/``MAX``/``MIN`` formulas & ``BarChart``; sanitizes ``\\t\\r\\n``,
  leading whitespace + ``= + - @``, and ``NaN``/``Inf``; computes ``progress_delta``
  on raw unsanitized student names before writing sanitized cells.
"""

from __future__ import annotations

import io
import math
import os
from html import escape as xml_escape
from pathlib import Path
from typing import Any, Mapping, Sequence

from apps.core.spreadsheet import safe_cell
from apps.tests.titul_rasch import _safe_finite_float

_FONTS_REGISTERED = False
_FONT_REGULAR = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"


def _ensure_dejavu_fonts() -> tuple[str, str]:
    """Register bundled DejaVuSans (Regular + Bold) once for crisp Uzbek glyphs in PDF."""
    global _FONTS_REGISTERED, _FONT_REGULAR, _FONT_BOLD
    if _FONTS_REGISTERED:
        return _FONT_REGULAR, _FONT_BOLD

    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    repo_root = Path(__file__).resolve().parents[2]
    candidates_regular = [
        repo_root / "static" / "fonts" / "dejavu" / "DejaVuSans.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    candidates_bold = [
        repo_root / "static" / "fonts" / "dejavu" / "DejaVuSans-Bold.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    reg_path = next((p for p in candidates_regular if p.is_file()), None)
    bold_path = next((p for p in candidates_bold if p.is_file()), None)

    if reg_path is not None:
        pdfmetrics.registerFont(TTFont("DejaVuSans", str(reg_path)))
        _FONT_REGULAR = "DejaVuSans"
        if bold_path is not None:
            pdfmetrics.registerFont(TTFont("DejaVuSans-Bold", str(bold_path)))
            _FONT_BOLD = "DejaVuSans-Bold"
        else:
            _FONT_BOLD = "DejaVuSans"
    _FONTS_REGISTERED = True
    return _FONT_REGULAR, _FONT_BOLD


_GRADE_BADGE_COLORS: dict[str, tuple[str, str]] = {
    "A+": ("#065F46", "#D1FAE5"),
    "A": ("#047857", "#DCFCE7"),
    "B+": ("#0F766E", "#CCFBF1"),
    "B": ("#1D4ED8", "#DBEAFE"),
    "C+": ("#4338CA", "#E0E7FF"),
    "C": ("#B45309", "#FEF3C7"),
    "NC": ("#B91C1C", "#FEE2E2"),
    "Fail": ("#B91C1C", "#FEE2E2"),
}

_TOP3_ROW_TINTS: dict[int, str] = {
    1: "#FEF9C3",  # Gold tint
    2: "#F1F5F9",  # Silver tint
    3: "#FFEDD5",  # Bronze tint
}


def _bar_color_for_accuracy(acc_pct: float) -> str:
    """Color-code accuracy bar: 70%+ green, 40-70% blue, 15-40% orange, <15% red."""
    val = _safe_finite_float(acc_pct, 0.0)
    if val >= 70.0:
        return "#16A34A"  # green
    if val >= 40.0:
        return "#2563EB"  # blue
    if val >= 15.0:
        return "#EA580C"  # orange
    return "#DC2626"      # red


def _difficulty_bucket_label(acc_pct: float) -> str:
    val = _safe_finite_float(acc_pct, 0.0)
    if val < 40.0:
        return "Eng qiyin"
    if val < 70.0:
        return "O'rtachadan ortda"
    return "O'rtachadan ustun"


def _render_accuracy_bar_chart_png(item_stats: Sequence[Mapping[str, Any]]) -> bytes | None:
    """Render color-coded question accuracy bar chart using matplotlib Agg (zero Chromium)."""
    if not item_stats:
        return None
    import matplotlib

    matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt

    labels = [str(it.get("key") or idx + 1) for idx, it in enumerate(item_stats)]
    values = [max(0.0, min(100.0, _safe_finite_float(it.get("accuracy_pct"), 0.0))) for it in item_stats]
    bar_colors = [_bar_color_for_accuracy(v) for v in values]

    fig, ax = plt.subplots(figsize=(10.2, 3.5), dpi=160)
    try:
        xs = list(range(len(labels)))
        ax.bar(xs, values, color=bar_colors, edgecolor="#0F172A", linewidth=0.35, width=0.72)
        ax.set_ylim(0, 108)
        ax.set_ylabel("To'g'ri javob (%)", fontsize=9, fontweight="bold", color="#1E293B")
        ax.set_title("Savollar bo'yicha to'g'ri javoblar foizi", fontsize=11, fontweight="bold", color="#0F172A", pad=10)
        ax.axhline(70, color="#16A34A", linestyle="--", linewidth=0.7, alpha=0.55)
        ax.axhline(40, color="#EA580C", linestyle="--", linewidth=0.7, alpha=0.55)
        ax.axhline(15, color="#DC2626", linestyle=":", linewidth=0.7, alpha=0.55)
        ax.grid(axis="y", linestyle="-", alpha=0.18, color="#64748B")
        ax.set_axisbelow(True)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

        step = 1 if len(labels) <= 35 else 2
        tick_idx = xs[::step]
        ax.set_xticks(tick_idx)
        ax.set_xticklabels([labels[i] for i in tick_idx], fontsize=7 if len(labels) > 25 else 8, rotation=45 if len(labels) > 20 else 0)

        buf = io.BytesIO()
        fig.tight_layout()
        fig.savefig(buf, format="png", dpi=160)
        return buf.getvalue()
    finally:
        plt.close(fig)


def _compute_summary_kpis(results: Sequence[Mapping[str, Any]], *, score_field: str = "rasch_score") -> dict[str, float | int]:
    scores = [_safe_finite_float(r.get(score_field, r.get("percentage", 0.0)), 0.0) for r in results]
    n = len(scores)
    if n == 0:
        return {"total_students": 0, "average": 0.0, "highest": 0.0, "median": 0.0}
    avg = round(sum(scores) / n, 1)
    high = round(max(scores), 1)
    sorted_s = sorted(scores)
    mid = n // 2
    med = round(sorted_s[mid] if n % 2 == 1 else (sorted_s[mid - 1] + sorted_s[mid]) / 2.0, 1)
    return {"total_students": n, "average": avg, "highest": high, "median": med}


def generate_titul_pdf_report(
    *,
    title: str,
    subtitle: str,
    results: Sequence[Mapping[str, Any]],
    item_stats: Sequence[Mapping[str, Any]] = (),
    score_label: str = "Rasch ball (T)",
    score_field: str = "rasch_score",
) -> bytes:
    """Build the 2-Page Uzbek PDF Group Report (ReportLab + matplotlib Agg + DejaVuSans).

    Page 1+: Auto-paginated ranked table (``repeatRows=1``, colored grade badges, Top-3 highlight).
    Summary Page: 4 KPI cards (``O'quvchilar``, ``O'rtacha``, ``Eng yuqori``, ``Mediana``),
    color-coded question accuracy bar chart, and 3-column difficulty breakdown
    (``Eng qiyin``, ``O'rtachadan ortda``, ``O'rtachadan ustun``).
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        Image as RLImage,
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    font_reg, font_bold = _ensure_dejavu_fonts()
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "TitulTitle", parent=styles["Normal"], fontName=font_bold, fontSize=15.5, leading=20, textColor=colors.HexColor("#0F172A")
    )
    meta_style = ParagraphStyle(
        "TitulMeta", parent=styles["Normal"], fontName=font_reg, fontSize=9.2, leading=13, textColor=colors.HexColor("#475569")
    )
    section_style = ParagraphStyle(
        "TitulSection", parent=styles["Normal"], fontName=font_bold, fontSize=12.5, leading=16, textColor=colors.HexColor("#0F172A")
    )
    th_style = ParagraphStyle(
        "TitulTH", parent=styles["Normal"], fontName=font_bold, fontSize=8.5, leading=11, textColor=colors.white, alignment=1
    )
    td_left = ParagraphStyle(
        "TitulTDLeft", parent=styles["Normal"], fontName=font_reg, fontSize=8.5, leading=11, textColor=colors.HexColor("#0F172A")
    )
    td_center = ParagraphStyle(
        "TitulTDCenter", parent=td_left, fontName=font_bold, alignment=1
    )
    kpi_label_style = ParagraphStyle(
        "KpiLabel", parent=styles["Normal"], fontName=font_reg, fontSize=8.5, leading=11, textColor=colors.HexColor("#475569"), alignment=1
    )
    kpi_val_style = ParagraphStyle(
        "KpiVal", parent=styles["Normal"], fontName=font_bold, fontSize=17, leading=21, textColor=colors.HexColor("#0F172A"), alignment=1
    )
    col_head_style = ParagraphStyle(
        "DiffHead", parent=styles["Normal"], fontName=font_bold, fontSize=9.5, leading=12, textColor=colors.white, alignment=1
    )
    col_body_style = ParagraphStyle(
        "DiffBody", parent=styles["Normal"], fontName=font_reg, fontSize=8.5, leading=12, textColor=colors.HexColor("#1E293B")
    )

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=1.3 * cm,
        rightMargin=1.3 * cm,
        topMargin=1.2 * cm,
        bottomMargin=1.2 * cm,
    )

    story: list[Any] = []
    story.append(Paragraph(xml_escape(str(title)), title_style))
    story.append(Spacer(1, 3))
    story.append(Paragraph(xml_escape(str(subtitle)), meta_style))
    story.append(Spacer(1, 10))

    # --- PAGE 1+: Auto-paginated ranked table (repeatRows=1) ---
    table_data: list[list[Any]] = [
        [
            Paragraph("№", th_style),
            Paragraph("O'quvchi F.I.Sh.", th_style),
            Paragraph("Var.", th_style),
            Paragraph("To'g'ri / Jami", th_style),
            Paragraph("Foiz (%)", th_style),
            Paragraph(xml_escape(score_label), th_style),
            Paragraph("Daraja", th_style),
            Paragraph("O'zgarish", th_style),
        ]
    ]
    row_styles: list[tuple[Any, ...]] = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]

    if not results:
        table_data.append(
            [
                Paragraph("—", td_center),
                Paragraph("Hozircha natijalar mavjud emas.", td_left),
                Paragraph("—", td_center),
                Paragraph("0/0", td_center),
                Paragraph("0%", td_center),
                Paragraph("0.0", td_center),
                Paragraph("NC", td_center),
                Paragraph("—", td_center),
            ]
        )
    else:
        for row_idx, r in enumerate(results, start=1):
            rank = int(r.get("rank") or row_idx)
            name = xml_escape(str(r.get("student_name") or "Noma'lum"))
            variant = xml_escape(str(r.get("variant") or "1"))
            raw_c = int(r.get("raw_correct") or 0)
            tot_i = int(r.get("total_items") or 0)
            pct = _safe_finite_float(r.get("percentage"), 0.0)
            sc = _safe_finite_float(r.get(score_field, pct), 0.0)
            grade = str(r.get("grade") or "NC").strip() or "NC"
            delta = r.get("progress_delta")
            if delta is not None and math.isfinite(_safe_finite_float(delta, math.nan)):
                d_val = _safe_finite_float(delta, 0.0)
                delta_str = f"{d_val:+.1f}"
            else:
                delta_str = "—"

            fg_hex, bg_hex = _GRADE_BADGE_COLORS.get(grade, ("#334155", "#E2E8F0"))
            grade_p = Paragraph(
                f'<font color="{fg_hex}"><b>{xml_escape(grade)}</b></font>',
                td_center,
            )
            rank_prefix = "🥇 " if rank == 1 else "🥈 " if rank == 2 else "🥉 " if rank == 3 else ""

            table_data.append(
                [
                    Paragraph(f"{rank_prefix}{rank}", td_center),
                    Paragraph(name, td_left),
                    Paragraph(variant, td_center),
                    Paragraph(f"{raw_c}/{tot_i}" if tot_i else f"{raw_c}", td_center),
                    Paragraph(f"{pct:.1f}%", td_center),
                    Paragraph(f"{sc:.1f}", td_center),
                    grade_p,
                    Paragraph(delta_str, td_center),
                ]
            )

            # Top-3 highlight or zebra striping
            if rank in _TOP3_ROW_TINTS:
                row_styles.append(("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor(_TOP3_ROW_TINTS[rank])))
            elif row_idx % 2 == 0:
                row_styles.append(("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor("#F8FAFC")))
            # Colored grade badge cell background
            row_styles.append(("BACKGROUND", (6, row_idx), (6, row_idx), colors.HexColor(bg_hex)))

    col_widths = [1.8 * cm, 7.6 * cm, 1.5 * cm, 3.1 * cm, 2.7 * cm, 3.4 * cm, 2.5 * cm, 2.8 * cm]
    ranked_table = Table(table_data, colWidths=col_widths, repeatRows=1)
    ranked_table.setStyle(TableStyle(row_styles))
    story.append(ranked_table)

    # --- PAGE 2: SUMMARY PAGE (4 KPI cards + Accuracy Bar Chart + 3-column difficulty breakdown) ---
    story.append(PageBreak())
    story.append(Paragraph("Guruh tahlili va savollar statistikasi", section_style))
    story.append(Spacer(1, 8))

    kpis = _compute_summary_kpis(results, score_field=score_field)
    kpi_table = Table(
        [
            [
                Paragraph("O'quvchilar", kpi_label_style),
                Paragraph("O'rtacha", kpi_label_style),
                Paragraph("Eng yuqori", kpi_label_style),
                Paragraph("Mediana", kpi_label_style),
            ],
            [
                Paragraph(str(kpis["total_students"]), kpi_val_style),
                Paragraph(f"{kpis['average']:.1f}", kpi_val_style),
                Paragraph(f"{kpis['highest']:.1f}", kpi_val_style),
                Paragraph(f"{kpis['median']:.1f}", kpi_val_style),
            ],
        ],
        colWidths=[6.35 * cm] * 4,
    )
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 1), colors.HexColor("#F1F5F9")),
                ("BACKGROUND", (1, 0), (1, 1), colors.HexColor("#EFF6FF")),
                ("BACKGROUND", (2, 0), (2, 1), colors.HexColor("#ECFDF5")),
                ("BACKGROUND", (3, 0), (3, 1), colors.HexColor("#FEFCE8")),
                ("BOX", (0, 0), (0, 1), 0.7, colors.HexColor("#CBD5E1")),
                ("BOX", (1, 0), (1, 1), 0.7, colors.HexColor("#93C5FD")),
                ("BOX", (2, 0), (2, 1), 0.7, colors.HexColor("#6EE7B7")),
                ("BOX", (3, 0), (3, 1), 0.7, colors.HexColor("#FDE047")),
                ("TOPPADDING", (0, 0), (-1, 0), 7),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 8),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    story.append(kpi_table)
    story.append(Spacer(1, 10))

    # Color-coded question accuracy bar chart (matplotlib Agg)
    chart_png = _render_accuracy_bar_chart_png(item_stats)
    if chart_png:
        chart_img = RLImage(io.BytesIO(chart_png), width=25.4 * cm, height=8.2 * cm)
        story.append(chart_img)
        story.append(Spacer(1, 8))

    # 3-column difficulty breakdown: Eng qiyin | O'rtachadan ortda | O'rtachadan ustun
    hard_items = [it for it in item_stats if _safe_finite_float(it.get("accuracy_pct"), 0.0) < 40.0]
    below_avg_items = [it for it in item_stats if 40.0 <= _safe_finite_float(it.get("accuracy_pct"), 0.0) < 70.0]
    above_avg_items = [it for it in item_stats if _safe_finite_float(it.get("accuracy_pct"), 0.0) >= 70.0]

    def _fmt_bucket(items: list[Mapping[str, Any]]) -> str:
        if not items:
            return "—"
        ordered = sorted(items, key=lambda x: _safe_finite_float(x.get("accuracy_pct"), 0.0))
        chunks = [f"#{xml_escape(str(it.get('key')))} ({_safe_finite_float(it.get('accuracy_pct'), 0.0):.0f}%)" for it in ordered[:18]]
        extra = f" ... (+{len(ordered) - 18})" if len(ordered) > 18 else ""
        return ", ".join(chunks) + extra

    diff_table = Table(
        [
            [
                Paragraph(f"Eng qiyin (<40%) — {len(hard_items)} ta", col_head_style),
                Paragraph(f"O'rtachadan ortda (40–70%) — {len(below_avg_items)} ta", col_head_style),
                Paragraph(f"O'rtachadan ustun (70%+) — {len(above_avg_items)} ta", col_head_style),
            ],
            [
                Paragraph(_fmt_bucket(hard_items), col_body_style),
                Paragraph(_fmt_bucket(below_avg_items), col_body_style),
                Paragraph(_fmt_bucket(above_avg_items), col_body_style),
            ],
        ],
        colWidths=[8.46 * cm] * 3,
    )
    diff_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#DC2626")),
                ("BACKGROUND", (1, 0), (1, 0), colors.HexColor("#2563EB")),
                ("BACKGROUND", (2, 0), (2, 0), colors.HexColor("#16A34A")),
                ("BACKGROUND", (0, 1), (0, 1), colors.HexColor("#FEF2F2")),
                ("BACKGROUND", (1, 1), (1, 1), colors.HexColor("#EFF6FF")),
                ("BACKGROUND", (2, 1), (2, 1), colors.HexColor("#F0FDF4")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(diff_table)

    doc.build(story)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Hardened 2-Sheet Excel Report: "Natijalar" + "Savollar tahlili" + BarChart
# ---------------------------------------------------------------------------


def generate_titul_excel_report(
    *,
    title: str,
    subtitle: str,
    results: Sequence[Mapping[str, Any]],
    item_stats: Sequence[Mapping[str, Any]] = (),
    previous_scores_by_name: Mapping[str, float] | None = None,
    score_field: str = "rasch_score",
) -> bytes:
    """Build hardened 2-sheet Excel workbook (``Natijalar`` + ``Savollar tahlili``).

    Safeguards:
      - ``progress_delta`` is ALWAYS computed on raw unsanitized student names BEFORE
        ``safe_cell()`` prefixes formula-injection payloads.
      - Every written cell sanitizes ``\\t\\r\\n``, leading whitespace + ``= + - @``,
        and non-finite floats (``NaN`` / ``Inf``).
      - Live Excel formulas: ``=AVERAGE(...)``, ``=MAX(...)``, ``=MIN(...)``.
      - Embedded ``openpyxl.chart.BarChart`` on ``Savollar tahlili``.
    """
    import openpyxl
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()

    header_bg = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    alt_bg = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    summary_bg = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    font_title = Font(name="Calibri", size=14, bold=True, color="0F172A")
    font_sub = Font(name="Calibri", size=10, italic=True, color="475569")
    font_hdr = Font(name="Calibri", size=10.5, bold=True, color="FFFFFF")
    font_reg = Font(name="Calibri", size=10.5, color="1E293B")
    font_bold = Font(name="Calibri", size=10.5, bold=True, color="0F172A")
    border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    # --- Sheet 1: Natijalar ---
    ws1 = wb.active
    ws1.title = "Natijalar"
    ws1.views.sheetView[0].showGridLines = True
    ws1.merge_cells("A1:I1")
    ws1["A1"] = safe_cell(title)
    ws1["A1"].font = font_title
    ws1.merge_cells("A2:I2")
    ws1["A2"] = safe_cell(subtitle)
    ws1["A2"].font = font_sub

    headers1 = [
        "№",
        "O'quvchi F.I.Sh.",
        "Variant",
        "To'g'ri",
        "Jami",
        "Foiz (%)",
        "Rasch ball (T)",
        "Daraja",
        "O'zgarish (Δ)",
    ]
    for c_idx, h in enumerate(headers1, start=1):
        cell = ws1.cell(row=4, column=c_idx, value=h)
        cell.fill = header_bg
        cell.font = font_hdr
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    prev_lookup = {
        str(k).strip().casefold(): _safe_finite_float(v, math.nan)
        for k, v in (previous_scores_by_name or {}).items()
    }

    start_row = 5
    cur_row = start_row
    for idx, r in enumerate(results, start=1):
        raw_name = str(r.get("student_name") or "Noma'lum")
        raw_correct = int(r.get("raw_correct") or 0)
        total_items = int(r.get("total_items") or 0)
        pct = _safe_finite_float(r.get("percentage"), 0.0)
        sc = _safe_finite_float(r.get(score_field, pct), 0.0)
        grade = str(r.get("grade") or "NC")
        variant = str(r.get("variant") or "1")

        # Compute progress_delta on RAW unsanitized student_name BEFORE safe_cell()!
        delta_val: float | None = None
        if r.get("progress_delta") is not None and math.isfinite(_safe_finite_float(r.get("progress_delta"), math.nan)):
            delta_val = round(_safe_finite_float(r.get("progress_delta"), 0.0), 2)
        else:
            prev_s = prev_lookup.get(raw_name.strip().casefold())
            if prev_s is not None and math.isfinite(prev_s):
                delta_val = round(sc - prev_s, 2)

        row_vals = [
            int(r.get("rank") or idx),
            raw_name,
            variant,
            raw_correct,
            total_items,
            round(pct, 2),
            round(sc, 2),
            grade,
            delta_val if delta_val is not None else "",
        ]
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws1.cell(row=cur_row, column=c_idx, value=safe_cell(val))
            cell.font = font_bold if c_idx in (1, 7, 8) else font_reg
            cell.border = border
            if cur_row % 2 == 0:
                cell.fill = alt_bg
            cell.alignment = Alignment(
                horizontal="left" if c_idx == 2 else "center",
                vertical="center",
            )
        cur_row += 1

    end_row = cur_row - 1
    # Live Excel summary formulas (AVERAGE, MAX, MIN)
    if end_row >= start_row:
        summary_specs = [
            ("O'rtacha (AVERAGE)", "AVERAGE"),
            ("Eng yuqori (MAX)", "MAX"),
            ("Eng past (MIN)", "MIN"),
        ]
        for label, fn in summary_specs:
            ws1.cell(row=cur_row, column=2, value=label).font = font_bold
            for col_idx, col_let in ((4, "D"), (6, "F"), (7, "G")):
                c = ws1.cell(row=cur_row, column=col_idx, value=f"={fn}({col_let}{start_row}:{col_let}{end_row})")
                c.font = font_bold
                c.alignment = Alignment(horizontal="center", vertical="center")
                c.number_format = "0.00"
            for col_idx in range(1, 10):
                cell = ws1.cell(row=cur_row, column=col_idx)
                cell.fill = summary_bg
                cell.border = border
            cur_row += 1

    for col in ws1.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws1.column_dimensions[get_column_letter(col[0].column)].width = min(max(max_len + 4, 11), 38)

    # --- Sheet 2: Savollar tahlili ---
    ws2 = wb.create_sheet("Savollar tahlili")
    ws2.views.sheetView[0].showGridLines = True
    ws2.merge_cells("A1:F1")
    ws2["A1"] = safe_cell(f"{title} — Savollar tahlili")
    ws2["A1"].font = font_title

    headers2 = ["Savol", "To'g'ri", "Xato", "Jami", "Aniqlik (%)", "Qiyinlik toifasi"]
    for c_idx, h in enumerate(headers2, start=1):
        cell = ws2.cell(row=3, column=c_idx, value=h)
        cell.fill = header_bg
        cell.font = font_hdr
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    q_start = 4
    q_row = q_start
    for it in item_stats:
        acc = round(_safe_finite_float(it.get("accuracy_pct"), 0.0), 1)
        row_vals = [
            str(it.get("key") or ""),
            int(it.get("correct") or 0),
            int(it.get("wrong") or 0),
            int(it.get("total") or 0),
            acc,
            _difficulty_bucket_label(acc),
        ]
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws2.cell(row=q_row, column=c_idx, value=safe_cell(val))
            cell.font = font_reg
            cell.border = border
            if q_row % 2 == 0:
                cell.fill = alt_bg
            cell.alignment = Alignment(horizontal="center", vertical="center")
        q_row += 1

    q_end = q_row - 1
    if q_end >= q_start:
        for label, fn in (("O'rtacha", "AVERAGE"), ("Eng yuqori", "MAX"), ("Eng past", "MIN")):
            ws2.cell(row=q_row, column=1, value=label).font = font_bold
            c = ws2.cell(row=q_row, column=5, value=f"={fn}(E{q_start}:E{q_end})")
            c.font = font_bold
            c.number_format = "0.0"
            for col_idx in range(1, 7):
                cell = ws2.cell(row=q_row, column=col_idx)
                cell.fill = summary_bg
                cell.border = border
            q_row += 1

        # Embed BarChart of question accuracies
        chart = BarChart()
        chart.type = "col"
        chart.style = 10
        chart.title = "Savollar bo'yicha to'g'ri javoblar (%)"
        chart.y_axis.title = "Aniqlik (%)"
        chart.x_axis.title = "Savol"
        data_ref = Reference(ws2, min_col=5, min_row=3, max_row=q_end)
        cats_ref = Reference(ws2, min_col=1, min_row=q_start, max_row=q_end)
        chart.add_data(data_ref, titles_from_data=True)
        chart.set_categories(cats_ref)
        chart.legend = None
        chart.width = 22
        chart.height = 11
        ws2.add_chart(chart, "H3")

    for col in ws2.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws2.column_dimensions[get_column_letter(col[0].column)].width = min(max(max_len + 4, 11), 30)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
