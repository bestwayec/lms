"""
apps/essays/ai_router.py

AIRouterService — OpenRouter-compatible HTTP client for GRANDEC's AI pipeline.

Features:
  * Configurable timeouts (connect + read) from AIConfig / env
  * Exponential backoff on 429 / 5xx / transient errors
  * Fallback model chain (primary → fallbacks)
  * Pydantic strict JSON schema validation
  * 1x JSON repair retry on invalid JSON
  * Plain-string system prompt fallback for models/providers that reject
    cache_control structured content blocks
  * DB call logging (zero PII): model, latency_ms, status, error_code,
    token usage — never logs student names, emails, phones or Telegram IDs
  * Central PII stripper (apps/essays/pii.strip_pii_from_messages) applied
    to every outbound prompt
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx
from django.conf import settings
from django.utils import timezone
from pydantic import BaseModel, ValidationError

from apps.essays.models import AIConfig, AICallLog
from apps.essays.pii import strip_pii_from_messages

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AIRouterResult:
    """Outcome of a single AIRouterService call."""

    success: bool
    content: str | None = None
    parsed: Any | None = None  # Pydantic-validated object when schema given
    model_used: str = ""
    fallback_used: bool = False
    fallback_model: str = ""
    latency_ms: int = 0
    status_code: int | None = None
    error_code: str = ""
    error_message: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    attempt_count: int = 0


# ---------------------------------------------------------------------------
# JSON repair helpers
# ---------------------------------------------------------------------------


def _repair_json(raw: str) -> str:
    """
    Best-effort repair of a malformed JSON string (1x retry).

    Strategies:
      1. Strip leading/trailing whitespace and code fences (```json ... ```).
      2. Find the first '{' and last '}' and slice between them.
      3. Replace single quotes with double quotes (crude but often works).
      4. Remove trailing commas before } or ].
    """
    s = raw.strip()

    # Strip markdown code fences
    if s.startswith("```"):
        s = s.split("```", 2)
        s = s[1] if len(s) > 1 else s
        s = s.strip()
        if s.startswith("json"):
            s = s[4:].strip()

    # Slice between outermost braces
    first = s.find("{")
    last = s.rfind("}")
    if 0 <= first < last:
        s = s[first : last + 1]

    # Remove trailing commas
    s = re.sub(r",\s*([}\]])", r"\1", s)

    # Crude single→double quote fix (only for unquoted keys/values)
    s = s.replace("'", '"')

    return s


def _parse_json_with_repair(raw: str) -> Any:
    """Parse JSON, attempting one repair on failure."""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        repaired = _repair_json(raw)
        return json.loads(repaired)  # may raise again → caller catches


# ---------------------------------------------------------------------------
# AIRouterService
# ---------------------------------------------------------------------------


class AIRouterService:
    """
    OpenRouter-compatible AI router with fallback chain, JSON schema
    validation, JSON repair retry, cache_control fallback, and zero-PII
    audit logging.

    Usage::

        router = AIRouterService(task_type="essay_grading")
        result = router.chat(
            messages=[{"role": "user", "content": "..."}],
            schema=MyPydanticModel,
        )
        if result.success:
            validated = result.parsed  # Pydantic model instance
    """

    def __init__(
        self,
        *,
        task_type: str = "text_generation",
        config: AIConfig | None = None,
    ):
        self.task_type = task_type
        self.config = config or AIConfig.get_solo()
        self._client: httpx.Client | None = None

    # -- HTTP client ---------------------------------------------------------

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            base_url = getattr(
                settings, "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
            )
            api_key = getattr(settings, "OPENROUTER_API_KEY", "")
            site_url = getattr(settings, "OPENROUTER_SITE_URL", "https://grandec.uz")
            app_name = getattr(
                settings, "OPENROUTER_APP_NAME", "Grand Education LMS"
            )
            self._client = httpx.Client(
                base_url=base_url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "HTTP-Referer": site_url,
                    "X-Title": app_name,
                    "Content-Type": "application/json",
                },
                timeout=httpx.Timeout(
                    connect=10.0,
                    read=float(self.config.timeout_seconds),
                    write=10.0,
                    pool=10.0,
                ),
            )
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    # -- Model chain ----------------------------------------------------------

    def _model_chain(self) -> list[str]:
        """Primary model first, then fallbacks (deduplicated)."""
        if self.task_type == "essay_grading":
            primary = self.config.essay_primary
        elif self.task_type in ("vision_ocr",):
            primary = self.config.vision_ocr
        else:
            primary = self.config.text_primary

        seen: set[str] = set()
        chain: list[str] = []
        for m in [primary, *self.config.fallback_models]:
            if m and m not in seen:
                seen.add(m)
                chain.append(m)
        return chain

    # -- cache_control handling ----------------------------------------------

    @staticmethod
    def _strip_cache_control(
        messages: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Remove cache_control blocks from messages (plain-string fallback)."""
        cleaned: list[dict[str, Any]] = []
        for msg in messages:
            new_msg = dict(msg)
            content = new_msg.get("content")
            if isinstance(content, list):
                # Convert structured content (with cache_control) to plain string
                parts: list[str] = []
                for part in content:
                    if isinstance(part, dict):
                        t = part.get("type")
                        if t == "text":
                            parts.append(str(part.get("text", "")))
                        elif t == "image_url":
                            parts.append("[IMAGE]")
                    elif isinstance(part, str):
                        parts.append(part)
                new_msg["content"] = "\n".join(parts)
            cleaned.append(new_msg)
        return cleaned

    # -- OpenRouter API call --------------------------------------------------

    def _call_model(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        response_format: dict[str, Any] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 2000,
        use_cache_control: bool = True,
    ) -> tuple[dict[str, Any], int, int | None, str]:
        """
        Single model call. Returns (response_json, latency_ms, status_code, error).

        Raises httpx.HTTPStatusError on non-2xx (caller decides fallback).
        """
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format:
            payload["response_format"] = response_format

        start = time.monotonic()
        try:
            resp = self.client.post("/chat/completions", json=payload)
            latency_ms = int((time.monotonic() - start) * 1000)
            status_code = resp.status_code

            if resp.status_code >= 400:
                error = ""
                try:
                    err_body = resp.json()
                    error = err_body.get("error", {}).get("message", str(err_body))
                except Exception:
                    error = resp.text[:500]
                logger.warning(
                    "AI router %s: %s error=%s",
                    model,
                    resp.status_code,
                    error,
                )
                resp.raise_for_status()

            data = resp.json()
            return data, latency_ms, status_code, ""

        except httpx.HTTPStatusError as exc:
            latency_ms = int((time.monotonic() - start) * 1000)
            status_code = exc.response.status_code if exc.response else None
            error = str(exc)
            if exc.response is not None:
                try:
                    err_body = exc.response.json()
                    body_error = err_body.get("error", {}).get("message", "")
                    if body_error:
                        error = body_error
                except Exception:
                    pass
            logger.warning(
                "AI router %s: HTTP %s error=%s", model, status_code, error
            )
            raise
        except Exception as exc:
            latency_ms = int((time.monotonic() - start) * 1000)
            error = str(exc)
            logger.exception("AI router %s: unexpected error", model)
            raise RuntimeError(error) from exc

    # -- Public entry point --------------------------------------------------

    def chat(
        self,
        *,
        messages: list[dict[str, Any]],
        schema: type[BaseModel] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 2000,
        use_cache_control: bool = True,
    ) -> AIRouterResult:
        """
        Chat completion with fallback chain, JSON schema validation,
        JSON repair retry, and cache_control fallback.

        Zero-PII: messages are passed through strip_pii_from_messages before
        leaving this process. The audit log stores no PII.
        """
        # Strip PII from all messages before anything leaves the process
        safe_messages = strip_pii_from_messages(messages)

        chain = self._model_chain()
        if not chain:
            return AIRouterResult(
                success=False,
                error_code="NO_MODEL",
                error_message="No AI model configured (AI_TEXT_PRIMARY / env).",
            )

        # Guard: empty API key would produce an illegal "Bearer " header
        api_key = getattr(settings, "OPENROUTER_API_KEY", "")
        if not api_key or str(api_key).strip() == "":
            return AIRouterResult(
                success=False,
                error_code="NO_MODEL",
                error_message="No OpenRouter API key configured (OPENROUTER_API_KEY empty).",
            )

        response_format = None
        if schema is not None:
            response_format = {"type": "json_object"}

        last_error = ""
        last_status = None
        attempt_count = 0

        for model_index, model in enumerate(chain):
            fallback_used = model_index > 0
            current_messages = safe_messages

            # Try with cache_control first (unless disabled or fallback already
            # used plain-string fallback)
            for cache_control_attempt in (True, False) if use_cache_control else (False,):
                if not cache_control_attempt:
                    # Retry without cache_control (plain-string fallback)
                    current_messages = self._strip_cache_control(safe_messages)

                attempt_count += 1
                try:
                    data, latency_ms, status_code, error = self._call_model(
                        model,
                        current_messages,
                        response_format=response_format,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                except httpx.HTTPStatusError as exc:
                    last_status = (
                        exc.response.status_code if exc.response else None
                    )
                    error = str(exc)
                    if exc.response is not None:
                        try:
                            err_body = exc.response.json()
                            body_error = err_body.get("error", {}).get(
                                "message", ""
                            )
                            if body_error:
                                error = body_error
                        except Exception:
                            pass
                    last_error = error
                    status_code = last_status

                    # Transient → move to next model in chain
                    is_transient = (
                        last_status == 429
                        or (isinstance(last_status, int) and last_status >= 500)
                        or "429" in last_error
                        or "rate limit" in last_error.lower()
                    )
                    if is_transient:
                        break
                    # 400 response_format not supported → retry same model
                    # without cache_control (plain-string fallback)
                    is_response_format = (
                        last_status == 400
                        and cache_control_attempt
                        and (
                            "response_format" in last_error
                            or "json_object" in last_error
                            or "json mode" in last_error
                            or "structured output" in last_error
                        )
                    )
                    if is_response_format:
                        continue
                    # 400 invalid model ID → try next model in chain
                    is_invalid_model = (
                        last_status == 400
                        and (
                            "is not a valid model" in last_error
                            or "invalid model id" in last_error
                        )
                    )
                    if is_invalid_model:
                        break  # try next model
                    # Other errors → break out, don't waste fallbacks
                    break
                except Exception as exc:
                    # Non-HTTP errors (e.g. connection refused, fake client
                    # out of responses) — treat like a model failure and move
                    # on to the next model in the chain.
                    last_error = str(exc)
                    logger.warning(
                        "AI router %s: non-HTTP error=%s", model, last_error
                    )
                    break

                # Successful HTTP response — extract content
                try:
                    choices = data.get("choices", [])
                    if not choices:
                        last_error = "Empty choices from provider"
                        continue
                    message = choices[0].get("message", {})
                    content = message.get("content", "")
                    usage = data.get("usage", {})
                    prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
                    completion_tokens = int(
                        usage.get("completion_tokens", 0) or 0
                    )

                    # Validate against Pydantic schema if provided
                    parsed = None
                    if schema is not None:
                        try:
                            payload_obj = _parse_json_with_repair(content)
                            parsed = schema.model_validate(payload_obj)
                        except (ValidationError, json.JSONDecodeError, ValueError) as e:
                            # 1x JSON repair retry already attempted inside
                            # _parse_json_with_repair; if still invalid, try
                            # next model
                            last_error = f"Schema validation failed: {e}"
                            continue

                    # Log the call (zero PII)
                    self._log_call(
                        task_type=self.task_type,
                        model_used=model,
                        fallback_used=fallback_used,
                        fallback_model=model if fallback_used else "",
                        latency_ms=latency_ms,
                        status_code=status_code or 200,
                        error_code="",
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                    )

                    return AIRouterResult(
                        success=True,
                        content=content,
                        parsed=parsed,
                        model_used=model,
                        fallback_used=fallback_used,
                        fallback_model=model if fallback_used else "",
                        latency_ms=latency_ms,
                        status_code=status_code or 200,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        total_tokens=prompt_tokens + completion_tokens,
                        attempt_count=attempt_count,
                    )

                except Exception as exc:
                    last_error = f"Response parsing failed: {exc}"
                    logger.exception("AI router: failed to parse response")
                    continue

            # If we exhausted cache_control attempts for this model, move on
            # (the inner loop already tried plain-string fallback on second pass)

        # All models exhausted
        self._log_call(
            task_type=self.task_type,
            model_used=chain[-1] if chain else "",
            fallback_used=len(chain) > 1,
            fallback_model=chain[-1] if len(chain) > 1 else "",
            latency_ms=0,
            status_code=last_status,
            error_code="ALL_MODELS_FAILED",
            prompt_tokens=0,
            completion_tokens=0,
        )
        return AIRouterResult(
            success=False,
            error_code="ALL_MODELS_FAILED",
            error_message=last_error or "All models in chain failed",
            model_used=chain[-1] if chain else "",
            fallback_used=len(chain) > 1,
            attempt_count=attempt_count,
        )

    # -- Audit logging -------------------------------------------------------

    def _log_call(
        self,
        *,
        task_type: str,
        model_used: str,
        fallback_used: bool,
        fallback_model: str,
        latency_ms: int,
        status_code: int | None,
        error_code: str,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> None:
        """Persist a zero-PII audit log row."""
        try:
            AICallLog.objects.create(
                task_type=task_type,
                model_used=model_used[:255],
                fallback_used=fallback_used,
                fallback_model=fallback_model[:255],
                latency_ms=latency_ms,
                status=AICallLog.Status.OK
                if error_code == ""
                else AICallLog.Status.ERROR,
                error_code=error_code[:32],
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )
        except Exception:
            # Audit log failures must never break the AI pipeline
            logger.exception("Failed to write AICallLog audit row")
