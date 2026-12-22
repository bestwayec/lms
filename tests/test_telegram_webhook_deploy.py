"""Automatic Telegram webhook configuration for deployments (mocked Telegram API)."""

import shutil
import subprocess
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.core.management import call_command

from apps.notifications import telegram_webhook as tw

TOKEN = "123456:SECRET-BOT-TOKEN"
SECRET = "webhook-secret-value"
DOMAIN = "grandec.example"
REPO = Path(__file__).resolve().parents[1]


def _bash_bin() -> str:
    """Resolve bash on Linux CI and on Windows dev machines (Git Bash is not always on PATH).

    On Windows ``shutil.which("bash")`` may return the WSL stub in System32, which
    fails when no distro is installed. Prefer Git for Windows before falling back
    to PATH discovery or POSIX paths.
    """
    for candidate in (
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
    ):
        if Path(candidate).exists():
            return candidate
    found = shutil.which("bash")
    if found:
        return found
    for candidate in ("/bin/bash", "/usr/bin/bash"):
        if Path(candidate).exists():
            return candidate
    return "bash"


def cfg(**extra):
    base = {"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_WEBHOOK_SECRET": SECRET, "TELEGRAM_WEBHOOK_MODE": True}
    base.update(extra)
    return SimpleNamespace(**base)


class FakeTelegram:
    def __init__(self, info, *, fail=None, verify=None):
        self.info = dict(info)
        self.fail = list(fail or [])
        self.verify = verify
        self.calls = []

    def __call__(self, method, payload):
        self.calls.append((method, payload))
        if self.fail:
            error = self.fail.pop(0)
            if error:
                raise error
        if method == "setWebhook":
            self.info = {"url": payload["url"], "allowed_updates": payload["allowed_updates"], "pending_update_count": 4}
            return True
        if method == "getWebhookInfo":
            if self.verify and any(m == "setWebhook" for m, _ in self.calls):
                return self.verify
            return self.info
        raise AssertionError(method)


def run(fake, **extra):
    return tw.ensure_webhook(domain=DOMAIN, settings_obj=cfg(**extra), call=fake, sleep=lambda s: None)


@pytest.fixture
def expected_url():
    return tw.webhook_url(DOMAIN)


def test_configures_membership_updates_and_keeps_pending_updates(expected_url):
    fake = FakeTelegram({"url": "", "allowed_updates": [], "pending_update_count": 4})
    outcome = run(fake)
    assert outcome.status == "configured"
    method, payload = fake.calls[1]
    assert method == "setWebhook" and payload["drop_pending_updates"] is False
    assert payload["url"] == expected_url and payload["secret_token"] == SECRET
    assert {"chat_member", "my_chat_member", "message", "callback_query"} <= set(payload["allowed_updates"])
    assert outcome.pending_update_count == 4


def test_already_correct_webhook_is_not_touched(expected_url):
    fake = FakeTelegram({"url": expected_url, "allowed_updates": list(tw.REQUIRED_UPDATES) + ["poll_answer"]})
    outcome = run(fake)
    assert outcome.status == "already_correct"
    assert [m for m, _ in fake.calls] == ["getWebhookInfo"]


def test_missing_membership_types_are_added_and_existing_types_preserved(expected_url):
    fake = FakeTelegram({"url": expected_url, "allowed_updates": ["message", "callback_query", "poll_answer"]})
    outcome = run(fake)
    assert outcome.status == "configured"
    sent = fake.calls[1][1]["allowed_updates"]
    assert sent[:3] == ["message", "callback_query", "poll_answer"]
    assert "chat_member" in sent and "my_chat_member" in sent


def test_timeouts_are_retried_then_succeed():
    fake = FakeTelegram({"url": "", "allowed_updates": []},
                        fail=[tw.TelegramApiError("getWebhookInfo timed out", retryable=True), None])
    assert run(fake).status == "configured"
    assert [m for m, _ in fake.calls][:2] == ["getWebhookInfo", "getWebhookInfo"]


def test_persistent_timeout_fails_after_bounded_retries():
    errors = [tw.TelegramApiError("getWebhookInfo timed out", retryable=True)] * 5
    fake = FakeTelegram({}, fail=errors)
    outcome = run(fake)
    assert outcome.status == "failed" and "timed out" in outcome.detail
    assert len(fake.calls) == tw.ATTEMPTS


def test_api_error_is_not_retried_and_redacts_secrets():
    fake = FakeTelegram({"url": "", "allowed_updates": []},
                        fail=[None, tw.TelegramApiError(f"setWebhook rejected: bad token {TOKEN} {SECRET}", retryable=False)])
    outcome = run(fake)
    assert outcome.status == "failed"
    assert TOKEN not in outcome.line() and SECRET not in outcome.line() and "***" in outcome.line()
    assert [m for m, _ in fake.calls] == ["getWebhookInfo", "setWebhook"]


def test_verification_mismatch_is_reported_as_failure():
    fake = FakeTelegram({"url": "", "allowed_updates": []}, verify={"url": "https://other/", "allowed_updates": ["message"]})
    outcome = run(fake)
    assert outcome.status == "failed" and "verification mismatch" in outcome.detail
    assert "chat_member" in outcome.detail


def test_disabled_and_polling_modes_never_call_telegram():
    fake = FakeTelegram({})
    assert run(fake, TELEGRAM_BOT_TOKEN="").status == "skipped_disabled"
    assert run(fake, TELEGRAM_WEBHOOK_MODE=False).status == "skipped_polling"
    assert fake.calls == []
    assert run(fake, TELEGRAM_WEBHOOK_SECRET="").status == "failed"
    assert fake.calls == []


def test_real_http_errors_never_include_the_token(monkeypatch):
    import httpx

    def boom(url, **kwargs):
        raise httpx.ConnectTimeout(f"connect timeout to {url}")

    monkeypatch.setattr(httpx, "post", boom)
    outcome = tw.ensure_webhook(domain=DOMAIN, settings_obj=cfg(), sleep=lambda s: None)
    assert outcome.status == "failed" and TOKEN not in outcome.line()


def test_management_command_exit_codes(monkeypatch, settings):
    settings.TELEGRAM_BOT_TOKEN = ""
    out = StringIO()
    call_command("ensure_telegram_webhook", "--domain", DOMAIN, stdout=out)
    assert out.getvalue().strip() == "TELEGRAM_WEBHOOK_STATUS=skipped_disabled detail=TELEGRAM_BOT_TOKEN is not set"
    monkeypatch.setattr("apps.notifications.management.commands.ensure_telegram_webhook.ensure_webhook",
                        lambda domain: tw.WebhookOutcome("failed", "setWebhook HTTP 502"))
    with pytest.raises(SystemExit) as exc:
        call_command("ensure_telegram_webhook", "--domain", DOMAIN, stdout=StringIO())
    assert exc.value.code == 3


@pytest.mark.parametrize("status,code", [("configured", 0), ("already_correct", 0), ("skipped_disabled", 0),
                                         ("skipped_polling", 0), ("failed", 1), ("unknown", 1), ("", 1)])
def test_deployment_gate_reports_failure_separately(status, code):
    result = subprocess.run([_bash_bin(), str(REPO / "deploy/scripts/telegram_webhook_gate.sh"), status],
                            capture_output=True, text=True)
    assert result.returncode == code
    if code:
        assert "application release is live" in result.stdout


def test_remote_deploy_runs_webhook_after_health_and_migration_checks_without_failing_the_release():
    script = (REPO / "deploy/remote-deploy.sh").read_text()
    health = script.index("migrate --check")
    webhook = script.index("ensure_telegram_webhook")
    assert health < webhook < script.index("ai_smoke_test")
    line = next(line for line in script.splitlines() if "ensure_telegram_webhook" in line)
    assert line.startswith("if ") and "timeout 120" in line  # bounded, cannot abort the deploy
    assert "drop_pending_updates" not in script
    workflow = (REPO / ".github/workflows/deploy.yml").read_text()
    assert workflow.count("telegram_webhook_gate.sh") >= 2 and "Telegram webhook:" in workflow


def test_bot_application_registers_the_chat_member_handler():
    from telegram.ext import ApplicationBuilder, ChatMemberHandler

    from apps.notifications.bot.group_assistant import on_chat_member
    from apps.notifications.bot.handlers import setup_handlers

    app = ApplicationBuilder().token("123456:TEST").build()
    setup_handlers(app)
    handlers = [h for group in app.handlers.values() for h in group]
    assert any(isinstance(h, ChatMemberHandler) and h.callback is on_chat_member
               and h.chat_member_types == ChatMemberHandler.CHAT_MEMBER for h in handlers)
