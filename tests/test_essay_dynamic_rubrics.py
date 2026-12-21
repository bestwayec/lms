"""
Mocked unit & API tests for Dynamic Essay Rubrics and OpenRouter
`deepseek/deepseek-v4.1-flash-1214` grading service.

100% offline — zero network calls.
"""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.essays.admin import EssayRubricAdmin
from apps.essays.models import (
    EssayRubric,
    EssayRubricCriterion,
    EssayRubricSample,
    EssayTopic,
)
from apps.essays.rubric_grader import (
    DEFAULT_DYNAMIC_MODEL,
    RubricGradingError,
    build_rubric_system_content_blocks,
    build_rubric_system_prompt,
    build_rubric_user_message,
    calculate_scores_from_criteria,
    compute_rubric_version_hash,
    get_dynamic_ai_model,
    grade_essay_with_rubric,
    grade_essay_with_rubric_safe,
    parse_and_validate_dynamic_response,
    should_include_corrected_essay,
)

User = get_user_model()


def _make_fake_completion(
    content: str,
    *,
    prompt_tokens: int = 500,
    completion_tokens: int = 200,
    cached_tokens: int = 350,
):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            prompt_tokens_details=SimpleNamespace(cached_tokens=cached_tokens),
        ),
    )


def _create_sample_rubric(slug: str = "uz-dynamic-v1") -> EssayRubric:
    rubric = EssayRubric.objects.create(
        name="Ona tili dinamik rubrika",
        slug=slug,
        subject=EssayRubric.Subject.UZBEK,
        language=EssayRubric.Language.UZ,
        description="Milliy sertifikat uchun dinamik mezonlar",
        system_instructions="Baholashda xolis va dalillarga tayangan bo'ling.",
        is_active=True,
        is_default=True,
    )
    EssayRubricCriterion.objects.create(
        rubric=rubric,
        code="content",
        name="Mavzuning ochilishi",
        description="Tezis va asosiy fikrlar teranligi",
        max_score=Decimal("10.00"),
        scale_descriptors=[
            {"min": 0, "max": 3, "label": "Past", "description": "Mavzu ochilmagan."},
            {"min": 4, "max": 7, "label": "O'rta", "description": "Qisman ochilgan."},
            {"min": 8, "max": 10, "label": "Yuqori", "description": "To'liq ochilgan."},
        ],
        order=1,
    )
    EssayRubricCriterion.objects.create(
        rubric=rubric,
        code="grammar",
        name="Grammatika va imlo",
        description="Morfologik, sintaktik va imlo aniqligi",
        max_score=Decimal("10.00"),
        scale_descriptors=[
            {"min": 0, "max": 3, "label": "Past", "description": "Ko'plab qo'pol xatolar."},
            {"min": 4, "max": 7, "label": "O'rta", "description": "Ba'zi xatolar bor."},
            {"min": 8, "max": 10, "label": "Yuqori", "description": "Xatolar deyarli yo'q."},
        ],
        order=2,
    )
    EssayRubricSample.objects.create(
        rubric=rubric,
        title="Yuqori darajali namuna",
        score_level=EssayRubricSample.ScoreLevel.HIGH,
        essay_text="Kitobxonlik inson tafakkurini boyitadi va dunyoqarashni kengaytiradi.",
        expected_scores={"content": 9, "grammar": 9},
        expected_feedback="Mavzu aniq va ravon yoritilgan.",
        order=1,
    )
    EssayRubricSample.objects.create(
        rubric=rubric,
        title="O'rta darajali namuna",
        score_level=EssayRubricSample.ScoreLevel.MID,
        essay_text="Kitob o'qish yaxshi lekin hamma ham o'qimaydi.",
        expected_scores={"content": 5, "grammar": 6},
        expected_feedback="Dalillar kam va tinish belgilari yetishmaydi.",
        order=2,
    )
    return rubric


class DynamicRubricModelTests(TestCase):
    def test_max_total_score_sums_only_active_criteria(self):
        rubric = _create_sample_rubric("model-sum")
        EssayRubricCriterion.objects.create(
            rubric=rubric,
            code="archived",
            name="Faol emas",
            max_score=Decimal("5.00"),
            is_active=False,
            order=3,
        )
        self.assertEqual(rubric.max_total_score, Decimal("20.00"))

    def test_invalid_scale_descriptor_rejected(self):
        rubric = _create_sample_rubric("bad-scale")
        bad = EssayRubricCriterion(
            rubric=rubric,
            code="style",
            name="Uslub",
            max_score=Decimal("10.00"),
            scale_descriptors=[{"min": 0, "max": 15, "label": "Xato"}],
        )
        with self.assertRaises(ValidationError):
            bad.full_clean()

    def test_scale_descriptor_rejects_bool_and_inverted_range(self):
        rubric = _create_sample_rubric("bad-scale-2")
        bad = EssayRubricCriterion(
            rubric=rubric,
            code="logic",
            name="Mantiq",
            max_score=Decimal("10.00"),
            scale_descriptors=[{"min": 8, "max": 3, "label": "Teskari"}],
        )
        with self.assertRaises(ValidationError):
            bad.full_clean()

        bad_bool = EssayRubricCriterion(
            rubric=rubric,
            code="logic2",
            name="Mantiq 2",
            max_score=Decimal("10.00"),
            scale_descriptors=[{"min": True, "max": 5, "label": "Bool"}],
        )
        with self.assertRaises(ValidationError):
            bad_bool.full_clean()

    def test_topic_nullable_dynamic_rubric_fk(self):
        rubric = _create_sample_rubric("topic-link")
        topic = EssayTopic.objects.create(
            title="Kitobxonlik",
            description="Kitobxonlik haqida esse yozing.",
            dynamic_rubric=rubric,
        )
        self.assertEqual(topic.dynamic_rubric_id, rubric.pk)

    def test_admin_prompt_preview_renders(self):
        rubric = _create_sample_rubric("admin-preview")
        admin_obj = EssayRubricAdmin(EssayRubric, AdminSite())
        preview = admin_obj.prompt_preview(rubric)
        self.assertIn("cache_hash=", preview)
        self.assertIn("Mavzuning ochilishi", preview)
        self.assertIn("Yuqori darajali namuna", preview)


class PromptCachingOrderTests(TestCase):
    def test_static_prefix_identical_across_rubrics(self):
        r1 = _create_sample_rubric("cache-r1")
        r2 = EssayRubric.objects.create(
            name="Boshqa rubrika",
            slug="cache-r2",
            subject=EssayRubric.Subject.ENGLISH,
            language=EssayRubric.Language.EN,
        )
        EssayRubricCriterion.objects.create(
            rubric=r2, code="task", name="Task Response", max_score=Decimal("9.00"), order=1
        )
        p1 = build_rubric_system_prompt(r1)
        p2 = build_rubric_system_prompt(r2)
        prefix1 = p1.split("\n\nRUBRIC:")[0]
        prefix2 = p2.split("\n\nRUBRIC:")[0]
        self.assertEqual(prefix1, prefix2)

    def test_few_shot_cap_and_variable_essay_only_in_user_message(self):
        rubric = _create_sample_rubric("few-shot-cap")
        EssayRubricSample.objects.create(
            rubric=rubric,
            title="Uchinchi namuna (kesilishi kerak)",
            score_level=EssayRubricSample.ScoreLevel.LOW,
            essay_text="Juda qisqa matn.",
            order=3,
        )
        sys_prompt = build_rubric_system_prompt(rubric)
        self.assertIn("Yuqori darajali namuna", sys_prompt)
        self.assertIn("O'rta darajali namuna", sys_prompt)
        self.assertNotIn("Uchinchi namuna", sys_prompt)
        self.assertIn("0–3 (Past)", sys_prompt)
        self.assertIn("4–7 (O'rta)", sys_prompt)
        self.assertIn("8–10 (Yuqori)", sys_prompt)

        user_msg = build_rubric_user_message(
            "Men kitob o'qishni yaxshi ko'raman.",
            topic_title="Kitob va hayot",
            include_corrected_essay=False,
        )
        self.assertIn("<<BEGIN ESSAY>>", user_msg)
        self.assertIn("<<END ESSAY>>", user_msg)
        self.assertNotIn("Men kitob o'qishni yaxshi ko'raman.", sys_prompt)

    def test_cache_control_block_and_hash_invalidation(self):
        rubric = _create_sample_rubric("hash-test")
        blocks = build_rubric_system_content_blocks(rubric, enable_cache_control=True)
        self.assertIsInstance(blocks, list)
        self.assertEqual(blocks[0]["cache_control"], {"type": "ephemeral"})

        h1 = compute_rubric_version_hash(rubric)
        h2 = compute_rubric_version_hash(rubric)
        self.assertEqual(h1, h2)

        crit = rubric.criteria.first()
        crit.max_score = Decimal("12.00")
        crit.save()
        h3 = compute_rubric_version_hash(rubric)
        self.assertNotEqual(h1, h3)


class BackendScoreCalculationTests(TestCase):
    def test_backend_ignores_ai_total_and_average_and_clamps_scores(self):
        rubric = _create_sample_rubric("score-calc")
        criteria = list(rubric.criteria.filter(is_active=True).order_by("order"))

        payload = json.dumps(
            {
                "criteria_scores": [
                    {"code": "content", "name": "Mavzu", "score": 8.5, "comment": "Yaxshi."},
                    {"code": "grammar", "name": "Grammatika", "score": 999, "comment": "Haddan tashqari."},
                ],
                "total_score": 500,
                "average_score": 250,
                "percentage": 9999,
                "corrections": [
                    {
                        "original": "yaxshi kitoblar",
                        "correction": "sifatli kitoblar",
                        "explanation_uz": "Uslubiy jihatdan aniqroq.",
                    }
                ],
                "corrected_essay": "Should be stripped when disabled.",
                "overall_feedback": "Umumiy yaxshi natija.",
            }
        )
        res = parse_and_validate_dynamic_response(
            payload, criteria, include_corrected_essay=False
        )
        # content=8.5, grammar clamped 999 -> 10.0 => total=18.5, max=20.0, avg=9.25, pct=92.5
        self.assertEqual(res["total_score"], 18.5)
        self.assertEqual(res["max_total_score"], 20.0)
        self.assertEqual(res["average_score"], 9.25)
        self.assertEqual(res["percentage"], 92.5)
        self.assertIsNone(res["corrected_essay"])
        self.assertEqual(len(res["corrections"]), 1)
        self.assertEqual(res["corrections"][0]["explanation_uz"], "Uslubiy jihatdan aniqroq.")

    def test_handles_dict_criteria_scores_and_invalid_numeric_values(self):
        rubric = _create_sample_rubric("score-dict")
        criteria = list(rubric.criteria.filter(is_active=True).order_by("order"))
        calc = calculate_scores_from_criteria(
            {"content": -5, "grammar": "NaN"},
            criteria,
        )
        self.assertEqual(calc["total_score"], 0.0)
        self.assertEqual(calc["average_score"], 0.0)
        self.assertEqual(calc["percentage"], 0.0)

        calc_bool = calculate_scores_from_criteria(
            {"content": True, "grammar": 7.25},
            criteria,
        )
        self.assertEqual(calc_bool["total_score"], 7.25)
        self.assertEqual(calc_bool["average_score"], 3.63)

    def test_preserves_corrected_essay_when_enabled(self):
        rubric = _create_sample_rubric("corrected-on")
        criteria = list(rubric.criteria.filter(is_active=True).order_by("order"))
        payload = json.dumps(
            {
                "criteria_scores": [{"code": "content", "score": 7}, {"code": "grammar", "score": 8}],
                "corrections": [],
                "corrected_essay": "Bu tahrirlangan mukammal esse matni.",
                "overall_feedback": "Yaxshi.",
            }
        )
        res = parse_and_validate_dynamic_response(
            payload, criteria, include_corrected_essay=True
        )
        self.assertEqual(res["corrected_essay"], "Bu tahrirlangan mukammal esse matni.")
        self.assertEqual(res["total_score"], 15.0)


@override_settings(
    ESSAY_DYNAMIC_AI_MODEL="deepseek/deepseek-v4.1-flash-1214",
    ESSAY_DYNAMIC_AI_FALLBACK_MODELS=["deepseek/deepseek-r1-0528"],
    ESSAY_DYNAMIC_AI_MAX_RETRIES=1,
    ESSAY_DYNAMIC_AI_TIMEOUT=15.0,
)
class DynamicGraderServiceTests(TestCase):
    def test_default_model_is_deepseek_v4_1_flash_1214(self):
        self.assertEqual(get_dynamic_ai_model(), DEFAULT_DYNAMIC_MODEL)
        self.assertEqual(get_dynamic_ai_model(), "deepseek/deepseek-v4.1-flash-1214")

    def test_successful_call_with_thinking_tags_and_cached_tokens(self):
        rubric = _create_sample_rubric("svc-ok")
        raw_reply = (
            "<think>Evaluating essay carefully...</think>\n"
            "```json\n"
            + json.dumps(
                {
                    "criteria_scores": [
                        {"code": "content", "name": "Mavzu", "score": 8, "comment": "Aniq tezis."},
                        {"code": "grammar", "name": "Grammatika", "score": 7, "comment": "1 ta xato."},
                    ],
                    "corrections": [
                        {"error": "xatolik", "fixed": "xato", "izoh": "Qisqa va aniq shakl."}
                    ],
                    "corrected_essay": "Tuzatilgan matn.",
                    "overall_feedback": "Yaxshi ish.",
                }
            )
            + "\n```"
        )
        fake_client = MagicMock()
        fake_client.chat.completions.create.return_value = _make_fake_completion(
            raw_reply, prompt_tokens=600, completion_tokens=180, cached_tokens=420
        )

        res = grade_essay_with_rubric(
            "Kitob insoniyatning eng buyuk ixtirosidir.",
            rubric,
            topic_title="Kitobning ahamiyati",
            include_corrected_essay=True,
            client=fake_client,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["total_score"], 15.0)
        self.assertEqual(res["average_score"], 7.5)
        self.assertEqual(res["percentage"], 75.0)
        self.assertEqual(res["corrected_essay"], "Tuzatilgan matn.")
        self.assertEqual(res["_meta"]["model"], "deepseek/deepseek-v4.1-flash-1214")
        self.assertEqual(res["_meta"]["cached_tokens"], 420)
        self.assertFalse(res["_meta"]["fallback_used"])

        sent_kwargs = fake_client.chat.completions.create.call_args.kwargs
        self.assertEqual(sent_kwargs["model"], "deepseek/deepseek-v4.1-flash-1214")
        self.assertEqual(sent_kwargs["response_format"], {"type": "json_object"})
        self.assertEqual(sent_kwargs["messages"][0]["role"], "system")
        # DeepSeek routes use automatic prefix caching on plain string system prompts
        self.assertIsInstance(sent_kwargs["messages"][0]["content"], str)
        self.assertIn("CRITICAL:", sent_kwargs["messages"][0]["content"])

    @override_settings(
        ESSAY_DYNAMIC_AI_MODEL="anthropic/claude-3.5-haiku",
        ESSAY_DYNAMIC_AI_FALLBACK_MODELS=[],
        ESSAY_DYNAMIC_AI_MAX_RETRIES=0,
    )
    def test_retries_with_plain_string_when_cache_control_rejected(self):
        rubric = _create_sample_rubric("svc-cache-ctrl-fallback")
        unsupported = RuntimeError("Invalid parameter: cache_control ephemeral not supported")
        unsupported.status_code = 400  # type: ignore[attr-defined]
        good_json = json.dumps(
            {
                "criteria_scores": [{"code": "content", "score": 8}, {"code": "grammar", "score": 8}],
                "corrections": [],
                "overall_feedback": "Yaxshi.",
            }
        )
        fake_client = MagicMock()
        fake_client.chat.completions.create.side_effect = [
            unsupported,
            _make_fake_completion(good_json),
        ]

        res = grade_essay_with_rubric("Sinov essesi.", rubric, client=fake_client)
        self.assertTrue(res["ok"])
        first_content = fake_client.chat.completions.create.call_args_list[0].kwargs["messages"][0]["content"]
        second_content = fake_client.chat.completions.create.call_args_list[1].kwargs["messages"][0]["content"]
        self.assertIsInstance(first_content, list)
        self.assertEqual(first_content[0]["cache_control"], {"type": "ephemeral"})
        self.assertIsInstance(second_content, str)

    @patch("apps.essays.rubric_grader.time.sleep", return_value=None)
    def test_retries_on_invalid_json_then_succeeds(self, _mock_sleep):
        rubric = _create_sample_rubric("svc-retry-json")
        good_json = json.dumps(
            {
                "criteria_scores": [{"code": "content", "score": 9}, {"code": "grammar", "score": 8}],
                "corrections": [],
                "overall_feedback": "A'lo!",
            }
        )
        fake_client = MagicMock()
        fake_client.chat.completions.create.side_effect = [
            _make_fake_completion("not valid json at all {{{{"),
            _make_fake_completion(good_json),
        ]

        res = grade_essay_with_rubric("Sinov essesi.", rubric, client=fake_client)
        self.assertTrue(res["ok"])
        self.assertEqual(res["total_score"], 17.0)
        self.assertEqual(fake_client.chat.completions.create.call_count, 2)
        self.assertEqual(res["_meta"]["attempts"], 2)

    @patch("apps.essays.rubric_grader.time.sleep", return_value=None)
    def test_falls_back_to_secondary_model_after_timeout(self, _mock_sleep):
        rubric = _create_sample_rubric("svc-fallback")
        good_json = json.dumps(
            {
                "criteria_scores": [{"code": "content", "score": 6}, {"code": "grammar", "score": 7}],
                "corrections": [],
                "overall_feedback": "Fallback orqali baholandi.",
            }
        )
        fake_client = MagicMock()
        fake_client.chat.completions.create.side_effect = [
            TimeoutError("Request timed out"),
            TimeoutError("Request timed out again"),
            _make_fake_completion(good_json),
        ]

        res = grade_essay_with_rubric("Sinov essesi.", rubric, client=fake_client)
        self.assertTrue(res["ok"])
        self.assertEqual(res["total_score"], 13.0)
        self.assertEqual(res["_meta"]["model"], "deepseek/deepseek-r1-0528")
        self.assertTrue(res["_meta"]["fallback_used"])
        self.assertEqual(fake_client.chat.completions.create.call_count, 3)

    def test_retries_without_response_format_when_unsupported(self):
        rubric = _create_sample_rubric("svc-no-json-mode")
        unsupported = RuntimeError("Unsupported parameter: 'response_format' json_object")
        unsupported.status_code = 400  # type: ignore[attr-defined]
        good_json = json.dumps(
            {
                "criteria_scores": [{"code": "content", "score": 7}, {"code": "grammar", "score": 7}],
                "corrections": [],
                "overall_feedback": "OK.",
            }
        )
        fake_client = MagicMock()
        fake_client.chat.completions.create.side_effect = [
            unsupported,
            _make_fake_completion(good_json),
        ]

        res = grade_essay_with_rubric("Sinov essesi.", rubric, client=fake_client)
        self.assertTrue(res["ok"])
        second_call_kwargs = fake_client.chat.completions.create.call_args_list[1].kwargs
        self.assertNotIn("response_format", second_call_kwargs)

    @patch("apps.essays.rubric_grader.time.sleep", return_value=None)
    def test_safe_wrapper_never_crashes_on_total_failure(self, _mock_sleep):
        rubric = _create_sample_rubric("svc-safe-fail")
        fake_client = MagicMock()
        fake_client.chat.completions.create.side_effect = TimeoutError("Provider down")

        safe = grade_essay_with_rubric_safe("Sinov essesi.", rubric, client=fake_client)
        self.assertFalse(safe["ok"])
        self.assertEqual(safe["error_code"], "timeout")
        self.assertTrue(safe["retryable"])
        self.assertTrue(safe["_meta"]["fallback_used"])
        self.assertEqual(safe["total_score"], 0.0)

        with self.assertRaises(RubricGradingError):
            grade_essay_with_rubric("Sinov essesi.", rubric, client=fake_client)

    def test_empty_essay_and_empty_rubric_handled_cleanly(self):
        empty_rubric = EssayRubric.objects.create(name="Bo'sh", slug="empty-rubric")
        res_empty_essay = grade_essay_with_rubric_safe("   ", empty_rubric)
        self.assertFalse(res_empty_essay["ok"])
        self.assertEqual(res_empty_essay["error_code"], "validation_error")

        res_empty_rubric = grade_essay_with_rubric_safe("Valid essay text.", empty_rubric)
        self.assertFalse(res_empty_rubric["ok"])
        self.assertEqual(res_empty_rubric["error_code"], "validation_error")

    @override_settings(OPENROUTER_API_KEY="", DEEPSEEK_API_KEY="", ESSAY_AI_MOCK_MODE=True)
    def test_mock_mode_returns_strict_schema_offline(self):
        rubric = _create_sample_rubric("svc-mock")
        res = grade_essay_with_rubric(
            "Bu sinov uchun yozilgan esse matni.", rubric, include_corrected_essay=False
        )
        self.assertTrue(res["ok"])
        self.assertTrue(res["_meta"]["mock_mode"])
        self.assertEqual(len(res["criteria_scores"]), 2)
        self.assertIsNone(res["corrected_essay"])


class DynamicRubricAPIRBACTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            email="admin_rubric@test.uz",
            password="StrongPassword123!",
            role="admin",
            is_active=True,
        )
        self.teacher = User.objects.create_user(
            email="teacher_rubric@test.uz",
            password="StrongPassword123!",
            role="teacher",
            is_active=True,
        )
        self.student = User.objects.create_user(
            email="student_rubric@test.uz",
            password="StrongPassword123!",
            role="student",
            is_active=True,
        )
        self.rubric = _create_sample_rubric("api-rbac-rubric")

    def test_unauthenticated_blocked(self):
        resp = self.client.get("/api/v1/panel/essay-rubrics/")
        self.assertEqual(resp.status_code, 401)

    def test_student_and_teacher_forbidden_on_admin_crud(self):
        for user in (self.student, self.teacher):
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get("/api/v1/panel/essay-rubrics/").status_code, 403)
            self.assertEqual(
                self.client.post("/api/v1/panel/essay-rubrics/", {"name": "X", "slug": "x"}, format="json").status_code,
                403,
            )
            self.assertEqual(
                self.client.delete(f"/api/v1/panel/essay-rubrics/{self.rubric.pk}/").status_code,
                403,
            )

    def test_teacher_can_list_active_rubrics_student_cannot(self):
        self.client.force_authenticate(user=self.teacher)
        resp_t = self.client.get("/api/v1/essays/rubrics/")
        self.assertEqual(resp_t.status_code, 200)
        self.assertEqual(len(resp_t.data["results"]), 1)

        self.client.force_authenticate(user=self.student)
        resp_s = self.client.get("/api/v1/essays/rubrics/")
        self.assertEqual(resp_s.status_code, 403)

    def test_admin_full_crud_and_prompt_preview(self):
        self.client.force_authenticate(user=self.admin)

        create_payload = {
            "name": "IELTS Dynamic",
            "slug": "ielts-dynamic",
            "subject": "english",
            "language": "uz",
            "criteria": [
                {
                    "code": "tr",
                    "name": "Task Response",
                    "max_score": 10,
                    "scale_descriptors": [
                        {"min": 0, "max": 3, "label": "Past", "description": "Zaif"},
                        {"min": 4, "max": 7, "label": "O'rta", "description": "Yaxshi"},
                        {"min": 8, "max": 10, "label": "Yuqori", "description": "A'lo"},
                    ],
                }
            ],
            "samples": [
                {
                    "title": "Sample 1",
                    "score_level": "high",
                    "essay_text": "Education transforms society profoundly.",
                    "expected_scores": {"tr": 9},
                    "expected_feedback": "Aniq va asosli.",
                }
            ],
        }
        r_create = self.client.post("/api/v1/panel/essay-rubrics/", create_payload, format="json")
        self.assertEqual(r_create.status_code, 201, r_create.data)
        rid = r_create.data["id"]
        self.assertEqual(r_create.data["max_total_score"], 10.0)
        self.assertEqual(len(r_create.data["samples"]), 1)

        r_patch = self.client.patch(
            f"/api/v1/panel/essay-rubrics/{rid}/",
            {"name": "IELTS Dynamic Updated"},
            format="json",
        )
        self.assertEqual(r_patch.status_code, 200)
        self.assertEqual(r_patch.data["version"], 2)

        r_preview = self.client.get(f"/api/v1/panel/essay-rubrics/{rid}/preview-prompt/")
        self.assertEqual(r_preview.status_code, 200)
        self.assertIn("Task Response", r_preview.data["system_prompt"])
        self.assertEqual(r_preview.data["model"], DEFAULT_DYNAMIC_MODEL)

        r_del = self.client.delete(f"/api/v1/panel/essay-rubrics/{rid}/")
        self.assertEqual(r_del.status_code, 204)

    @patch("apps.webapi.views_essay_rubrics.grade_essay_with_rubric_safe")
    def test_student_cannot_spoof_corrected_essay_tier_flag(self, mock_grade):
        mock_grade.return_value = {
            "ok": True,
            "criteria_scores": [],
            "total_score": 14.0,
            "max_total_score": 20.0,
            "average_score": 7.0,
            "percentage": 70.0,
            "corrections": [],
            "corrected_essay": None,
            "overall_feedback": "Yaxshi.",
            "_meta": {"model": DEFAULT_DYNAMIC_MODEL},
        }
        self.client.force_authenticate(user=self.student)
        resp = self.client.post(
            f"/api/v1/essays/rubrics/{self.rubric.pk}/grade/",
            {"essay_text": "Mening essem.", "include_corrected_essay": True},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        # Backend must ignore client's include_corrected_essay=True for FREE student
        self.assertFalse(mock_grade.call_args.kwargs["include_corrected_essay"])
        # Operational metadata stripped for non-admin users
        self.assertNotIn("_meta", resp.data)
        self.assertTrue(should_include_corrected_essay(self.admin, self.rubric))
