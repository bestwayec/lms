"""Real import fixtures with the OCR provider boundary replaced in offline runs."""

import io
import shutil
import zipfile
from unittest.mock import patch
from xml.sax.saxutils import escape

import pytest
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from apps.essays.ocr import OCRResult
from apps.tests.ai_converter import convert_document_to_test_data
from apps.tests.studio_service import StudioError


def exam_text(first=1, count=1):
    return "\n".join(
        f"{number}. Sample examination question number {number}?\nA) First option\nB) Second option\nANSWER: B"
        for number in range(first, first + count)
    )


def digital_pdf(pages, questions_per_page):
    output = io.BytesIO()
    pdf = Canvas(output)
    for index in range(pages):
        text = pdf.beginText(50, 760)
        text.setLeading(14)
        for line in exam_text(index * questions_per_page + 1, questions_per_page).splitlines():
            text.textLine(line)
        pdf.drawText(text)
        pdf.showPage()
    pdf.save()
    return output.getvalue()



def diagram_pdf():
    drawing = Image.new("RGB", (220, 100), "white")
    ImageDraw.Draw(drawing).rectangle((30, 20, 190, 80), outline="black", width=4)
    document = io.BytesIO()
    pdf = Canvas(document)
    for page, count in enumerate((1, 2)):
        for index, line in enumerate(exam_text(first=1 + page, count=count).splitlines()):
            pdf.drawString(30, 780 - index * 14, line)
        pdf.drawImage(ImageReader(drawing), 50, 470, 225, 100)
        pdf.showPage()
    pdf.save()
    return document.getvalue()

def docx(text):
    output = io.BytesIO()
    paragraphs = "".join(f"<w:p><w:r><w:t>{escape(line)}</w:t></w:r></w:p>" for line in text.splitlines())
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{paragraphs}</w:body></w:document>",
        )
    return output.getvalue()


@pytest.mark.parametrize(("name", "data", "expected"), [
    ("text.pdf", digital_pdf(1, 2), 2),
    ("exam.docx", docx(exam_text(count=3)), 3),
    ("large-exam.pdf", digital_pdf(15, 8), 120),
    ("limit-exam.pdf", digital_pdf(200, 1), 200),
])
def test_documents_use_smart_builder_blocks_and_keep_last_page(name, data, expected):
    result = convert_document_to_test_data(data, name, "application/octet-stream", "english")
    assert result["questions_count"] == result["detected_answers"] == expected
    assert result["report"]["missing_answers"] == 0
    last = result["blocks"][-1]["questions"][-1]
    assert last["number"] == expected
    assert last["answer"] == "B"


def test_out_of_range_document_fails_explicitly():
    with pytest.raises(StudioError, match="pdf_too_many_pages"):
        convert_document_to_test_data(digital_pdf(201, 1), "big.pdf", "application/pdf")


def test_scanned_pdf_is_rasterized_and_recognition_returns_builder_blocks():
    if not shutil.which("pdftoppm"):
        pytest.skip("Poppler is installed in the runtime image")
    output = io.BytesIO()
    source = Image.new("RGB", (800, 600), "white")
    reference = exam_text(count=2)
    ImageDraw.Draw(source).multiline_text((30, 40), reference, fill="black")
    source.save(output, format="PDF")

    def transcribe(images):
        assert len(images) == 1
        with Image.open(io.BytesIO(images[0])) as page:
            assert page.format == "JPEG"
            assert max(page.size) <= 1800
        return OCRResult(text=reference)

    with patch("apps.tests.ai_converter.converter_capabilities", return_value={"scanned_pdf_ocr": True}),          patch("apps.tests.ai_converter._transcribe_pages", side_effect=transcribe):
        result = convert_document_to_test_data(output.getvalue(), "scanned.pdf", "application/pdf")
    assert result["source"]["kind"] == "pdf"
    assert result["questions_count"] == 2
    assert {"code": "ocr_review"} in result["warnings"]


def test_scan_without_provider_has_explicit_unavailable_error(settings):
    from apps.essays.ocr import OCRUnavailable

    settings.CONVERTER_OCR_PROVIDER = "disabled"
    settings.ESSAY_OCR_PROVIDER = ""
    image = io.BytesIO()
    Image.new("RGB", (200, 200), "white").save(image, format="PNG")
    with pytest.raises(OCRUnavailable):
        convert_document_to_test_data(image.getvalue(), "image.png", "image/png")


@pytest.mark.parametrize(("filename", "format", "mime"), [
    ("printed.png", "PNG", "image/png"),
    ("printed.pdf", "PDF", "application/pdf"),
])
def test_recognizes_printed_image_and_scan_without_a_network_provider(filename, format, mime, settings):
    from apps.essays.ocr import TesseractProvider

    if not TesseractProvider().is_available() or (format == "PDF" and not shutil.which("pdftoppm")):
        pytest.skip("Local OCR tools are installed in the production container")
    settings.CONVERTER_OCR_PROVIDER = "tesseract"
    image = Image.new("RGB", (1200, 860), "white")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 39)
    except OSError:
        pytest.skip("DejaVu font is installed in the production container")
    ImageDraw.Draw(image).multiline_text((60, 60), exam_text(count=2), fill="black", font=font, spacing=14)
    output = io.BytesIO()
    image.save(output, format)
    result = convert_document_to_test_data(output.getvalue(), filename, mime, "english")
    assert result["questions_count"] == result["detected_answers"] == 2
    assert all(q["answer"] == "B" for b in result["blocks"] for q in b["questions"])


def test_pdf_numbered_columns_use_reading_order_and_continuation():
    stream = io.BytesIO()
    pdf = Canvas(stream)
    left = ("21. What increases with heat?", "A) Temperature", "B) Distance", "ANSWER: A",
            "22. Which tool measures time?", "A) Scale", "B) Clock", "ANSWER: B")
    right = ("23. What is a closed circuit?", "A) A complete path", "B) An open path", "ANSWER: A",
             "24. Which quantity is measured", "in seconds?")
    for index, (a, b) in enumerate(zip(left, (*right, "", ""), strict=True)):
        pdf.drawString(40, 750 - index * 20, a)
        if b:
            pdf.drawString(318, 750 - index * 20, b)
    pdf.showPage()
    for index, line in enumerate(("A) Mass", "B) Time", "ANSWER: B")):
        pdf.drawString(40, 750 - index * 20, line)
    pdf.save()
    output = convert_document_to_test_data(stream.getvalue(), "columns.pdf", "application/pdf", mode="quick")
    questions = [question for block in output["blocks"] for question in block["questions"]]
    assert [(q["number"], q["answer"], q["source_page"]) for q in questions] == [
        (21, "A", 1), (22, "B", 1), (23, "A", 1), (24, "B", 1),
    ]
    assert questions[-1]["options"] == ["Mass", "Time"]
    assert questions[-1]["text"] == "Which quantity is measured\nin seconds?"
