"""Comprehensive Smart Paste 2.0 test suite (Parser, Dry-Run, Idempotency, E2E Rasch/Live, RBAC)."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.courses.models import StudentGroup
from apps.exam_ecosystem.models import LivePinSession, StudentTopicMastery, UnifiedExamResult
from apps.exam_ecosystem.rasch_pcm import get_exam_diagnostics, regrade_exam
from apps.exam_ecosystem.smart_paste import (
    MAX_PAYLOAD_BYTES,
    SCHEMA_VERSION,
    SmartPasteError,
    get_smart_paste_templates,
    parse_smart_paste_payload,
    sanitize_safe_text,
    validate_smart_paste_exam,
)
from apps.tests.group_rasch_service import build_group_rasch_report
from apps.tests.models import Question, StudentAnswer, Test, TestAttempt
from apps.tests.services import StartAttemptService, SubmitAttemptService


def _client(user=None, lang="uz"):
    c = APIClient()
    if user is not None:
        c.force_authenticate(user=user)
    c.credentials(HTTP_ACCEPT_LANGUAGE=lang)
    return c


@pytest.fixture
def sp_setup(db):
    superadmin = User.objects.create_superuser(
        email="sp_super@grandec.test",
        password="StrongPassword123!",
        first_name="Super",
        last_name="Admin",
        role=User.Role.ADMIN,
    )
    teacher_a = User.objects.create_user(
        email="sp_teacher_a@grandec.test",
        password="StrongPassword123!",
        first_name="Teacher",
        last_name="Alpha",
        role=User.Role.TEACHER,
    )
    teacher_b = User.objects.create_user(
        email="sp_teacher_b@grandec.test",
        password="StrongPassword123!",
        first_name="Teacher",
        last_name="Beta",
        role=User.Role.TEACHER,
    )
    students = [
        User.objects.create_user(
            email=f"sp_student_{i}@grandec.test",
            password="StrongPassword123!",
            first_name="Student",
            last_name=f"S{i}",
            role=User.Role.STUDENT,
        )
        for i in range(1, 5)
    ]
    group_a = StudentGroup.objects.create(name="SP Chemistry Group", teacher=teacher_a, subject="chemistry")
    group_a.students.add(*students)
    return {
        "superadmin": superadmin,
        "teacher_a": teacher_a,
        "teacher_b": teacher_b,
        "students": students,
        "group_a": group_a,
    }


def _build_15_item_mixed_exam() -> dict:
    """15-item mixed exam: 10 Y-1 + 2 Y-2 matching (m=3) + 3 O-1 dual open (m=2)."""
    questions: list[dict] = []
    for i in range(1, 11):
        q: dict = {
            "number": i,
            "type": "single_choice",
            "text": f"Kimyo savol #{i}: H₂SO₄ va tuzlar (x < {i + 10})",
            "options": {"A": f"To'g'ri {i}", "B": f"Xato1 {i}", "C": f"Xato2 {i}", "D": f"Xato3 {i}"},
            "correct_answer": "A" if i % 2 == 1 else "B",
            "points": 1,
            "topic_slug": "umumiy-kimyo" if i <= 5 else "anorganik-kimyo",
            "section": "Yopiq testlar",
        }
        if i in (1, 2):
            q["passage_ref"] = "P1"
        questions.append(q)

    # 2 Y-2 Matching items (33-34, m=3 each)
    for num in (33, 34):
        questions.append(
            {
                "number": num,
                "type": "matching",
                "text": f"Moslashtirish #{num}: moddalarni sinflariga ajrating",
                "prompts": [
                    {"key": "1", "text": "H₂SO₄"},
                    {"key": "2", "text": "NaOH"},
                    {"key": "3", "text": "NaCl"},
                ],
                "matching_options": {"A": "Kislota", "B": "Asos", "C": "Tuz", "D": "Oksid"},
                "correct_pairs": {"1": "A", "2": "B", "3": "C"},
                "points": 3,
                "topic_slug": "anorganik-kimyo",
                "section": "Moslashtirish",
            }
        )

    # 3 O-1 Dual Open items (36-38, m=2 each)
    questions.extend(
        [
            {
                "number": 36,
                "type": "open_dual",
                "text": "19.6 g sulfat kislota: a) mol; b) formula",
                "parts": {
                    "a": {"prompt": "a) Mol miqdori", "accepted": ["0.2", "1/5"]},
                    "b": {"prompt": "b) Formula", "accepted": ["H2SO4", "H₂SO₄"]},
                },
                "points": 2,
                "topic_slug": "masalalar",
                "section": "Ochiq masalalar",
            },
            {
                "number": 37,
                "type": "open_dual",
                "text": "Eritma hisob-kitobi: a) 12 + 8; b) o'zbekcha atama",
                "parts": {
                    "a": {"prompt": "a) Qiymat", "accepted": ["20"]},
                    "b": {"prompt": "b) Atama", "accepted": ["o'rtacha tuz"]},
                },
                "points": 2,
                "topic_slug": "eritmalar",
                "section": "Ochiq masalalar",
            },
            {
                "number": 38,
                "type": "open_dual",
                "text": "Organik reaksiya: a) 3/4 qiymati; b) modda",
                "parts": {
                    "a": {"prompt": "a) Ulush", "accepted": ["0.75", "3/4"]},
                    "b": {"prompt": "b) Modda", "accepted": ["CH4", "metan"]},
                },
                "points": 2,
                "topic_slug": "organik-kimyo",
                "section": "Ochiq masalalar",
            },
        ]
    )

    return {
        "schema": SCHEMA_VERSION,
        "title": "Kimyo 15-savollik Mixed PCM Rasch Mock",
        "description": "End-to-end Smart Paste 2.0 integration exam",
        "subject": "kimyo",
        "exam_type": "milliy_sertifikat",
        "enable_rasch": True,
        "duration_minutes": 120,
        "is_untimed": False,
        "passages": [
            {
                "id": "P1",
                "title": "Sulfat kislota xossalari",
                "content": "Sulfat kislota kuchli ikki negizli kislota bo'lib, sanoatda keng qo'llaniladi.",
            }
        ],
        "questions": questions,
    }


def test_zero_eval_static_safety():
    """Ensure smart_paste.py never calls eval(), exec(), compile(), or SymPy parsers."""
    src = Path("apps/exam_ecosystem/smart_paste.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden_names = {"eval", "exec", "compile", "sympify", "parse_expr"}
    forbidden_attrs = {"eval", "exec", "sympify", "parse_expr"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in forbidden_names:
                pytest.fail(f"Forbidden call `{node.func.id}` found in smart_paste.py")
            if isinstance(node.func, ast.Attribute) and node.func.attr in forbidden_attrs:
                pytest.fail(f"Forbidden attr call `{node.func.attr}` found in smart_paste.py")


def test_auto_repair_strips_bom_fences_commentary_trailing_commas_and_smart_quotes():
    noisy = (
        "\ufeffMana siz so'ragan test JSON ko'rinishida:\n"
        "```json\n"
        "{\n"
        '  "title": "Auto-Repaired Exam",\n'
        '  "subject": "matematika",\n'
        '  "questions": [\n'
        "    {\n"
        '      "text": "2 + 2 = ?",\n'
        '      "options": ["A) 3", "B) 4", "C) 5",],\n'
        '      "correct_answer": "B",\n'
        "    },\n"
        "  ],\n"
        "}\n"
        "```\n"
        "Omad tilayman!"
    )
    parsed, repairs = parse_smart_paste_payload(noisy, lang="uz")
    assert parsed["title"] == "Auto-Repaired Exam"
    assert "stripped_bom" in repairs
    assert "extracted_markdown_fence" in repairs
    assert "removed_trailing_commas" in repairs

    # Smart quotes repair
    smart_quoted = '{\u201ctitle\u201d: \u201cSmart\u201d, \u201cquestions\u201d: []}'
    parsed_sq, repairs_sq = parse_smart_paste_payload(smart_quoted, lang="en")
    assert parsed_sq["title"] == "Smart"
    assert "normalized_smart_quotes" in repairs_sq


def test_payload_size_and_question_limit_guards():
    oversized = "{" + (" " * (MAX_PAYLOAD_BYTES + 10)) + "}"
    with pytest.raises(SmartPasteError) as exc:
        parse_smart_paste_payload(oversized, lang="en")
    assert exc.value.code == "PAYLOAD_TOO_LARGE"
    assert exc.value.http_status == 400

    too_many = {"title": "Huge", "subject": "kimyo", "questions": [{"text": f"Q{i}", "options": {"A": "1", "B": "2"}, "correct_answer": "A"} for i in range(205)]}
    with pytest.raises(SmartPasteError) as exc2:
        validate_smart_paste_exam(too_many, lang="uz")
    assert exc2.value.code == "PAYLOAD_TOO_LARGE"


def test_legacy_bestway_flat_json_adapter_and_html_sanitizer(db):
    legacy_flat = [
        {
            "question": "If $x < 5$ and <script>alert(1)</script> H₂SO₄ is added, what is $2+3$?",
            "choices": ["A) 4", "B) 5", "C) 6", "D) 7"],
            "answer": "B",
        },
        {
            "prompt": "Find x if 3x = 12",
            "options": [{"key": "A", "text": "3"}, {"key": "B", "text": "4", "is_correct": True}],
        },
    ]
    res = validate_smart_paste_exam(legacy_flat, overrides={"subject": "matematika"}, lang="uz")
    assert res["valid"] is True
    norm = res["normalized_exam"]
    assert norm["schema"] == SCHEMA_VERSION
    assert len(norm["questions"]) == 2
    assert norm["questions"][0]["correct_answer"] == "B"
    assert norm["questions"][1]["correct_answer"] == "B"
    # Script stripped, math/chemistry preserved
    assert "<script>" not in norm["questions"][0]["text"]
    assert "x < 5" in norm["questions"][0]["text"]
    assert "H₂SO₄" in norm["questions"][0]["text"]

    sanitized = sanitize_safe_text('<img onerror="alert(1)" /> a <= b and H₂SO₄')
    assert "onerror" not in sanitized.lower()
    assert "a <= b" in sanitized and "H₂SO₄" in sanitized


def test_dry_run_catches_broken_keys_unsafe_ast_and_essay_guard(db):
    bad_exam = {
        "schema": SCHEMA_VERSION,
        "title": "Broken Validation Exam",
        "subject": "kimyo",
        "enable_rasch": True,
        "duration_minutes": 120,
        "questions": [
            {
                "number": 1,
                "type": "single_choice",
                "text": "Missing option key?",
                "options": {"A": "Alpha", "B": "Beta"},
                "correct_answer": "D",
            },
            {
                "number": 36,
                "type": "open_dual",
                "text": "Broken dual part b missing",
                "parts": {
                    "a": {"prompt": "a)", "accepted": ["42"]},
                    "b": {"prompt": "b)", "accepted": []},
                },
            },
            {
                "number": 37,
                "type": "open_short",
                "text": "Unsafe injection key",
                "accepted_answers": ["__import__('os').system('echo hacked')"],
            },
            {
                "number": 38,
                "type": "open_short",
                "text": "Exponent bomb key",
                "answer_format": "numeric",
                "accepted_answers": ["9**9**9"],
            },
            {
                "number": 45,
                "type": "essay",
                "text": "Essay forbidden on kimyo",
                "min_words": 150,
            },
        ],
    }
    res = validate_smart_paste_exam(bad_exam, lang="en")
    assert res["valid"] is False
    codes = {e["code"] for e in res["errors"]}
    assert "INVALID_CORRECT_OPTION" in codes
    assert "MISSING_DUAL_PART_B" in codes
    assert "UNSAFE_ANSWER_EXPRESSION" in codes
    assert "UNPARSEABLE_MATH_KEY" in codes
    assert "ESSAY_NOT_SUPPORTED_FOR_SUBJECT" in codes

    # Same essay check on matematika -> rejected
    math_essay = {
        "title": "Math Essay",
        "subject": "matematika",
        "questions": [{"number": 1, "type": "essay", "text": "Write math essay"}],
    }
    res_math = validate_smart_paste_exam(math_essay, lang="uz")
    assert res_math["valid"] is False
    assert any(e["code"] == "ESSAY_NOT_SUPPORTED_FOR_SUBJECT" for e in res_math["errors"])

    # Essay ALLOWED on ona_tili and ingliz_tili
    for ok_subj in ("ona_tili", "ingliz_tili"):
        ok_essay = {
            "title": f"{ok_subj} Essay",
            "subject": ok_subj,
            "questions": [{"number": 1, "type": "essay", "text": "Write essay on education", "topic_slug": "adabiyot"}],
        }
        ok_res = validate_smart_paste_exam(ok_essay, lang="uz")
        assert ok_res["valid"] is True
        assert ok_res["rasch_summary"]["essay_count"] == 1


@pytest.mark.django_db
def test_templates_all_9_subjects_valid(sp_setup):
    client = _client(sp_setup["teacher_a"], lang="ru")
    resp = client.get("/api/v1/ecosystem/smart-paste/templates/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 9
    codes = {t["subject_code"] for t in body["templates"]}
    assert codes == {
        "ona_tili",
        "ingliz_tili",
        "kimyo",
        "biologiya",
        "huquq",
        "matematika",
        "fizika",
        "tarix",
        "geografiya",
    }
    for item in body["templates"]:
        assert set(item["ai_prompts"].keys()) == {"uz", "ru", "en"}
        val = validate_smart_paste_exam(item["template"], lang="uz")
        assert val["valid"] is True, f"Starter template invalid for {item['subject_code']}: {val['errors']}"
    # Direct helper check
    single = get_smart_paste_templates(subject_code="kimyo", lang="en")
    assert single["count"] == 1
    assert single["templates"][0]["has_essay_module"] is False


@pytest.mark.django_db
def test_idempotent_publish_prevents_duplicates(sp_setup):
    client = _client(sp_setup["teacher_a"], lang="uz")
    exam = _build_15_item_mixed_exam()
    idem = "idem-smart-paste-unique-001"
    payload = {
        "normalized_exam": exam,
        "publish_status": "published",
        "enable_rasch": True,
        "duration_minutes": 120,
        "idempotency_key": idem,
    }
    r1 = client.post("/api/v1/ecosystem/smart-paste/publish/", payload, format="json")
    assert r1.status_code == 201
    d1 = r1.json()
    assert d1["idempotent_replay"] is False
    assert d1["question_count"] == 15

    r2 = client.post("/api/v1/ecosystem/smart-paste/publish/", payload, format="json")
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["idempotent_replay"] is True
    assert d2["test_id"] == d1["test_id"]
    assert Test.objects.filter(title=exam["title"]).count() == 1


@pytest.mark.django_db
def test_end_to_end_smart_paste_to_cbt_ast_rasch_pin_live_and_round_trip(sp_setup):
    """Full vertical proof: Smart Paste -> Publish (+PIN Live) -> CBT Submit -> AST Grader ->
    1PL+PCM Rasch & Group Rasch -> UnifiedExamResult & StudentTopicMastery -> Frozen Snapshot Guard -> Round-Trip Export."""
    teacher_client = _client(sp_setup["teacher_a"], lang="uz")
    exam_json = _build_15_item_mixed_exam()

    # 1. Dry-Run validate via API
    val_resp = teacher_client.post(
        "/api/v1/ecosystem/smart-paste/validate/",
        {"raw_text": json.dumps(exam_json)},
        format="json",
    )
    assert val_resp.status_code == 200
    val_data = val_resp.json()
    assert val_data["valid"] is True
    assert val_data["rasch_summary"]["total_questions"] == 15
    assert val_data["rasch_summary"]["binary_count"] == 10
    assert val_data["rasch_summary"]["polytomous_count"] == 5
    assert val_data["rasch_summary"]["total_raw_points"] == 10 * 1 + 2 * 3 + 3 * 2
    assert val_data["rasch_summary"]["passage_count"] == 1
    assert val_data["rasch_summary"]["pcm_ready"] is True

    # 2. Publish with enable_rasch=True, duration_minutes=120, group_id, AND launch_pin_live=True
    pub_resp = teacher_client.post(
        "/api/v1/ecosystem/smart-paste/publish/",
        {
            "normalized_exam": val_data["normalized_exam"],
            "publish_status": "published",
            "enable_rasch": True,
            "duration_minutes": 120,
            "group_id": sp_setup["group_a"].pk,
            "launch_pin_live": True,
            "idempotency_key": "e2e-mixed-15-key",
        },
        format="json",
    )
    assert pub_resp.status_code == 201
    pub = pub_resp.json()
    test_id = pub["test_id"]
    assert pub["enable_rasch"] is True
    assert pub["duration_minutes"] == 120
    assert pub["live_session"] is not None
    pin_code = pub["live_session"]["pin_code"]
    assert len(pin_code) == 6 and pin_code.isdigit()

    test = Test.objects.get(pk=test_id)
    assert test.enable_rash is True
    assert test.time_limit_minutes == 120
    assert test.passages.count() == 1
    assert test.questions.count() == 15

    session = LivePinSession.objects.get(pin_code=pin_code)
    frozen_before = json.loads(json.dumps(session.frozen_snapshot_json))
    assert len(frozen_before["questions"]) == 15

    # 3. Four students take and submit the published exam with varying mastery (including AST math/chem/Uzbek apostrophe!)
    questions = list(test.questions.prefetch_related("choices").order_by("position", "id"))
    for s_idx, student in enumerate(sp_setup["students"]):
        attempt = StartAttemptService.execute(test.pk, student)
        attempt.classroom_group = sp_setup["group_a"]
        attempt.save(update_fields=["classroom_group"])

        for q in questions:
            ans = StudentAnswer.objects.create(attempt=attempt, question=q)
            if q.question_type == Question.QuestionType.SINGLE_CHOICE:
                choices = list(q.choices.order_by("position", "id"))
                right = next(c for c in choices if c.is_correct)
                wrong = next(c for c in choices if not c.is_correct)
                # Student 0 gets all right, student 3 gets fewer right
                pick = right if (q.position + s_idx) <= 10 else wrong
                ans.selected_choices.add(pick)
            elif q.question_type == Question.QuestionType.MATCHING_MATRIX:
                # Student 0 & 1 get 3/3, student 2 gets 2/3, student 3 gets 1/3
                ans.text_answer = (
                    "1-A, 2-B, 3-C"
                    if s_idx <= 1
                    else "1-A, 2-B, 3-D"
                    if s_idx == 2
                    else "1-A, 2-D, 3-D"
                )
                ans.save(update_fields=["text_answer"])
            elif q.question_type == Question.QuestionType.DUAL_OPEN_CALC:
                if q.position == 36:
                    # Uses comma decimal + subscript formula!
                    ans.text_answer = "0,2|H₂SO₄" if s_idx <= 1 else "0.2|NaCl"
                elif q.position == 37:
                    # Uses math expression + modifier-letter Uzbek apostrophe (oʻrtacha tuz)!
                    ans.text_answer = "10+10|o\u02bbrtacha tuz" if s_idx == 0 else "20|xato"
                else:
                    ans.text_answer = "3/4|CH4" if s_idx <= 2 else "0|wrong"
                ans.save(update_fields=["text_answer"])

        SubmitAttemptService.execute(attempt.pk, student)

    # Verify UnifiedExamResult & StudentTopicMastery auto-updated!
    uni_rows = UnifiedExamResult.objects.filter(exam_id=test_id)
    assert uni_rows.count() == 4
    mastery_rows = StudentTopicMastery.objects.filter(
        user=sp_setup["students"][0],
        subject_code="kimyo",
    )
    assert mastery_rows.count() >= 3

    # 4. Run 1PL+PCM Rasch regrade + diagnostics + group_rasch_service calibration
    regrade_out = regrade_exam(test, actor=sp_setup["teacher_a"], group_id=sp_setup["group_a"].pk, lang="uz")
    assert regrade_out["regraded_count"] == 4
    # Student 0 answered every item perfectly (10 + 6 + 6 = 22 raw points)
    assert regrade_out["leaderboard"][0]["raw_score"] == 22
    assert regrade_out["leaderboard"][0]["max_score"] == 22

    diag_out = get_exam_diagnostics(test, group_id=sp_setup["group_a"].pk, lang="uz")
    assert diag_out["attempts_count"] == 4
    assert len(diag_out["item_diagnostics"]) == 15

    grp_report = build_group_rasch_report(sp_setup["group_a"], test, recalibrate=True, lang="uz")
    assert len(grp_report["students"]) == 4

    # 5. Round-trip Export -> Re-Validate -> Update exam -> Verify LivePinSession frozen_snapshot_json NOT mutated!
    exp_resp = teacher_client.get(f"/api/v1/ecosystem/smart-paste/export/{test_id}/")
    assert exp_resp.status_code == 200
    exported = exp_resp.json()
    assert exported["schema"] == SCHEMA_VERSION
    assert exported["subject"] == "kimyo"
    assert len(exported["questions"]) == 15
    assert len(exported["passages"]) == 1

    reval = teacher_client.post(
        "/api/v1/ecosystem/smart-paste/validate/",
        {"normalized_exam": exported},
        format="json",
    )
    assert reval.status_code == 200
    assert reval.json()["valid"] is True

    # Mutate exported title & question 1 stem and save as update
    exported["title"] = "Updated Kimyo Exam After Live"
    exported["questions"][0]["text"] = "Yangilangan 1-savol matni"
    upd_resp = teacher_client.post(
        "/api/v1/ecosystem/smart-paste/publish/",
        {
            "normalized_exam": exported,
            "exam_id": test_id,
            "publish_status": "published",
            "enable_rasch": True,
            "duration_minutes": 90,
        },
        format="json",
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["test_id"] == test_id

    # Frozen snapshot MUST remain identical byte-for-byte!
    session.refresh_from_db()
    assert session.frozen_snapshot_json == frozen_before
    assert session.frozen_snapshot_json["test_title"] == exam_json["title"]


@pytest.mark.django_db
def test_strict_rbac_student_other_teacher_and_superadmin_audit(sp_setup):
    # Teacher A creates an exam
    client_a = _client(sp_setup["teacher_a"], lang="uz")
    simple_exam = {
        "schema": SCHEMA_VERSION,
        "title": "Teacher A Private Exam",
        "subject": "matematika",
        "enable_rasch": True,
        "duration_minutes": 60,
        "questions": [
            {
                "number": 1,
                "type": "single_choice",
                "text": "5 * 5 = ?",
                "options": {"A": "20", "B": "25", "C": "30"},
                "correct_answer": "B",
                "topic_slug": "sonlar-algebra",
            }
        ],
    }
    created = client_a.post(
        "/api/v1/ecosystem/smart-paste/publish/",
        {"normalized_exam": simple_exam, "publish_status": "draft", "idempotency_key": "rbac-test-1"},
        format="json",
    )
    assert created.status_code == 201
    test_id = created.json()["test_id"]

    # Student -> 403 on every endpoint
    client_st = _client(sp_setup["students"][0], lang="en")
    assert client_st.post("/api/v1/ecosystem/smart-paste/validate/", {"normalized_exam": simple_exam}, format="json").status_code == 403
    assert client_st.post("/api/v1/ecosystem/smart-paste/publish/", {"normalized_exam": simple_exam}, format="json").status_code == 403
    assert client_st.get(f"/api/v1/ecosystem/smart-paste/export/{test_id}/").status_code == 403
    assert client_st.get("/api/v1/ecosystem/smart-paste/templates/").status_code == 403

    # Teacher B cannot export or update Teacher A's exam or attach Teacher A's group
    client_b = _client(sp_setup["teacher_b"], lang="ru")
    assert client_b.get(f"/api/v1/ecosystem/smart-paste/export/{test_id}/").status_code == 403
    assert client_b.post(
        "/api/v1/ecosystem/smart-paste/publish/",
        {"normalized_exam": simple_exam, "exam_id": test_id, "publish_status": "published"},
        format="json",
    ).status_code == 403
    assert client_b.post(
        "/api/v1/ecosystem/smart-paste/publish/",
        {"normalized_exam": simple_exam, "group_id": sp_setup["group_a"].pk, "publish_status": "published"},
        format="json",
    ).status_code == 403

    # Superadmin CAN export and update any exam + writes AdministrativeAuditEvent
    client_admin = _client(sp_setup["superadmin"], lang="uz")
    assert client_admin.get(f"/api/v1/ecosystem/smart-paste/export/{test_id}/").status_code == 200
    simple_exam["title"] = "Superadmin Updated Exam"
    upd = client_admin.post(
        "/api/v1/ecosystem/smart-paste/publish/",
        {"normalized_exam": simple_exam, "exam_id": test_id, "publish_status": "published"},
        format="json",
    )
    assert upd.status_code == 200
    assert AdministrativeAuditEvent.objects.filter(
        actor_id=sp_setup["superadmin"].pk,
        subject_id=test_id,
        action="smart_paste_publish",
    ).exists()
