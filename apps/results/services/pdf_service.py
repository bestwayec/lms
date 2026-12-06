"""
PDF Certificate Generator — ReportLab based.

Generates professional A4 landscape certificates with:
    - Decorative border and header
    - Student name, course title, score percentage
    - Certificate number and date
    - QR code for verification
    - Official branding elements

Architecture:
    - Single Responsibility: only generates PDF bytes.
    - Does NOT handle model saves — caller is responsible.
    - QR code links to /api/certificates/verify/{number}/ for authenticity check.
"""

from __future__ import annotations

from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape


# ReportLab imports
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    Image,
)

# QR code generation
try:
    import qrcode

    HAS_QRCODE = True
except ImportError:
    HAS_QRCODE = False


# ---------------------------------------------------------------------------
# Color palette
# ---------------------------------------------------------------------------


class CertificateColors:
    """Professional certificate color scheme."""

    PRIMARY = colors.HexColor("#1a365d")  # Dark navy
    SECONDARY = colors.HexColor("#2c5282")  # Medium blue
    ACCENT = colors.HexColor("#d69e2e")  # Gold
    LIGHT_BG = colors.HexColor("#f7fafc")  # Light gray
    TEXT_DARK = colors.HexColor("#1a202c")  # Near black
    TEXT_LIGHT = colors.HexColor("#718096")  # Gray
    BORDER = colors.HexColor("#e2e8f0")  # Light border
    SUCCESS = colors.HexColor("#38a169")  # Green
    DECORATIVE = colors.HexColor("#bee3f8")  # Light blue


# ---------------------------------------------------------------------------
# Unicode TrueType Font Registration (Uzbek Latin ʻ/ʼ/‘/’ & Cyrillic ў/қ/ғ/ҳ)
# ---------------------------------------------------------------------------

_UNICODE_FONTS_READY = False
_FONT_REGULAR = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"


def ensure_unicode_fonts() -> tuple[str, str]:
    """Register DejaVuSans TTF fonts once for full Uzbek/Cyrillic PDF rendering."""
    global _UNICODE_FONTS_READY, _FONT_REGULAR, _FONT_BOLD
    if _UNICODE_FONTS_READY:
        return _FONT_REGULAR, _FONT_BOLD
    _UNICODE_FONTS_READY = True
    try:
        from pathlib import Path
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        candidates = [
            (
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            ),
            (
                Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
                Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
            ),
        ]
        for reg_path, bold_path in candidates:
            if reg_path.exists() and bold_path.exists():
                pdfmetrics.registerFont(TTFont("GrandecSans", str(reg_path)))
                pdfmetrics.registerFont(TTFont("GrandecSans-Bold", str(bold_path)))
                pdfmetrics.registerFontFamily(
                    "GrandecSans",
                    normal="GrandecSans",
                    bold="GrandecSans-Bold",
                    italic="GrandecSans",
                    boldItalic="GrandecSans-Bold",
                )
                _FONT_REGULAR = "GrandecSans"
                _FONT_BOLD = "GrandecSans-Bold"
                break
    except Exception:
        _FONT_REGULAR = "Helvetica"
        _FONT_BOLD = "Helvetica-Bold"
    return _FONT_REGULAR, _FONT_BOLD


# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------


def _get_styles() -> dict[str, ParagraphStyle]:
    """Certificate uchun matn uslublari."""
    font_regular, font_bold = ensure_unicode_fonts()
    styles = getSampleStyleSheet()

    return {
        "title": ParagraphStyle(
            "CertTitle",
            parent=styles["Title"],
            fontName=font_bold,
            fontSize=26,
            leading=32,
            textColor=CertificateColors.PRIMARY,
            spaceAfter=6,
            alignment=1,  # CENTER
        ),
        "subtitle": ParagraphStyle(
            "CertSubtitle",
            parent=styles["Normal"],
            fontName=font_bold,
            fontSize=12,
            leading=16,
            textColor=CertificateColors.SECONDARY,
            spaceAfter=4,
            alignment=1,
        ),
        "student_name": ParagraphStyle(
            "StudentName",
            parent=styles["Title"],
            fontName=font_bold,
            fontSize=22,
            leading=28,
            textColor=CertificateColors.ACCENT,
            spaceBefore=10,
            spaceAfter=10,
            alignment=1,
        ),
        "body": ParagraphStyle(
            "CertBody",
            parent=styles["Normal"],
            fontName=font_regular,
            fontSize=11,
            leading=16,
            textColor=CertificateColors.TEXT_DARK,
            alignment=1,
        ),
        "detail": ParagraphStyle(
            "CertDetail",
            parent=styles["Normal"],
            fontName=font_regular,
            fontSize=9.5,
            leading=13,
            textColor=CertificateColors.TEXT_LIGHT,
            alignment=1,
        ),
        "footer": ParagraphStyle(
            "CertFooter",
            parent=styles["Normal"],
            fontName=font_regular,
            fontSize=8,
            leading=11,
            textColor=CertificateColors.TEXT_LIGHT,
            alignment=1,
        ),
        "score": ParagraphStyle(
            "CertScore",
            parent=styles["Title"],
            fontName=font_bold,
            fontSize=30,
            leading=36,
            textColor=CertificateColors.SUCCESS,
            alignment=1,
        ),
    }


# ---------------------------------------------------------------------------
# QR Code generator
# ---------------------------------------------------------------------------


def _generate_qr_code(url: str, size: int = 100) -> Any:
    """
    QR kod generatsiya qilish.

    Args:
        url: QR kod ichidagi URL (verify endpoint).
        size: QR kod hajmi (pixel).

    Returns:
        ReportLab Image object yoki None.
    """
    if not HAS_QRCODE:
        return None

    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)

    img = qr.make_image(fill_color="black", back_color="white")

    # BytesIO ga saqlash
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)

    return Image(buffer, width=size, height=size)


# ---------------------------------------------------------------------------
# Main PDF generator
# ---------------------------------------------------------------------------


def generate_certificate_pdf(
    certificate_number: str,
    student_full_name: str,
    course_title: str,
    test_title: str,
    percentage: float,
    issued_at: Any,
    verify_url: str,
    *,
    rash_level: str = "",
    subject: str = "uzbek",
) -> bytes:
    """
    Professional PDF sertifikat generatsiya qilish.

    Args:
        certificate_number: Noyob raqam (LMS-2026-000042).
        student_full_name: O'quvchining to'liq ismi.
        course_title: Kurs nomi.
        test_title: Test nomi.
        percentage: Olingan foiz (0-100).
        issued_at: Berilgan sana.
        verify_url: Tekshirish URL'i (QR code uchun).

    Returns:
        PDF faylning byte content.
    """
    from apps.tests.rash_subjects import subject_certificate_subtitle

    buffer = BytesIO()

    # -- Document setup -----------------------------------------------------
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=2 * cm,
        leftMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
    )

    styles = _get_styles()
    elements: list[Any] = []

    # -- Decorative top line ------------------------------------------------
    elements.append(Spacer(1, 0.5 * cm))

    # -- Header: "CERTIFICATE OF COMPLETION" --------------------------------
    elements.append(
        Paragraph(
            "GRANDEC MOCK SERTIFIKATI" if rash_level else "SERTIFIKAT",
            styles["title"],
        )
    )
    elements.append(
        Paragraph(
            subject_certificate_subtitle(subject) if rash_level else "O‘QUVNI TAMOMLASH HAQIDA",
            styles["subtitle"],
        )
    )

    elements.append(Spacer(1, 0.7 * cm))

    # -- Decorative separator -----------------------------------------------
    separator_data = [["", "", ""]]
    separator_table = Table(separator_data, colWidths=[6 * cm, 4 * cm, 6 * cm])
    separator_table.setStyle(
        TableStyle(
            [
                ("LINEABOVE", (1, 0), (1, 0), 2, CertificateColors.ACCENT),
                ("LINEBELOW", (1, 0), (1, 0), 2, CertificateColors.ACCENT),
            ]
        )
    )
    elements.append(separator_table)

    elements.append(Spacer(1, 0.45 * cm))

    # -- Body text ----------------------------------------------------------
    elements.append(
        Paragraph(
            "Ushbu sertifikat quyidagi o‘quvchiga beriladi:",
            styles["body"],
        )
    )

    elements.append(Spacer(1, 0.25 * cm))

    # -- Student name (large, gold) -----------------------------------------
    elements.append(
        Paragraph(
            f"<b>{escape(student_full_name)}</b>",
            styles["student_name"],
        )
    )

    elements.append(Spacer(1, 0.25 * cm))

    # -- Course details -----------------------------------------------------
    elements.append(
        Paragraph(
            "GRANDEC ichki RASH sinov imtihonini muvaffaqiyatli yakunladi"
            if rash_level
            else f'"{escape(course_title)}" kursini muvaffaqiyatli tamomladi',
            styles["body"],
        )
    )
    elements.append(
        Paragraph(
            f"Imtihon: {escape(test_title)}",
            styles["body"],
        )
    )

    elements.append(Spacer(1, 0.65 * cm))

    # -- Score display (centered) -------------------------------------------
    score_data = [
        [Paragraph(
            f"<b>{percentage:.2f} / 100 · {escape(rash_level)}</b>" if rash_level else f"<b>{percentage:.1f}%</b>",
            styles["score"],
        )],
        [Paragraph(
            "Kalibratsiyalangan mock ball va daraja" if rash_level else "Olingan ball",
            styles["detail"],
        )],
    ]
    score_table = Table(score_data, colWidths=[14 * cm])
    score_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BACKGROUND", (0, 0), (-1, -1), CertificateColors.LIGHT_BG),
                ("BOX", (0, 0), (-1, -1), 1, CertificateColors.BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(score_table)

    elements.append(Spacer(1, 0.8 * cm))

    # -- Footer: certificate number + date + QR ----------------------------
    footer_data = [
        [
            Paragraph(
                f"<b>Sertifikat raqami:</b><br/>{escape(certificate_number)}",
                styles["detail"],
            ),
            Paragraph(
                f"<b>Berilgan sana:</b><br/>{issued_at.strftime('%d.%m.%Y')}",
                styles["detail"],
            ),
            _generate_qr_code(verify_url, size=80)
            or Paragraph(
                "[QR Code]",
                styles["detail"],
            ),
        ],
    ]
    footer_table = Table(footer_data, colWidths=[6 * cm, 6 * cm, 4 * cm])
    footer_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEABOVE", (0, 0), (-1, 0), 1, CertificateColors.BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(footer_table)

    # -- Verification note & explicit mock disclaimer -----------------------
    elements.append(Spacer(1, 0.4 * cm))
    elements.append(
        Paragraph(
            f"Haqiqiylikni tekshirish: {escape(verify_url)}",
            styles["footer"],
        )
    )
    if rash_level:
        elements.append(
            Paragraph(
                "ESLATMA: Ushbu hujjat GRANDEC ichki mock baholash sertifikati hisoblanadi va rasmiy davlat (UZBMB) sertifikati emas.",
                styles["footer"],
            )
        )
    else:
        elements.append(
            Paragraph(
                "GRANDEC — Online Test & Learning Management System",
                styles["footer"],
            )
        )

    # -- Build PDF ----------------------------------------------------------
    doc.build(elements)

    # bytes qaytarish
    buffer.seek(0)
    return buffer.getvalue()
