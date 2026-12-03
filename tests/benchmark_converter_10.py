"""Benchmark the current checkout against the same synthetic exam corpus."""

import argparse
import io
import json
import resource
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from tests.import_fixtures import ONA_TILI, csv_bytes, docx_bytes, xlsx_bytes


def corpus():
    from tests.test_next93_document_converter import digital_pdf, exam_text

    for count, pages in ((10, 2), (40, 8), (100, 20), (240, 48)):
        yield f"digital-{count}.pdf", digital_pdf(pages, count // pages), {n: "B" for n in range(1, count + 1)}, []
    keys = {i: value[2] for i, value in enumerate(ONA_TILI, 1)}
    yield "uzbek-latin.docx", docx_bytes(), keys, ["O‘tkan kunlar"]
    yield "uzbek-latin.xlsx", xlsx_bytes(), keys, ["O‘tkan kunlar"]
    yield "uzbek-latin.csv", csv_bytes(), keys, ["O‘tkan kunlar"]
    yield "uzbek-cyrillic.txt", "1. Савол матни?\nА) Тошкент\nБ) Самарқанд\nЖавоб: Б".encode(), {1: "B"}, ["Тошкент"]
    yield "formulas.txt", "1. H₂SO₄ ↔ H⁺ + HSO₄⁻?\nA) Aqueous\nB) Solid\nANSWER: A".encode(), {1: "A"}, ["H₂SO₄", "HSO₄⁻"]
    yield "missing-key.docx", docx_bytes("1. A question without its key?\nA) First\nB) Second"), {1: ""}, []
    yield "separate-key.txt", b"1. Select an option.\nA) First\nB) Second", {1: "B"}, []
    image = Image.new("RGB", (1500, 900), "white")
    font = ImageFont.truetype("DejaVuSans.ttf", 44)
    ImageDraw.Draw(image).multiline_text((50, 55), exam_text(count=2), fill="black", font=font, spacing=14)
    for fmt in ("PNG", "PDF"):
        buffer = io.BytesIO()
        image.save(buffer, fmt)
        yield f"printed-scan.{fmt.lower()}", buffer.getvalue(), {1: "B", 2: "B"}, []
    buffer = io.BytesIO()
    image.resize((620, 375)).filter(ImageFilter.GaussianBlur(1.2)).save(buffer, "JPEG", quality=24)
    yield "low-quality-scan.jpg", buffer.getvalue(), {1: "B", 2: "B"}, []
    drawing = Image.new("RGB", (1400, 740), "white")
    canvas = ImageDraw.Draw(drawing)
    canvas.multiline_text((40, 30), "1. Which label identifies the nucleus?\nA) Alpha\nB) Beta\nANSWER: B",
                          font=font, fill="black", spacing=10)
    canvas.ellipse((550, 290, 1070, 690), outline="black", width=8)
    canvas.ellipse((670, 365, 810, 505), outline="black", width=6)
    canvas.line((740, 420, 870, 330), fill="black", width=5)
    canvas.text((900, 310), "Beta", font=font, fill="black")
    buffer = io.BytesIO()
    drawing.save(buffer, "PDF")
    yield "biology-diagram.pdf", buffer.getvalue(), {1: "B"}, ["nucleus"]
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(digital_pdf(1, 1))))
    second = Image.new("RGB", (1500, 750), "white")
    ImageDraw.Draw(second).multiline_text((50, 55), exam_text(first=2), fill="black", font=font, spacing=14)
    buffer = io.BytesIO()
    second.save(buffer, "PDF")
    writer.append(PdfReader(buffer))
    combined = io.BytesIO()
    writer.write(combined)
    yield "mixed-digital-scan.pdf", combined.getvalue(), {1: "B", 2: "B"}, []


def main():
    import django

    django.setup()
    from apps.tests.ai_converter import convert_document_to_test_data
    try:
        from apps.tests.converter_batch import answer_key, combine_converted
    except ModuleNotFoundError as exc:
        if exc.name != "apps.tests.converter_batch":
            raise
        combine_converted = None

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    results = []
    for name, data, expected, literals in corpus():
        start = time.perf_counter()
        error = ""
        try:
            result = convert_document_to_test_data(data, name, "", "uzbek")
            if name == "separate-key.txt" and combine_converted:
                result = combine_converted([result], key=answer_key(b"1,B\n", "separate-key.csv"))
            questions = [question for block in result["blocks"] for question in block["questions"]]
        except Exception as exc:
            questions = []
            error = getattr(exc, "code", type(exc).__name__)
        observed = {item["number"]: item["answer"] for item in questions}
        matched = observed.keys() & expected.keys()
        text = " ".join(f"{item['text']} {' '.join(item.get('options', []))}" for item in questions)
        results.append({
            "fixture": name, "expected": len(expected), "extracted": len(questions),
            "matching_numbers": len(matched), "keys_correct": sum(observed[n] == expected[n] for n in matched),
            "literals_preserved": sum(literal in text for literal in literals), "literals_expected": len(literals),
            "elapsed_ms": round((time.perf_counter() - start) * 1000), "error": error,
        })
    data = json.dumps({"peak_process_rss_kb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, "fixtures": results}, indent=2)
    if args.output:
        args.output.write_text(data + "\n")
    else:
        print(data)


if __name__ == "__main__":
    main()
