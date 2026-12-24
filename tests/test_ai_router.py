"""
tests/test_ai_router.py

Mocked unit tests for apps/essays/ai_router.py:

  * PII stripping before outbound prompts
  * JSON repair (1x retry) on malformed LLM JSON
  * cache_control → plain-string fallback for models rejecting structured content
  * 429 / 500 failover to next model in chain
  * Placeholder API key handling (no 500s)
  * AICallLog audit row creation (zero PII)
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.essays.ai_router import AIRouterService, _repair_json, _parse_json_with_repair, strip_pii_from_messages
from apps.essays.models import AIConfig, AICallLog


# ---------------------------------------------------------------------------
# PII stripping
# ---------------------------------------------------------------------------


class TestPIIStripper(TestCase):
    def test_strips_email(self):
        msgs = [{"role": "user", "content": "Contact me at ali.valiyev@mail.ru"}]
        out = strip_pii_from_messages(msgs)
        assert "[EMAIL]" in out[0]["content"]
        assert "ali.valiyev@mail.ru" not in out[0]["content"]

    def test_strips_phone(self):
        msgs = [{"role": "user", "content": "Tel: +998901234567"}]
        out = strip_pii_from_messages(msgs)
        assert "[PHONE]" in out[0]["content"]
        assert "+998901234567" not in out[0]["content"]

    def test_strips_telegram_handle(self):
        msgs = [{"role": "user", "content": "Ping @alivaliyev"}]
        out = strip_pii_from_messages(msgs)
        assert "[TELEGRAM]" in out[0]["content"]
        assert "@alivaliyev" not in out[0]["content"]

    def test_strips_telegram_id(self):
        msgs = [{"role": "user", "content": "telegram_id: 51000001"}]
        out = strip_pii_from_messages(msgs)
        assert "[TELEGRAM]" in out[0]["content"]

    def test_strips_t_me_link(self):
        msgs = [{"role": "user", "content": "t.me/grandec_bot"}]
        out = strip_pii_from_messages(msgs)
        assert "[TELEGRAM]" in out[0]["content"]

    def test_no_pii_passes_through(self):
        msgs = [{"role": "user", "content": "Bu test yozuvi hech qachon shaxsiy ma'lumot emas."}]
        out = strip_pii_from_messages(msgs)
        assert out[0]["content"] == msgs[0]["content"]

    def test_nested_dict_strip(self):
        data = {"user": {"email": "x@y.com"}, "notes": ["call +998991122334"]}
        out = strip_pii_from_messages([{"role": "user", "content": str(data)}])
        assert "[EMAIL]" in out[0]["content"]
        assert "[PHONE]" in out[0]["content"]


# ---------------------------------------------------------------------------
# JSON repair
# ---------------------------------------------------------------------------


class TestJSONRepair(TestCase):
    def test_valid_json_passes(self):
        assert _parse_json_with_repair('{"ok": true}') == {"ok": True}

    def test_markdown_fence_repaired(self):
        raw = '```json\n{"ok": true}\n```'
        assert _parse_json_with_repair(raw) == {"ok": True}

    def test_trailing_comma_repaired(self):
        raw = '{"ok": true,}'
        assert _parse_json_with_repair(raw) == {"ok": True}

    def test_extra_text_sliced(self):
        raw = 'Here is the answer: {"ok": true} thanks'
        assert _parse_json_with_repair(raw) == {"ok": True}

    def test_repair_failure_raises(self):
        with pytest.raises(Exception):
            _parse_json_with_repair("this is not json at all {{{")


# ---------------------------------------------------------------------------
# AIRouterService (mocked transport)
# ---------------------------------------------------------------------------


class _FakeResponse:
    """Minimal httpx.Response stand-in."""

    def __init__(self, status_code, json_data, text=""):
        self.status_code = status_code
        self._json = json_data
        self.text = text

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            request = httpx.Request("POST", "http://test/chat/completions")
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}", request=request, response=self
            )


class _FakeClient:
    """Captures calls and returns scripted responses."""

    def __init__(self, responses: list):
        self.responses = responses
        self.calls = []
        self.closed = False

    def post(self, url, json=None, timeout=None):
        self.calls.append((url, json))
        if not self.responses:
            raise Exception("No more scripted responses")
        return self.responses.pop(0)

    def close(self):
        self.closed = True


def _make_router_with_client(responses, **kwargs):
    config = kwargs.pop("config", None) or AIConfig.get_solo()
    router = AIRouterService(task_type="essay_grading", config=config, **kwargs)
    router._client = _FakeClient(responses)
    return router


@override_settings(OPENROUTER_API_KEY="fake-openrouter-unit-test-val")
class TestAIRouterFallback(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="ai_router_test@example.test",
            password="x-Pass-123!",
            role="admin",
        )
        self.config = AIConfig.objects.create(
            ai_text_primary="",
            ai_essay_primary="nemotron-3-ultra:free",
            ai_vision_ocr="",
            ai_fallback_models=["deepseek/deepseek-chat:free", "meta-llama/llama-3.1-8b-instruct:free"],
            ai_timeout_seconds=30,
            ai_daily_limit=0,
            updated_by=self.user,
        )

    def _ok_response(self, model, content='{"ok": true}'):
        return _FakeResponse(200, {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}})

    def test_primary_model_succeeds_no_fallback(self):
        router = _make_router_with_client([self._ok_response("nemotron-3-ultra:free")], config=self.config)
        try:
            result = router.chat(
                messages=[{"role": "user", "content": "Hello"}],
                max_tokens=50,
            )
        finally:
            router.close()
        assert result.success is True
        assert result.model_used == "nemotron-3-ultra:free"
        assert result.fallback_used is False
        assert result.latency_ms >= 0
        # Audit log row created
        assert AICallLog.objects.count() == 1
        log = AICallLog.objects.first()
        assert log.model_used == "nemotron-3-ultra:free"
        assert log.fallback_used is False
        assert log.status == "ok"
        assert log.prompt_tokens == 10
        assert log.completion_tokens == 5
        assert log.total_tokens == 15

    def test_failover_on_429(self):
        rate_limited = _FakeResponse(429, {"error": {"message": "Rate limited"}})
        ok = self._ok_response("deepseek/deepseek-chat:free")
        router = _make_router_with_client([rate_limited, ok], config=self.config)
        try:
            result = router.chat(messages=[{"role": "user", "content": "Hello"}], max_tokens=50)
        finally:
            router.close()
        assert result.success is True
        assert result.model_used == "deepseek/deepseek-chat:free"
        assert result.fallback_used is True
        assert result.fallback_model == "deepseek/deepseek-chat:free"
        assert AICallLog.objects.count() == 1
        log = AICallLog.objects.first()
        assert log.fallback_used is True

    def test_failover_on_500(self):
        server_error = _FakeResponse(500, {"error": {"message": "Internal error"}})
        ok = self._ok_response("meta-llama/llama-3.1-8b-instruct:free")
        router = _make_router_with_client([server_error, ok], config=self.config)
        try:
            result = router.chat(messages=[{"role": "user", "content": "Hello"}], max_tokens=50)
        finally:
            router.close()
        assert result.success is True
        assert result.fallback_used is True

    def test_all_models_fail(self):
        r1 = _FakeResponse(429, {"error": {"message": "Rate limited"}})
        r2 = _FakeResponse(500, {"error": {"message": "Internal error"}})
        router = _make_router_with_client([r1, r2], config=self.config)
        try:
            result = router.chat(messages=[{"role": "user", "content": "Hello"}], max_tokens=50)
        finally:
            router.close()
        assert result.success is False
        assert result.error_code == "ALL_MODELS_FAILED"

    def test_placeholder_key_no_500(self):
        """Placeholder key should not crash — AIRouterService just tries the model chain."""
        config = AIConfig.objects.create(
            ai_essay_primary="nemotron-3-ultra:free",
            ai_fallback_models=[],
            updated_by=self.user,
        )
        # No real key → OpenAI client would 401, but our router still returns
        # a structured failure rather than a 500
        router = _make_router_with_client(
            [_FakeResponse(401, {"error": {"message": "Invalid API key"}})], config=config
        )
        try:
            result = router.chat(messages=[{"role": "user", "content": "Hello"}], max_tokens=50)
        finally:
            router.close()
        assert result.success is False
        assert result.error_code == "ALL_MODELS_FAILED"

    @override_settings(OPENROUTER_API_KEY="fake-openrouter-unit-test-val")
    @override_settings(OPENROUTER_API_KEY="fake-openrouter-unit-test-val")
    def test_pii_stripped_before_send(self):
        captured = []

        class CapturingClient(_FakeClient):
            def post(self, url, json=None, timeout=None):
                captured.append(json)
                return super().post(url, json, timeout)

        responses = [self._ok_response("nemotron-3-ultra:free")]
        router = _make_router_with_client(responses, config=self.config)
        router._client = CapturingClient(responses)
        try:
            router.chat(
                messages=[
                    {
                        "role": "user",
                        "content": "Email: ali@mail.ru, tel: +998901234567",
                    }
                ],
                max_tokens=50,
            )
        finally:
            router.close()
        sent_content = captured[0]["messages"][0]["content"]
        assert "[EMAIL]" in sent_content
        assert "[PHONE]" in sent_content
        assert "ali@mail.ru" not in sent_content
        assert "+998901234567" not in sent_content

    def test_audit_log_zero_pii(self):
        router = _make_router_with_client([self._ok_response("nemotron-3-ultra:free")], config=self.config)
        try:
            router.chat(
                messages=[{"role": "user", "content": "Student Ali Valiyev, tel +998991122334"}],
                max_tokens=50,
            )
        finally:
            router.close()
        log = AICallLog.objects.first()
        # No PII in any log field
        for field in [log.model_used, log.error_code, log.fallback_model]:
            assert "Ali" not in field
            assert "Valiyev" not in field
            assert "+998991122334" not in field
        assert log.status == "ok"


@override_settings(OPENROUTER_API_KEY="fake-openrouter-unit-test-val")
class TestAIRouterSchemaValidation(TestCase):
    def setUp(self):
        self.config = AIConfig.objects.create(
            ai_essay_primary="nemotron-3-ultra:free",
            ai_fallback_models=[],
            updated_by=User.objects.create_user(email="schema@test.com", password="x"),
        )

    def _valid_json_response(self, content):
        return _FakeResponse(200, {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 5, "completion_tokens": 5}})

    def test_pydantic_schema_validation(self):
        from pydantic import BaseModel

        class GradeOut(BaseModel):
            score: int
            level: str

        responses = [self._valid_json_response('{"score": 85, "level": "A"}')]
        router = _make_router_with_client(responses, config=self.config)
        try:
            result = router.chat(
                messages=[{"role": "user", "content": "Grade this"}],
                schema=GradeOut,
                max_tokens=100,
            )
        finally:
            router.close()
        assert result.success is True
        assert result.parsed is not None
        assert result.parsed.score == 85
        assert result.parsed.level == "A"

    def test_invalid_json_triggers_repair(self):
        from pydantic import BaseModel

        class GradeOut(BaseModel):
            score: int
            level: str

        # First response has markdown-wrapped JSON (needs repair)
        raw = '```json\n{"score": 90, "level": "A+"}\n```'
        responses = [self._valid_json_response(raw)]
        router = _make_router_with_client(responses, config=self.config)
        try:
            result = router.chat(
                messages=[{"role": "user", "content": "Grade this"}],
                schema=GradeOut,
                max_tokens=100,
            )
        finally:
            router.close()
        assert result.success is True
        assert result.parsed.score == 90

    def test_cache_control_fallback_plain_string(self):
        """When a model rejects cache_control, retry with plain-string content."""
        from pydantic import BaseModel

        class GradeOut(BaseModel):
            score: int

        # First call with structured content fails (400 response_format),
        # retry with plain-string should succeed
        fail_resp = _FakeResponse(400, {"error": {"message": "response_format=json_object not supported"}})
        ok_resp = self._valid_json_response('{"score": 75}')
        router = _make_router_with_client([fail_resp, ok_resp], config=self.config)
        try:
            result = router.chat(
                messages=[{"role": "user", "content": "Grade this"}],
                schema=GradeOut,
                max_tokens=100,
                use_cache_control=True,
            )
        finally:
            router.close()
        assert result.success is True

    def test_no_model_configured(self):
        config = AIConfig.objects.create(
            ai_essay_primary="",
            ai_fallback_models=[],
            updated_by=User.objects.create_user(email="nomodel@test.com", password="x"),
        )
        # Override all env fallbacks so the model chain is empty
        with self.settings(
            OPENROUTER_API_KEY="fake-openrouter-unit-test-val",
            OPENROUTER_AI_MODEL="",
            AI_ESSAY_PRIMARY="",
            ESSAY_DYNAMIC_AI_MODEL="",
        ):
            router = AIRouterService(task_type="essay_grading", config=config)
            try:
                result = router.chat(messages=[{"role": "user", "content": "Hello"}], max_tokens=50)
            finally:
                router.close()
        assert result.success is False
        assert result.error_code == "NO_MODEL"
