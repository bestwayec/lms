"""Localized persistent bot menus.

Reply-keyboard taps arrive as plain text, so every translated label maps back to
the canonical Uzbek label the dispatcher already understands. The language is
resolved once per update (linked account preference first, then Telegram's
language) and kept in a context variable for the rest of that update.
"""

from __future__ import annotations

from contextvars import ContextVar

_LANG: ContextVar[str] = ContextVar("bot_menu_lang", default="uz")
SUPPORTED = ("uz", "ru", "en")

# canonical (uz) label -> (ru, en)
LABELS: dict[str, tuple[str, str]] = {
    # student
    "📚 Mening vazifalarim": ("📚 Мои задания", "📚 My homework"),
    "📚 Test ishlash": ("📚 Пройти тест", "📚 Take a test"),
    "📝 Mock Test (#kod)": ("📝 Mock-тест (#код)", "📝 Mock test (#code)"),
    "✍️ Esse yozish": ("✍️ Написать эссе", "✍️ Write an essay"),
    "👤 Natijalar / Profil": ("👤 Результаты / Профиль", "👤 Results / Profile"),
    "💳 Obunani yangilash / To'lov qilish": ("💳 Подписка / Оплата", "💳 Subscription / Payment"),
    "👥 Guruhlarim": ("👥 Мои группы", "👥 My classrooms"),
    "🏆 Reyting": ("🏆 Рейтинг", "🏆 Rankings"),
    # teacher
    "📝 Yangi test yaratish (Smart Paste)": ("📝 Создать тест (Smart Paste)", "📝 Create a test (Smart Paste)"),
    "📷 Titul varaqni tekshirish (OMR)": ("📷 Проверить бланк (OMR)", "📷 Scan answer sheet (OMR)"),
    "👥 Mening guruhlarim va davomat": ("👥 Мои группы и посещаемость", "👥 My classrooms and attendance"),
    "📊 O'quvchilar natijalari (Excel)": ("📊 Результаты учеников (Excel)", "📊 Student results (Excel)"),
    "📌 Vazifa berish": ("📌 Дать задание", "📌 Assign homework"),
    "🌐 Web kabinetga kirish": ("🌐 Веб-кабинет", "🌐 Open web workspace"),
    "👑 Admin paneli": ("👑 Панель администратора", "👑 Admin panel"),
    # admin
    "📥 Yangi to'lov cheklari (Tasdiqlash)": ("📥 Новые чеки (проверка)", "📥 New receipts (review)"),
    "📈 Umumiy statistika": ("📈 Общая статистика", "📈 Platform statistics"),
    "👨‍🏫 O'qituvchilarni tasdiqlash": ("👨‍🏫 Подтвердить преподавателей", "👨‍🏫 Approve teachers"),
    "⚙️ Tizim sozlamalari": ("⚙️ Настройки системы", "⚙️ System settings"),
    "👨‍🎓 O'quvchi rejimi": ("👨‍🎓 Режим ученика", "👨‍🎓 Student mode"),
    "👨‍🏫 O'qituvchi rejimi": ("👨‍🏫 Режим преподавателя", "👨‍🏫 Teacher mode"),
}
_REVERSE = {label: canonical for canonical, pair in LABELS.items() for label in pair}


def normalize_lang(code: str | None) -> str:
    code = (code or "").lower()[:2]
    return code if code in SUPPORTED else "uz"


def set_menu_lang(code: str | None) -> str:
    lang = normalize_lang(code)
    _LANG.set(lang)
    return lang


def menu_lang() -> str:
    return _LANG.get()


def menu_label(canonical: str, lang: str | None = None) -> str:
    lang = normalize_lang(lang or _LANG.get())
    pair = LABELS.get(canonical)
    if pair is None or lang == "uz":
        return canonical
    return pair[0] if lang == "ru" else pair[1]


def canonical_menu_text(text: str) -> str:
    """Map a tapped RU/EN label back to the canonical label the dispatcher routes."""
    return _REVERSE.get(text, text)


def account_language(telegram_id: int) -> str | None:
    from apps.accounts.models import User

    return User.objects.filter(telegram_chat_id=telegram_id, is_active=True).values_list("language", flat=True).first()


async def remember_update_language(update, context) -> None:
    """Group -1 handler: resolve the menu language before any other handler runs."""
    from asgiref.sync import sync_to_async

    tg_user = getattr(update, "effective_user", None)
    if tg_user is None:
        set_menu_lang("uz")
        return
    try:
        preferred = await sync_to_async(account_language)(tg_user.id)
    except Exception:  # noqa: BLE001 - menus fall back to Telegram's language
        preferred = None
    set_menu_lang(preferred or getattr(tg_user, "language_code", None))
