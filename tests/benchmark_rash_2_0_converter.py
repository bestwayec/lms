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
        "fixtures": rows,
    }, indent=2))


if __name__ == "__main__":
    main()
