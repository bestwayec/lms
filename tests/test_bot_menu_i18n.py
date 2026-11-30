"""Localized persistent bot menus route every language to the same actions."""

import asyncio

import pytest

from apps.accounts.models import User
from apps.notifications.bot.handlers import _persistent_menu_keyboard
from apps.notifications.bot.menu_i18n import (
    LABELS, canonical_menu_text, menu_label, remember_update_language, set_menu_lang,
)


@pytest.fixture(autouse=True)
def _reset_lang():
    set_menu_lang("uz")
    yield
    set_menu_lang("uz")


def _labels(markup):
    return [button.text for row in markup.keyboard for button in row]


def test_menus_are_localized_per_role():
    set_menu_lang("en")
    assert "📌 Assign homework" in _labels(_persistent_menu_keyboard("teacher"))
    assert {"👥 My classrooms", "🏆 Rankings", "📚 My homework"} <= set(_labels(_persistent_menu_keyboard("student")))
    set_menu_lang("ru")
    assert "📥 Новые чеки (проверка)" in _labels(_persistent_menu_keyboard("admin"))
    set_menu_lang("uz")
    assert "📚 Mening vazifalarim" in _labels(_persistent_menu_keyboard("student"))
    assert _labels(_persistent_menu_keyboard("student", is_admin=True))[-1] == "👑 Admin paneli"


def test_every_translation_routes_back_to_the_canonical_button():
    for canonical, (ru, en) in LABELS.items():
        assert canonical_menu_text(ru) == canonical_menu_text(en) == canonical
        assert menu_label(canonical, "uz") == canonical
    assert canonical_menu_text("free text answer") == "free text answer"
    assert len({label for pair in LABELS.values() for label in pair}) == 2 * len(LABELS)


@pytest.mark.django_db
def test_language_prefers_the_linked_account_then_telegram(monkeypatch):
    from apps.notifications.bot import menu_i18n

    user = User.objects.create_user(email="bot-lang@example.test", role="student", language="ru")
    user.telegram_chat_id = 4242
    user.save(update_fields=["telegram_chat_id"])
    assert menu_i18n.account_language(4242) == "ru"
    assert menu_i18n.account_language(999) is None
    stored = {4242: "ru"}
    monkeypatch.setattr(menu_i18n, "account_language", lambda tg_id: stored.get(tg_id))

    class TgUser:
        def __init__(self, uid, code):
            self.id, self.language_code = uid, code

    class Upd:
        def __init__(self, uid, code):
            self.effective_user = TgUser(uid, code)

    async def resolve(uid, code):
        await remember_update_language(Upd(uid, code), None)
        return menu_label("🏆 Reyting")

    assert asyncio.run(resolve(4242, "en")) == "🏆 Рейтинг"
    assert asyncio.run(resolve(999, "en")) == "🏆 Rankings"
    assert asyncio.run(resolve(998, "de")) == "🏆 Reyting"
