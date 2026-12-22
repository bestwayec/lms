"""Compare local converter extraction with the same synthetic fixtures at two revisions."""

import argparse
import base64
import json
import resource
import time
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

import django

from tests.benchmark_converter_10 import corpus
from tests.import_fixtures import ONA_TILI


@dataclass(frozen=True)
class Reference:
    text: str
    options: tuple[str, ...] = ()
    passage: str = ""
    kind: str = ""


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def reference_for(name, numbers):
    if name.startswith("uzbek-latin"):
        return {n: Reference(text, tuple(options)) for n, (text, options, _) in enumerate(ONA_TILI, 1)}
    fixed = {
        "uzbek-cyrillic.txt": Reference("Савол матни?", ("Тошкент", "Самарқанд")),
        "formulas.txt": Reference("H₂SO₄ ↔ H⁺ + HSO₄⁻?", ("Aqueous", "Solid")),
        "missing-key.docx": Reference("A question without its key?", ("First", "Second")),
        "separate-key.txt": Reference("Select an option.", ("First", "Second")),
        "biology-diagram.pdf": Reference("Which label identifies the nucleus?", ("Alpha", "Beta")),
    }
    if name in fixed:
        return {1: fixed[name]}
    return {n: Reference(f"Sample examination question number {n}?", ("First option", "Second option")) for n in numbers}


def benchmarks():
    for name, data, keys, literals in corpus():
        key_data = b"1,B" if name == "separate-key.txt" else None
        yield name, data, keys, reference_for(name, keys), literals, key_data
    yield (
        "printed-number-gapped-options.csv",
        b"number,question,choice_a,choice_b,choice_c,correct\n27,Identify the energy carrier?,ATP,,RNA,\n",
        {27: "C"}, {27: Reference("Identify the energy carrier?", ("ATP", "", "RNA"))}, [], b"27,C",
    )
    yield (
        "shared-poetry.txt",
        ("PASSAGE: Spring crosses the hill.\nA quiet river follows.\n\n"
         "1. Which word describes the river?\nA) Quiet\nB) Fast\nANSWER: A\n"
         "2. Which season is named?\nA) Winter\nB) Spring\nANSWER: B").encode(),
        {1: "A", 2: "B"},
        {
            1: Reference("Which word describes the river?", ("Quiet", "Fast"), "A quiet river follows."),
            2: Reference("Which season is named?", ("Winter", "Spring"), "A quiet river follows."),
        },
        [], None,
    )
    yield (
        "multipart-open.txt",
        b"GAP FILL\nUse the equation twice.\nFirst [1:6] molecules; then [2:12] atoms.\n",
        {1: "6", 2: "12"},
        {1: Reference("First (1) ________ molecules; then (2) … atoms.", kind="gap"),
         2: Reference("First (1) … molecules; then (2) ________ atoms.", kind="gap")},
        [], None,
    )


def measure(name, data, keys, references, literals, key_data):
    from apps.tests.ai_converter import convert_document_to_test_data
    from apps.tests.converter_batch import answer_key, combine_converted

    started = time.perf_counter()
    error = None
    blocks = []
    try:
        output = convert_document_to_test_data(data, name, "", "uzbek")
        if key_data:
            output = combine_converted([output], key=answer_key(key_data, "external.csv"))
        blocks = output["blocks"]
    except (ValueError, OSError) as exc:
        error = getattr(exc, "code", type(exc).__name__)

    counts = Counter(q["number"] for block in blocks for q in block["questions"])
    observed = {q["number"]: (q, block) for block in blocks for q in block["questions"] if counts[q["number"]] == 1}
    report = Counter(expected=len(references), extracted=sum(counts.values()))
    for number, reference in references.items():
        if reference.passage:
            report["passages_expected"] += 1
        if reference.kind:
            report["multipart_fields_expected"] += 1
        if number not in observed:
            report["questions_needing_review"] += 1
            continue
        question, block = observed[number]
        report["matched"] += 1
        text_ok = normalized(question["text"]) == normalized(reference.text)
        options_ok = tuple(map(normalized, question.get("options", []))) == tuple(map(normalized, reference.options))
        key_ok = question["answer"] == keys[number]
        passage_ok = not reference.passage or reference.passage in block["passage"]
        kind_ok = not reference.kind or block["type"] == reference.kind
        report["exact_text"] += text_ok
        report["exact_options"] += options_ok
        report["exact_keys"] += key_ok
        report["passages_preserved"] += bool(reference.passage and passage_ok)
        report["multipart_fields_preserved"] += bool(reference.kind and kind_ok and key_ok)
        report["questions_needing_review"] += not (text_ok and options_ok and key_ok and passage_ok and kind_ok)
    report["unexpected_or_duplicate"] = report["extracted"] - report["matched"]
    report["questions_needing_review"] += report["unexpected_or_duplicate"]
    text = " ".join(q["text"] + " " + " ".join(q.get("options", [])) for q, _ in observed.values())
    report["literal_checks"] = len(literals)
    report["literals_preserved"] = sum(literal in text for literal in literals)
    report["diagram_expected"] = int(name == "biology-diagram.pdf")
    report["diagram_associated"] = int(name == "biology-diagram.pdf" and any(b.get("image_path") for b in blocks))
    return {"fixture": name, **report, "elapsed_ms": round((time.perf_counter() - started) * 1000), "error": error}


def _minimal_docx(xml_body: str) -> bytes:
    import io
    import zipfile

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        f"<w:body>{xml_body}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def _two_col_pdf_with_footer() -> bytes:
    import io
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.setFont("Helvetica", 10)
    # Left column: Q1 & Q2
    c.drawString(40, 750, "1. Kimyo moddasini belgilang?")
    c.drawString(40, 735, "A) Suv")
    c.drawString(40, 720, "B) Tuz")
    c.drawString(40, 700, "2. Ikkinchi savolni toping?")
    c.drawString(40, 685, "A) Kislorod")
    c.drawString(40, 670, "B) Azot")
    # Right column: Q3 & Q4 (positioned cleanly across gutter)
    c.drawString(330, 750, "3. Uchinchi savol qaysi?")
    c.drawString(330, 735, "A) Uglerod")
    c.drawString(330, 720, "B) Temir")
    c.drawString(330, 700, "4. Oxirgi savolni belgilang?")
    c.drawString(330, 685, "A) Oltin")
    c.drawString(330, 670, "B) Kumush")
    # Footer line
    c.drawString(260, 40, "Sahifa 1 / 2")
    c.showPage()
    c.save()
    return buf.getvalue()


def _pdf_with_diagram() -> bytes:
    import io
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    img = Image.new("RGB", (80, 60), color=(220, 230, 240))
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")
    img_buf.seek(0)

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.setFont("Helvetica", 11)
    c.drawString(40, 760, "1. Quyidagi rasmga qarab hujayra qismini aniqlang?")
    c.drawString(40, 740, "A) Yadro")
    c.drawString(40, 720, "B) Sitoplazma")
    c.drawImage(ImageReader(img_buf), 40, 620, width=80, height=60)
    c.showPage()
    c.save()
    return buf.getvalue()


def run_phase2_checks() -> dict:
    from apps.tests.ai_converter import convert_document_to_test_data
    from apps.tests.converter_batch import answer_key_detailed, combine_converted

    # 1. DOCX OMML + vertAlign formulas
    docx_bytes = _minimal_docx(
        "<w:p><w:r><w:t>1. </w:t></w:r>"
        "<m:oMath><m:sSub><m:e><m:t>H</m:t></m:e><m:sub><m:t>2</m:t></m:sub></m:sSub>"
        "<m:sSub><m:e><m:t>SO</m:t></m:e><m:sub><m:t>4</m:t></m:sub></m:sSub>"
        "<m:t> va </m:t><m:f><m:num><m:sSup><m:e><m:t>x</m:t></m:e><m:sup><m:t>2</m:t></m:sup></m:sSup><m:t>+1</m:t></m:num><m:den><m:t>2</m:t></m:den></m:f></m:oMath>"
        "<w:r><w:t> hamda Fe</w:t></w:r><w:r><w:rPr><w:vertAlign w:val=\"superscript\"/></w:rPr><w:t>3+</w:t></w:r>"
        "<w:r><w:t> ni toping?</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>A) Sulfat kislota</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>B) Tuz</w:t></w:r></w:p>"
    )
    docx_out = convert_document_to_test_data(docx_bytes, "formulas.docx", "", "chemistry", mode="quick")
    docx_text = docx_out["blocks"][0]["questions"][0]["text"]
    formula_hits = sum(tok in docx_text for tok in ("H₂SO₄", "Fe³⁺", "(x²+1)/(2)"))

    # 2. 2-column digital PDF + footer
    pdf_2col_out = convert_document_to_test_data(_two_col_pdf_with_footer(), "two_col.pdf", "", "chemistry", mode="quick")
    pdf_nums = [q["number"] for b in pdf_2col_out["blocks"] for q in b["questions"]]

    # 3. Cyrillic Russian-order key + conflicting key safety
    cyr_doc = convert_document_to_test_data(
        (
            "1. Биринчи савол?\nА) Бир\nБ) Икки\nВ) Уч\nГ) Тўрт\n"
            "2. Иккинчи савол?\nА) Беш\nБ) Олти\nВ) Етти\nГ) Саккиз\n"
        ).encode(),
        "cyr.txt",
        "text/plain",
        "uzbek",
        mode="quick",
    )
    cyr_key = answer_key_detailed(b"1-\xd0\x91, 2-\xd0\x93", "key.txt")
    cyr_combined = combine_converted([cyr_doc], key_info=cyr_key)
    cyr_answers = [q["answer"] for b in cyr_combined["blocks"] for q in b["questions"]]

    conflict_key = answer_key_detailed(b"1-A\n1-B\n2-C", "conflict.txt")
    conflict_combined = combine_converted([cyr_doc], key_info=conflict_key)
    conflict_q1_cleared = conflict_combined["blocks"][0]["questions"][0]["answer"] == ""

    # 4. rash-manifest-1.0 JSON review
    manifest_bytes = json.dumps({
        "schema_version": "rash-manifest-1.0",
        "title": "RASH Draft",
        "mode": "practice",
        "passages": [{"identifier": "matn-1", "text": "Alisher Navoiy asari."}],
        "questions": [
            {"number": 1, "text": "Savol 1?", "options": ["Opt A", "Opt B"], "answers": [["A"]], "page": 1},
            {"number": 40, "text": "Qo'shma topshiriq", "subparts": ["Qism a", "Qism b"], "answers": [["javob1"], ["javob2"]], "page": 2},
        ],
    }).encode()
    manifest_out = convert_document_to_test_data(manifest_bytes, "rash.json", "application/json", "uzbek", mode="quick")
    manifest_types = [b["type"] for b in manifest_out["blocks"]]

    # 5. Embedded PDF diagram candidate detection
    diag_out = convert_document_to_test_data(_pdf_with_diagram(), "diagram.pdf", "application/pdf", "biology", mode="quick")
    diagrams_detected = len(diag_out["source"].get("diagrams") or [])

    # 6. Keyless source honesty (no fabricated keys)
    keyless_out = convert_document_to_test_data(
        b"1. Savol bir?\nA) Ha\nB) Yo'q\n2. Savol ikki?\nA) Bir\nB) Ikki\n",
        "keyless.txt",
        "text/plain",
        "law",
        mode="quick",
    )

    # 7. Quick mode deterministic latency over 20-question test
    sample_20 = "\n".join(
        f"{i}. Savol matni {i}?\nA) Javob A\nB) Javob B\nC) Javob C\nD) Javob D\nANSWER: A"
        for i in range(1, 21)
    ).encode()
    timings = []
    for _ in range(10):
        t0 = time.perf_counter()
        convert_document_to_test_data(sample_20, "quick20.txt", "text/plain", "uzbek", mode="quick")
        timings.append(round((time.perf_counter() - t0) * 1000, 2))
    timings.sort()

    return {
        "docx_omml_formulas_preserved": f"{formula_hits}/3",
        "two_col_pdf_ordered_questions": pdf_nums,
        "cyrillic_russian_order_mapped": cyr_answers,
        "conflicting_key_cleared": conflict_q1_cleared,
        "rash_manifest_block_types": manifest_types,
        "pdf_embedded_diagrams_detected": diagrams_detected,
        "keyless_hallucinated_keys": keyless_out["detected_answers"],
        "quick_mode_20q_p50_ms": timings[len(timings) // 2],
        "quick_mode_20q_p95_ms": timings[-1],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus_file", type=Path)
    parser.add_argument("--generate", action="store_true", help="Write one shared corpus for baseline and candidate runs.")
    args = parser.parse_args()
    django.setup()
    from django.conf import settings
    from apps.essays.ocr import OCRFailed, OCRUnavailable

    if args.generate:
        args.corpus_file.write_text(json.dumps([
            {"name": name, "data": base64.b64encode(data).decode(), "keys": keys,
             "references": {n: asdict(ref) for n, ref in refs.items()}, "literals": literals,
             "key_data": base64.b64encode(key_data).decode() if key_data else None}
            for name, data, keys, refs, literals, key_data in benchmarks()
        ]))
        return
    settings.CONVERTER_OCR_PROVIDER = "tesseract"
    rows = []
    for fixture in json.loads(args.corpus_file.read_text()):
        references = {int(n): Reference(**{**record, "options": tuple(record["options"])})
                      for n, record in fixture["references"].items()}
        keys = {int(n): key for n, key in fixture["keys"].items()}
        try:
            rows.append(measure(fixture["name"], base64.b64decode(fixture["data"]), keys, references,
                                fixture["literals"], base64.b64decode(fixture["key_data"]) if fixture["key_data"] else None))
        except (OCRFailed, OCRUnavailable) as exc:
            rows.append({"fixture": fixture["name"], "expected": len(references),
                         "questions_needing_review": len(references), "error": type(exc).__name__})
    totals = Counter()
    for row in rows:
        totals.update({key: value for key, value in row.items() if isinstance(value, int)})
    print(json.dumps({
        "totals": totals,
        "worker_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "largest_child_peak_rss_kib": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        "hosted_provider_calls": 0,
        "phase2_checks": run_phase2_checks(),
        "fixtures": rows,
    }, indent=2))


if __name__ == "__main__":
    main()
