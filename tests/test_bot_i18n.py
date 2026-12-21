"""Interactive bot replies: translation parity and representative flows in uz / ru / en."""

import asyncio
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.notifications.bot.bot_i18n import T, bt
from apps.notifications.bot.menu_i18n import set_menu_lang
from apps.notifications.card_i18n import TEXT as CARDS

PLACEHOLDER = re.compile(r"{(\w+)}")
TAG = re.compile(r"</?(\w+)")


@pytest.mark.parametrize("catalog", [T, CARDS], ids=["bot_replies", "notification_cards"])
def test_every_key_has_three_languages_with_matching_placeholders_and_tags(catalog):
    for key, entry in catalog.items():
        assert set(entry) == {"uz", "ru", "en"}, key
        assert all(entry[lang].strip() for lang in entry), key
        assert len({frozenset(PLACEHOLDER.findall(v)) for v in entry.values()}) == 1, key
        assert len({tuple(sorted(TAG.findall(v))) for v in entry.values()}) == 1, key
        assert entry["ru"] != entry["uz"] and entry["en"] != entry["uz"], key  # actually translated


def test_current_update_language_is_used_and_falls_back_to_uzbek():
    set_menu_lang("ru")
    assert bt("help_title") == "📋 <b>Команды бота:</b>"
    assert bt("help_title", lang="en") == "📋 <b>Bot commands:</b>"
    set_menu_lang("de")
    assert bt("help_title") == T["help_title"]["uz"]


def _update(chat_type="private", text="/ulash"):
    chat = SimpleNamespace(id=-1001, type=chat_type, title="9-A")
    message = SimpleNamespace(text=text, reply_text=AsyncMock())
    return SimpleNamespace(effective_chat=chat, effective_user=SimpleNamespace(id=77, is_bot=False),
                           message=message, effective_message=message)


@pytest.mark.parametrize("lang,needle", [("uz", "Telegram guruhida"), ("ru", "Telegram-группе"), ("en", "Telegram group")])
def test_group_link_command_replies_in_the_users_language(lang, needle, monkeypatch):
    from apps.notifications.bot import group_assistant

    sent = []

    async def capture(update, context, text, **kwargs):
        sent.append(text)

    monkeypatch.setattr(group_assistant, "_send_group_reply", capture)
    set_menu_lang(lang)
    asyncio.run(group_assistant.cmd_link_group(_update("private"), SimpleNamespace(args=[])))
    assert sent and needle in sent[0]
    sent.clear()
    asyncio.run(group_assistant.cmd_link_group(_update("supergroup", "/ulash"), SimpleNamespace(args=[])))
    assert sent and "GR-8492" in sent[0]
    assert {"uz": "Iltimos", "ru": "Укажите", "en": "Please"}[lang] in sent[0]


@pytest.mark.django_db
@pytest.mark.parametrize("lang,needle", [("uz", "Bot buyruqlari"), ("ru", "Команды бота"), ("en", "Bot commands")])
def test_help_command_in_three_languages(lang, needle, monkeypatch):
    from apps.notifications.bot import handlers

    sent = []

    async def capture(update, text, **kwargs):
        sent.append(text)

    monkeypatch.setattr(handlers, "send_reply", capture)
    monkeypatch.setattr(handlers, "_get_or_create_user_async", AsyncMock(return_value=None))
    set_menu_lang(lang)
    asyncio.run(handlers.help_handler(_update(), SimpleNamespace(args=[])))
    assert needle in sent[0] and "/results" in sent[0]
    assert ("O'qituvchi buyruqlari" in sent[0]) is False  # student role only


def _uzbek_only_reply_sites() -> int:
    import ast
    import pathlib

    marker = re.compile(r"(o'|g'|o‘|g‘|ʻ|Iltimos|Xatolik|topilmadi|guruh|ustoz|natija|kerak|mavjud|qiling|yuborildi|tanlang)", re.I)
    names = {"reply_text", "send_message", "edit_message_text", "answer", "_send_group_reply", "send_reply", "reply"}
    count = 0
    for path in pathlib.Path(__file__).resolve().parents[1].joinpath("apps/notifications/bot").glob("*.py"):
        if path.name in ("bot_i18n.py", "menu_i18n.py"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in names:
                if any(isinstance(s, ast.Constant) and isinstance(s.value, str) and marker.search(s.value)
                       for s in ast.walk(node)):
                    count += 1
    return count


def test_uzbek_only_reply_sites_only_decrease():
    """Ratchet: new bot replies must use bot_i18n. Lower the bound as more replies are converted."""
    assert _uzbek_only_reply_sites() <= 248
