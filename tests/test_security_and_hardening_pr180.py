"""Security & container hardening tests for PR #180."""

from __future__ import annotations

import logging
import pathlib

import yaml

from apps.core.logging_filters import (
    TelegramBotTokenRedactionFilter,
    configure_telegram_http_logging,
    redact_telegram_bot_token,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_telegram_bot_token_redaction_helper_and_filter():
    raw_url = "HTTP Request: POST https://api.telegram.org/bot8457786074:AAHUOYxABsM3DJzzRYurvIP2EOCflU_gcV0/getUpdates \"HTTP/1.1 200 OK\""
    redacted = redact_telegram_bot_token(raw_url)
    assert "AAHUOYxABsM3DJzzRYurvIP2EOCflU_gcV0" not in redacted
    assert "/bot[REDACTED]/getUpdates" in redacted

    filt = TelegramBotTokenRedactionFilter()
    rec = logging.LogRecord(
        name="httpx",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg="POST %s failed",
        args=("https://api.telegram.org/bot123456:SECRET_TOKEN_XYZ/sendMessage",),
        exc_info=None,
    )
    assert filt.filter(rec) is True
    formatted = rec.getMessage()
    assert "SECRET_TOKEN_XYZ" not in formatted
    assert "/bot[REDACTED]/sendMessage" in formatted


def test_configure_telegram_http_logging_sets_warning_and_filter():
    configure_telegram_http_logging()
    for name in ("httpx", "httpcore"):
        lg = logging.getLogger(name)
        assert lg.level >= logging.WARNING
        assert any(isinstance(f, TelegramBotTokenRedactionFilter) for f in lg.filters)


def test_production_settings_suppress_httpx_info_and_redact_tokens():
    prod_text = (REPO_ROOT / "config/settings/production.py").read_text(encoding="utf-8")
    assert "TelegramBotTokenRedactionFilter" in prod_text
    assert '"httpx"' in prod_text
    assert '"httpcore"' in prod_text
    assert '"filters": ["redact_tg_token"]' in prod_text


def test_docker_compose_prod_sets_high_nofile_ulimit():
    compose_path = REPO_ROOT / "docker-compose.prod.yml"
    data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    for svc in ("web", "nginx", "bot"):
        nofile = data["services"][svc]["ulimits"]["nofile"]
        assert nofile["soft"] >= 65536
        assert nofile["hard"] >= 65536
