"""Benchmark the current checkout against the same synthetic exam corpus."""

import argparse
import io
import json
import resource
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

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
    image = Image.new("RGB", (1500, 900), "white")
    font = ImageFont.truetype("DejaVuSans.ttf", 44)
    ImageDraw.Draw(image).multiline_text((50, 55), exam_text(count=2), fill="black", font=font, spacing=14)
    for fmt in ("PNG", "PDF"):
        buffer = io.BytesIO()
        image.save(buffer, fmt)
        yield f"printed-scan.{fmt.lower()}", buffer.getvalue(), {1: "B", 2: "B"}, []


def main():
    import django

    django.setup()
    from apps.tests.ai_converter import convert_document_to_test_data

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    results = []
    for name, data, expected, literals in corpus():
        start = time.perf_counter()
        error = ""
        try:
            result = convert_document_to_test_data(data, name, "", "uzbek")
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
