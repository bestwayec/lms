"""Convert source documents to Smart Builder blocks for teacher review."""

from __future__ import annotations

import shutil
import subprocess
import time
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import transaction

from apps.core.ai_health import ALERT_AFTER, record_ai_failure, record_ai_success
from apps.essays import ocr
from apps.tests.import_extract import MIN_TEXT_CHARS_PER_PAGE, Extracted, ImportError_
from apps.tests.mock_service import _get_or_create_mock_course, generate_unique_mock_code
from apps.tests.models import Choice, Question, ReadingPassage, Test
from apps.tests.studio_service import import_test_file

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_SCANNED_PAGES = 8
IMAGE_FORMATS = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
DOCUMENT_FORMATS = {".pdf", ".docx", ".pptx", ".txt", ".csv", ".tsv", ".xlsx", ".json"}
CONVERTER_MODES = {"auto", "quick", "ocr", "vision"}
VISION_FEATURE = "converter_vision"
VISION_COOLDOWN_KEY = "converter:vision_cooldown"
VISION_COOLDOWN = 120
VISION_TIMEOUT = 35


class ConverterError(Exception):
    """The document could not be turned into real questions."""

    user_message = (
        "Hujjatdan savollarni aniqlab bo'lmadi. Aniqroq rasm yoki matnli PDF yuklang "
        "yoki savollarni matn sifatida joylashtiring."
    )


def converter_ocr_provider() -> str:
    configured = settings.CONVERTER_OCR_PROVIDER
    if configured == "disabled":
        return ""
    if configured:
        return configured
    if ocr.ocr_available():
        return settings.ESSAY_OCR_PROVIDER
    return "tesseract"


def converter_capabilities() -> dict[str, Any]:
    provider = converter_ocr_provider()
    local = ocr.get_provider("tesseract").is_available()
    ready = ocr.get_provider(provider).is_available() or (provider == "openrouter_vision" and local)
    return {
        "image_ocr": ready, "scanned_pdf_ocr": ready and bool(shutil.which("pdftoppm")),
        "local_ocr": local,
        "vision": ocr.get_provider("openrouter_vision").is_available(),
    }


def _transcribe_pages(
    pages: list[bytes],
    *,
    provider=None,
    languages: tuple[str, ...] | None = None,
    max_pages: int = MAX_SCANNED_PAGES,
    two_column: bool = False,
    allow_blank_pages: bool = False,
) -> ocr.OCRResult:
    selected = converter_ocr_provider() if provider is None else provider
    langs = languages if languages is not None else (*ocr.DEFAULT_LANGUAGES, "en")
    extra_opts: dict[str, Any] = {}
    if two_column:
        extra_opts["two_column"] = True
    if allow_blank_pages:
        extra_opts["allow_blank_pages"] = True
    extract = partial(ocr.extract_text, pages, languages=langs, max_pages=max_pages, **extra_opts)
    if selected != "openrouter_vision":
        return extract(provider=selected)
    try:
        cooling_down = cache.get(VISION_COOLDOWN_KEY)
    except Exception:
        cooling_down = False
    try:
        if cooling_down:
            raise ocr.OCRUnavailable("Hosted recognition is temporarily unavailable.")
        try:
            result = extract(provider=selected, vision_timeout=VISION_TIMEOUT)
        except ocr.OCRFailed:
            if record_ai_failure(VISION_FEATURE, "ocr_failed") >= ALERT_AFTER:
                try:
                    cache.set(VISION_COOLDOWN_KEY, True, VISION_COOLDOWN)
                except Exception:
                    pass
            raise
        record_ai_success(VISION_FEATURE)
        return result
    except (ocr.OCRUnavailable, ocr.OCRFailed):
        if provider is not None or not ocr.get_provider("tesseract").is_available():
            raise
        return extract(provider="tesseract")


def _scan_pdf(
    data: bytes,
    indices: list[int],
    *,
    provider=None,
    languages: tuple[str, ...] | None = None,
    max_pages: int = MAX_SCANNED_PAGES,
    two_column: bool = False,
    allow_blank_pages: bool = False,
    scale_to: int = 1800,
    meta_out: dict[str, Any] | None = None,
) -> list[str]:
    if len(indices) > max_pages:
        raise ImportError_("too_many_scan_pages", limit=max_pages)
    selected = converter_ocr_provider() if provider is None else provider
    available = ocr.get_provider(selected).is_available()
    if provider is None and selected == "openrouter_vision":
        available = available or ocr.get_provider("tesseract").is_available()
    if not available or not shutil.which("pdftoppm"):
        raise ocr.OCRUnavailable("Scanned PDF recognition is unavailable.")
    # Poppler receives a private, fixed-name file and never a user-supplied path.
    with TemporaryDirectory(prefix="grandec-exam-pdf-") as folder:
        source = Path(folder, "exam.pdf")
        source.write_bytes(data)
        pages = []
        deadline = time.monotonic() + max(20.0, len(indices) * 5.0)
        try:
            for index in indices:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                number = str(index + 1)
                result = subprocess.run(  # nosec B603 B607
                    [
                        "pdftoppm", "-f", number, "-l", number,
                        "-scale-to", str(scale_to), "-singlefile", "-jpeg", str(source),
                    ],
                    check=True, capture_output=True, timeout=min(remaining, 10.0),
                )
                pages.append(result.stdout)
        except (OSError, subprocess.SubprocessError, TimeoutError):
            raise ImportError_("scan_render_failed") from None
    kwargs: dict[str, Any] = {}
    if provider is not None:
        kwargs["provider"] = provider
    if languages is not None:
        kwargs["languages"] = languages
    if max_pages != MAX_SCANNED_PAGES:
        kwargs["max_pages"] = max_pages
    if two_column:
        kwargs["two_column"] = True
    if allow_blank_pages:
        kwargs["allow_blank_pages"] = True

    # Batch Vision requests by 4 pages so multi-page RASH exams never exceed token/image
    # limits and individual failed batches can gracefully fall back to local Tesseract.
    if (
        selected == "openrouter_vision"
        and ocr.get_provider("openrouter_vision").is_available()
        and len(pages) > 4
    ):
        page_texts: list[str] = []
        used_providers: list[str] = []
        for start in range(0, len(pages), 4):
            batch = pages[start : start + 4]
            result = _transcribe_pages(batch, **kwargs)
            if len(batch) == 1:
                page_texts.append(result.text)
            elif len(result.pages) == len(batch):
                page_texts.extend(page.text for page in result.pages)
            else:
                raise ocr.OCRFailed("OCR did not return all scanned pages.")
            used_providers.append(getattr(result, "provider", "") or selected)
        if meta_out is not None:
            meta_out["provider"] = "+".join(dict.fromkeys(p for p in used_providers if p)) or selected
    else:
        result = _transcribe_pages(pages, **kwargs)
        if meta_out is not None:
            meta_out["provider"] = getattr(result, "provider", "") or selected
        if len(indices) == 1:
            page_texts = [result.text]
        elif len(result.pages) == len(indices):
            page_texts = [page.text for page in result.pages]
        else:
            raise ocr.OCRFailed("OCR did not return all scanned pages.")

    if allow_blank_pages:
        if not any(text.strip() for text in page_texts):
            raise ocr.OCRFailed("OCR produced no readable text from scanned PDF.")
        if meta_out is not None:
            low_pages = [
                indices[i] + 1
                for i, text in enumerate(page_texts)
                if len(text.strip()) < MIN_TEXT_CHARS_PER_PAGE
            ]
            if low_pages and len(low_pages) < len(indices):
                meta_out["low_pages"] = low_pages
        return page_texts

    if any(not text.strip() for text in page_texts):
        raise ocr.OCRFailed("OCR did not return all scanned pages.")
    return page_texts


def _legacy_questions(blocks: list[dict]) -> list[dict]:
    """Keep the original preview fields available to existing API consumers."""
    questions = []
    for block in blocks:
        for source in block["questions"]:
            choices = source.get("options") or block.get("options") or []
            question = {
                "order": source["number"],
                "text": source["text"],
                "choices": [{"code": chr(65 + index), "text": item} for index, item in enumerate(choices)],
                "correct_answer": source.get("answer", ""),
                "explanation": source.get("explanation", ""),
                "question_type": "single_choice" if choices else "text",
            }
            question["needs_review"] = not _question_is_complete(question)
            questions.append(question)
    return questions


def convert_document_to_test_data(
    file_bytes: bytes, filename: str, content_type: str, subject: str = "uzbek", *, mode="auto",
) -> dict[str, Any]:
    from apps.tests.universal_import import ocr_languages_for_subject

    if mode not in CONVERTER_MODES:
        raise ImportError_("invalid_mode")
    suffix = Path(filename).suffix.lower()
    provider = {"ocr": "tesseract", "vision": "openrouter_vision"}.get(mode)
    if provider and suffix not in {*IMAGE_FORMATS, ".pdf"}:
        raise ImportError_("mode_requires_scan")
    if mode == "quick" and suffix in IMAGE_FORMATS:
        raise ImportError_("mode_requires_text")
    extracted = None
    provider_used = ""
    if suffix in IMAGE_FORMATS:
        detected_type = ocr.validate_image_bytes(file_bytes, max_bytes=MAX_UPLOAD_BYTES)
        if detected_type != IMAGE_FORMATS[suffix]:
            raise ImportError_("extension_mismatch")
        langs = ocr_languages_for_subject(subject)
        kwargs: dict[str, Any] = {}
        if provider is not None:
            kwargs["provider"] = provider
        if subject == "english":
            kwargs["languages"] = langs
        result = _transcribe_pages([file_bytes], **kwargs)
        provider_used = getattr(result, "provider", "") or provider or ""
        extracted = Extracted(kind="image", text=result.text, warnings=[{"code": "ocr_review"}])
    elif suffix not in DOCUMENT_FORMATS:
        raise ImportError_("unsupported_format")
    scan_cb = None
    if mode != "quick":
        scan_kwargs: dict[str, Any] = {}
        if provider is not None:
            scan_kwargs["provider"] = provider
        if subject == "english":
            scan_kwargs["languages"] = ocr_languages_for_subject(subject)
        scan_cb = partial(_scan_pdf, **scan_kwargs) if scan_kwargs else _scan_pdf
    return assemble_conversion(
        file_bytes, filename, extracted=extracted, max_bytes=MAX_UPLOAD_BYTES,
        scan_pages=scan_cb, force_scan=provider is not None, layout=True,
        subject=subject, mode=mode, provider_used=provider_used,
    )


def assemble_conversion(file_bytes, filename, *, subject, mode, provider_used: str = "", **extract_options):
    result = import_test_file(file_bytes, filename, subject=subject, **extract_options)
    if result["source"]["kind"] == "pdf":
        from apps.tests.converter_diagrams import diagram_candidates

        candidates = diagram_candidates(file_bytes, result["blocks"])
        if candidates:
            result["source"]["diagrams"] = candidates
    warnings = result.get("warnings") or []
    ocr_used = bool(
        mode in ("ocr", "vision")
        or result["source"]["kind"] == "image"
        or any(isinstance(w, dict) and w.get("code") == "ocr_review" for w in warnings)
    )
    ai_used = bool(mode == "vision" or provider_used == "openrouter_vision")
    review_required = bool(ocr_used or ai_used or result.get("report", {}).get("missing_answers", 0) > 0)
    return {
        **result,
        "test_title": result.get("title") or Path(filename).stem[:200],
        "reading_passage": next((block["passage"] for block in result["blocks"] if block.get("passage")), ""),
        "subject": subject,
        "mode": mode,
        "ocr_used": ocr_used,
        "ai_used": ai_used,
        "review_required": review_required,
        "provider_used": provider_used,
        "questions": _legacy_questions(result["blocks"]),
    }


def _question_is_complete(q: dict[str, Any]) -> bool:
    """A question can be saved only with text, 2+ choices and an answer that is one of them."""
    text = str(q.get("text") or "").strip()
    codes = {
        str(c.get("code") or "").strip().upper()
        for c in (q.get("choices") or [])
        if str(c.get("text") or "").strip()
    }
    answer = str(q.get("correct_answer") or "").strip().upper()
    return bool(text) and len(codes) >= 2 and answer in codes



@transaction.atomic
def save_converted_test(
    teacher,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """
    Ustoz tomonidan tahrirlangan va tasdiqlangan savollarni bazada Test, Question va Choice
    obyektlari sifatida saqlaydi hamda unikal #MOCK-... kodi bilan nashr etadi.
    """
    save_as_draft = bool(payload.get("save_as_draft", False))
    conversion_job_id = payload.get("conversion_job_id")
    if conversion_job_id:
        from apps.tests.models import ConversionJob
        from apps.tests.universal_import import job_requires_ocr_review

        job = ConversionJob.objects.filter(pk=conversion_job_id, owner=teacher).first()
        if job is None:
            raise ValueError("Konvertatsiya vazifasi topilmadi.")
        confirmed = bool(payload.get("review_confirmed")) or bool((job.review_draft or {}).get("review_confirmed"))
        if job_requires_ocr_review(job) and not save_as_draft and not confirmed:
            raise ValueError("OCR/AI natijasini nashr qilishdan oldin tasdiqlang (review_confirmed=True).")
    elif not save_as_draft and (
        payload.get("ocr_used")
        or payload.get("ai_used")
        or payload.get("source_mode") in ("ocr", "vision")
    ) and payload.get("review_confirmed") is not True:
        raise ValueError("OCR/AI natijasini nashr qilishdan oldin tasdiqlang (review_confirmed=True).")

    title = str(payload.get("test_title") or payload.get("title") or "").strip() or "Yangi Test"
    raw_subject = str(payload.get("subject") or "uzbek").strip().lower()
    valid_subjects = {"biology", "chemistry", "law", "english", "uzbek"}
    if raw_subject in valid_subjects:
        norm_subject = raw_subject
    elif raw_subject in ("ielts", "cefr"):
        norm_subject = "english"
    else:
        norm_subject = "uzbek"
    
    try:
        raw_limit = payload.get("time_limit_minutes") if payload.get("time_limit_minutes") is not None else payload.get("duration_minutes", 60)
        time_limit = max(0, min(600, int(raw_limit if raw_limit is not None and raw_limit != "" and not isinstance(raw_limit, bool) else 0)))
    except (ValueError, TypeError):
        time_limit = 60

    is_strict_mode = bool(payload.get("is_strict_mode", False))
    try:
        raw_pass = payload.get("pass_percentage", 60)
        pass_percentage = max(0, min(100, int(raw_pass if raw_pass is not None and raw_pass != "" and not isinstance(raw_pass, bool) else 60)))
    except (ValueError, TypeError):
        pass_percentage = 60

    reading_passage_text = str(payload.get("reading_passage") or "").strip()
    questions_data = payload.get("questions") or []
    if isinstance(questions_data, list):
        normalized_qs = []
        for idx, raw_q in enumerate(questions_data, start=1):
            if not isinstance(raw_q, dict):
                normalized_qs.append(raw_q)
                continue
            try:
                raw_pts = raw_q.get("points")
                q_points = max(1, min(100, int(raw_pts if raw_pts is not None and raw_pts != "" and not isinstance(raw_pts, bool) else 1)))
            except (TypeError, ValueError):
                q_points = 1
            raw_ans = raw_q.get("correct") or raw_q.get("answer") or raw_q.get("correct_answer") or ""
            ans_str = raw_ans.strip().strip(".)").upper() if isinstance(raw_ans, str) else ""
            if "choices" not in raw_q and isinstance(raw_q.get("options"), dict):
                opts = raw_q["options"]
                ordered = sorted(opts.keys(), key=lambda k: (ord(str(k).strip().upper()[0]) if str(k).strip() else 999))
                choices = [{"code": str(k).strip().upper(), "text": str(opts[k] or "").strip()} for k in ordered]
                normalized_qs.append({
                    "order": raw_q.get("number") or idx,
                    "text": raw_q.get("text") or "",
                    "choices": choices,
                    "correct_answer": ans_str,
                    "explanation": str(raw_q.get("explanation") or "").strip(),
                    "points": q_points,
                })
            elif "choices" not in raw_q and isinstance(raw_q.get("options"), list):
                choices = [{"code": chr(65 + i), "text": str(v or "").strip()} for i, v in enumerate(raw_q["options"][:8])]
                normalized_qs.append({
                    "order": raw_q.get("number") or idx,
                    "text": raw_q.get("text") or "",
                    "choices": choices,
                    "correct_answer": ans_str,
                    "explanation": str(raw_q.get("explanation") or "").strip(),
                    "points": q_points,
                })
            else:
                normalized_qs.append(raw_q)
        questions_data = normalized_qs

    # Agar savollar massivi berilmagan bo'lsa, xom matn orqali parse qilish
    if not questions_data and payload.get("raw_text"):
        raw_text = str(payload["raw_text"]).encode()
        parsed = import_test_file(raw_text, "pasted.txt", subject=norm_subject)
        questions_data = _legacy_questions(parsed["blocks"])
        if not reading_passage_text:
            reading_passage_text = next((block["passage"] for block in parsed["blocks"] if block.get("passage")), "")

    if not questions_data:
        raise ValueError("Saqlash uchun kamida 1 ta savol bo'lishi kerak.")

    # A test is published to students: a question with no text, fewer than two
    # choices or no valid correct answer must never be saved with a guessed key.
    incomplete = [
        i for i, q in enumerate(questions_data, start=1) if not _question_is_complete(q)
    ]
    if incomplete:
        shown = ", ".join(str(i) for i in incomplete[:10])
        raise ValueError(
            f"{len(incomplete)} ta savol to'liq emas (matn, kamida 2 variant va to'g'ri javob kerak): {shown}."
        )

    custom_code = payload.get("custom_code")
    if custom_code and str(custom_code).strip():
        norm_code = str(custom_code).strip()
        if not norm_code.startswith("#"):
            norm_code = f"#{norm_code}"
        norm_code = norm_code.upper()
        if Test.objects.filter(mock_code=norm_code).exists():
            raise ValueError(f"'{norm_code}' kodi allaqachon mavjud. Boshqa kod tanlang.")
        mock_code = norm_code
    else:
        mock_code = generate_unique_mock_code()

    course = _get_or_create_mock_course(teacher)

    from apps.tests.rash_architecture import resolve_uzbek_rash_mode

    exam_type = str(payload.get("exam_type") or "").strip().lower() or Test.ExamType.GENERAL
    if raw_subject in ("milliy", "national_cert"):
        exam_type = Test.ExamType.NATIONAL_CERT
    elif raw_subject in ("ielts", "ielts_academic"):
        exam_type = Test.ExamType.IELTS_ACADEMIC
    elif raw_subject in ("cefr", "cefr_multilevel"):
        exam_type = Test.ExamType.CEFR_MULTILEVEL
    exam_type, _assessment_category, _ = resolve_uzbek_rash_mode(
        norm_subject,
        exam_type=exam_type,
        assessment_category=payload.get("assessment_category"),
        rash_mode=payload.get("rash_mode"),
    )

    raw_access = str(payload.get("access_type") or "PUBLIC").strip().upper()
    access_type = (
        raw_access
        if raw_access in (Test.AccessType.PUBLIC, Test.AccessType.PRO_ONLY, Test.AccessType.STUDENTS_ONLY)
        else Test.AccessType.PUBLIC
    )
    assigned_group_id = payload.get("assigned_group_id") or payload.get("assigned_group")
    assigned_group = None
    if assigned_group_id not in (None, ""):
        from apps.courses.models import StudentGroup

        if isinstance(assigned_group_id, bool):
            raise ValueError("Guruh ID noto'g'ri.")
        try:
            gid = int(assigned_group_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("Guruh ID butun son bo'lishi kerak.") from exc
        assigned_group = StudentGroup.objects.filter(id=gid, teacher=teacher).first()
        if assigned_group is None:
            raise ValueError("Tanlangan guruh topilmadi yoki sizga tegishli emas.")

    auto_archive = bool(payload.get("auto_archive_on_completion", False))
    access_pin = str(payload.get("access_pin") or "").strip()[:10]
    strict_anti_cheat = bool(payload.get("strict_anti_cheat", False) or is_strict_mode)
    raw_rash = payload.get("enable_rash", False)
    enable_rash = (
        raw_rash.strip().lower() in ("1", "true", "yes", "ha", "on")
        if isinstance(raw_rash, str)
        else bool(raw_rash)
    )

    test = Test.objects.create(
        course=course,
        created_by=teacher,
        assigned_group=assigned_group,
        access_type=access_type,
        auto_archive_on_completion=auto_archive,
        access_pin=access_pin,
        strict_anti_cheat=strict_anti_cheat,
        subject=norm_subject,
        exam_type=exam_type,
        scoring_type=Test.ScoringType.RASCH_DYNAMIC if enable_rash else Test.ScoringType.STANDARD,
        enable_rash=enable_rash,
        title=title,
        description=f"Smart Paste orqali yaratilgan {len(questions_data)} ta savolli test. Kod: {mock_code}",
        time_limit_minutes=time_limit,
        pass_percentage=pass_percentage,
        is_strict_mode=strict_anti_cheat,
        status=Test.Status.DRAFT if save_as_draft else Test.Status.PUBLISHED,
        is_active=not save_as_draft,
        mock_code=mock_code,
        shuffle_choices=False,
    )

    # Agar Reading Passage bo'lsa, yaratamiz
    passage_obj = None
    if reading_passage_text:
        passage_obj = ReadingPassage.objects.create(
            test=test,
            title=f"{title} — O'qish matni",
            content=reading_passage_text,
            order=1,
        )

    for idx, q_data in enumerate(questions_data, start=1):
        q_text = str(q_data.get("text") or "").strip()
        correct_ans = str(q_data.get("correct_answer") or "").strip().upper()
        explanation = str(q_data.get("explanation") or "").strip()

        try:
            q_pts = max(1, min(100, int(q_data.get("points") or 1)))
        except (TypeError, ValueError):
            q_pts = 1

        question = Question.objects.create(
            test=test,
            reading_passage=passage_obj,
            text=q_text,
            question_type=Question.QuestionType.SINGLE_CHOICE,
            points=q_pts,
            explanation=explanation,
            position=idx,
        )

        choices = q_data.get("choices") or []
        seen_texts: set[str] = set()
        for c_idx, c in enumerate(choices, start=1):
            code = str(c.get("code") or chr(64 + c_idx)).strip().upper()
            c_text = str(c.get("text") or "").strip()[:500]
            if not c_text:
                continue
            label = c_text
            while label in seen_texts:
                label = f"{label} "[:500]
                if label in seen_texts:
                    label = f"{c_text[:490]} ({c_idx})"
                    break
            seen_texts.add(label)
            is_correct = code == correct_ans

            Choice.objects.create(
                question=question,
                text=label,
                is_correct=is_correct,
                position=c_idx,
            )

    if not save_as_draft and assigned_group is not None:
        from django.db import transaction
        from apps.notifications.tasks_stage3a import _safe_enqueue, notify_test_published_assigned_task

        tid, gid = test.pk, assigned_group.pk
        transaction.on_commit(lambda: _safe_enqueue(notify_test_published_assigned_task, tid, gid))

    return {
        "success": True,
        "test_id": test.id,
        "mock_code": mock_code,
        "title": test.title,
        "subject": test.subject,
        "questions_count": len(questions_data),
        "enable_rash": test.enable_rash,
        "share_url": f"/tests/{test.id}",
        "message": f"Test muvaffaqiyatli saqlandi! Unikal ulanish kodi: {mock_code}",
    }
