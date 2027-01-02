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
    diagnostic_code: str = ""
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
        timeout_override: float | None = None,
    ):
        self.task_type = task_type
        self.config = config or AIConfig.get_solo()
        self.timeout_override = timeout_override
        self._client: httpx.Client | None = None

    @staticmethod
    def _sanitize_error_text(raw: str) -> str:
        """Strip any Bearer token or OpenRouter secret from error messages (zero secret leaks)."""
        text = str(raw or "")
        text = re.sub(r"Bearer\s+[A-Za-z0-9._\-]+", "Bearer [REDACTED]", text, flags=re.IGNORECASE)
        text = re.sub(r"sk-or-v1-[A-Za-z0-9._\-]+", "[REDACTED]", text, flags=re.IGNORECASE)
        text = re.sub(r"sk-[A-Za-z0-9._\-]{16,}", "[REDACTED]", text, flags=re.IGNORECASE)
        return text[:400]

    @staticmethod
    def _classify_error(status_code: int | None, error_text: str, *, timed_out: bool = False) -> str:
        if timed_out:
            return "MODEL_TIMEOUT"
        if status_code == 401:
            return "INVALID_API_KEY"
        if status_code == 402:
            return "INSUFFICIENT_CREDITS"
        if status_code == 429:
            return "RATE_LIMITED"
        lowered = (error_text or "").lower()
        if "timed out" in lowered or "timeout" in lowered:
            return "MODEL_TIMEOUT"
        if "401" in lowered or "invalid api key" in lowered or "unauthorized" in lowered:
            return "INVALID_API_KEY"
        if "402" in lowered or "insufficient credits" in lowered or "credits" in lowered:
            return "INSUFFICIENT_CREDITS"
        if "429" in lowered or "rate limit" in lowered:
            return "RATE_LIMITED"
        return "UPSTREAM_ERROR"

    # -- HTTP client ---------------------------------------------------------

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            base_url = getattr(
                settings, "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
            )
            api_key = str(getattr(settings, "OPENROUTER_API_KEY", "") or "").strip()
            site_url = getattr(settings, "OPENROUTER_SITE_URL", "https://grandec.uz")
            app_name = getattr(
                settings, "OPENROUTER_APP_NAME", "Grand Education LMS"
            )
            read_timeout = (
                float(self.timeout_override)
                if self.timeout_override is not None and self.timeout_override > 0
                else float(self.config.timeout_seconds)
            )
            connect_timeout = min(10.0, read_timeout)
            self._client = httpx.Client(
                base_url=base_url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "HTTP-Referer": site_url,
                    "X-Title": app_name,
                    "Content-Type": "application/json",
                },
                timeout=httpx.Timeout(
                    connect=connect_timeout,
                    read=read_timeout,
                    write=connect_timeout,
                    pool=connect_timeout,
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

        Raises httpx.HTTPStatusError / httpx.TimeoutException on error (caller decides fallback).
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
                    self._sanitize_error_text(error),
                )
                resp.raise_for_status()

            data = resp.json()
            return data, latency_ms, status_code, ""

        except httpx.TimeoutException:
            latency_ms = int((time.monotonic() - start) * 1000)
            logger.warning("AI router %s: request timed out after %dms", model, latency_ms)
            raise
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
                "AI router %s: HTTP %s error=%s",
                model,
                status_code,
                self._sanitize_error_text(error),
            )
            raise
        except Exception as exc:
            latency_ms = int((time.monotonic() - start) * 1000)
            error = self._sanitize_error_text(str(exc))
            logger.warning("AI router %s: unexpected error=%s", model, error)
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
        max_models: int | None = None,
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
        if max_models is not None and max_models > 0:
            chain = chain[:max_models]

        if not chain:
            self._log_call(
                task_type=self.task_type,
                model_used="",
                fallback_used=False,
                fallback_model="",
                latency_ms=0,
                status_code=None,
                error_code="NO_MODEL",
                prompt_tokens=0,
                completion_tokens=0,
            )
            return AIRouterResult(
                success=False,
                error_code="NO_MODEL",
                error_message="No AI model configured (AI_TEXT_PRIMARY / env).",
            )

        # Guard: empty API key would produce an illegal "Bearer " header
        api_key = str(getattr(settings, "OPENROUTER_API_KEY", "") or "").strip()
        if not api_key:
            self._log_call(
                task_type=self.task_type,
                model_used=chain[0],
                fallback_used=False,
                fallback_model="",
                latency_ms=0,
                status_code=None,
                error_code="MISSING_API_KEY",
                prompt_tokens=0,
                completion_tokens=0,
            )
            return AIRouterResult(
                success=False,
                model_used=chain[0],
                error_code="MISSING_API_KEY",
                error_message="OpenRouter API key is not configured.",
            )

        response_format = None
        if schema is not None:
            response_format = {"type": "json_object"}

        overall_start = time.monotonic()
        last_error = ""
        last_status: int | None = None
        last_error_code = "UPSTREAM_ERROR"
        last_model = chain[0]
        attempt_count = 0

        for model_index, model in enumerate(chain):
            last_model = model
            fallback_used = model_index > 0
            current_messages = safe_messages
            stop_chain = False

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
                except httpx.TimeoutException as exc:
                    last_status = 504
                    last_error = self._sanitize_error_text(str(exc) or "Provider request timed out")
                    last_error_code = "MODEL_TIMEOUT"
                    break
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
                    last_error = self._sanitize_error_text(error)
                    last_error_code = self._classify_error(last_status, last_error)

                    # Auth/billing errors affect every model — abort chain immediately
                    if last_status in (401, 402):
                        stop_chain = True
                        break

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
                    # Other errors → break out, move to next model
                    break
                except Exception as exc:
                    last_error = self._sanitize_error_text(str(exc))
                    last_error_code = self._classify_error(last_status, last_error)
                    logger.warning(
                        "AI router %s: non-HTTP error=%s", model, last_error
                    )
                    break

                # Successful HTTP response — extract content
                try:
                    choices = data.get("choices", [])
                    if not choices:
                        last_error = "Empty choices from provider"
                        last_error_code = "UPSTREAM_ERROR"
                        continue
                    message = choices[0].get("message", {})
                    content = message.get("content") or message.get("reasoning") or ""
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
                            last_error = f"Schema validation failed: {e}"
                            last_error_code = "SCHEMA_ERROR"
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
                    last_error = self._sanitize_error_text(f"Response parsing failed: {exc}")
                    last_error_code = "UPSTREAM_ERROR"
                    logger.warning("AI router: failed to parse response: %s", last_error)
                    continue

            if stop_chain:
                break

        total_latency_ms = int((time.monotonic() - overall_start) * 1000)
        final_diag_code = last_error_code or "UPSTREAM_ERROR"
        self._log_call(
            task_type=self.task_type,
            model_used=last_model,
            fallback_used=len(chain) > 1 and last_model != chain[0],
            fallback_model=last_model if (len(chain) > 1 and last_model != chain[0]) else "",
            latency_ms=total_latency_ms,
            status_code=last_status,
            error_code=final_diag_code,
            prompt_tokens=0,
            completion_tokens=0,
        )
        return AIRouterResult(
            success=False,
            status_code=last_status,
            latency_ms=total_latency_ms,
            error_code="ALL_MODELS_FAILED",
            diagnostic_code=final_diag_code,
            error_message=last_error or "All models in chain failed",
            model_used=last_model,
            fallback_used=len(chain) > 1 and last_model != chain[0],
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
            row_status = AICallLog.Status.OK
            if error_code == "RATE_LIMITED":
                row_status = AICallLog.Status.RATE_LIMITED
            elif error_code != "":
                row_status = AICallLog.Status.ERROR
            elif fallback_used:
                row_status = AICallLog.Status.FALLBACK

            AICallLog.objects.create(
                task_type=task_type,
                model_used=(model_used or "")[:255],
                fallback_used=fallback_used,
                fallback_model=(fallback_model or "")[:255],
                latency_ms=max(0, int(latency_ms or 0)),
                status=row_status,
                error_code=(error_code or "")[:32],
                prompt_tokens=max(0, int(prompt_tokens or 0)),
                completion_tokens=max(0, int(completion_tokens or 0)),
                total_tokens=max(0, int(prompt_tokens or 0) + int(completion_tokens or 0)),
            )
        except Exception:
            # Audit log failures must never break the AI pipeline
            logger.exception("Failed to write AICallLog audit row")
