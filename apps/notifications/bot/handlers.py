"""
Telegram Bot Handlers — interactive commands for uz_essaygrader bot.

Commands:
    /start    — Welcome + auto-link telegram_chat_id
    /help     — Bot commands help
    /profile  — User stats (tests, essays, XP, certificates)
    /tests    — Available tests list
    /results  — Recent test results
    /essays   — Essay topics
    /essay    — Submit an essay (text or image/OCR)
    /plans    — Commercial plans (START / PRO)
    /buy      — Purchase instructions: manual UZS card transfer + cheque,
                or a GRANDEC voucher code (Telegram Stars removed)
    /myplan   — Current subscription status
    /limits   — Remaining commercial allowances
    /paysupport — Payment support
    /cancel   — Abandon the current interactive flow

Teacher commands (group-scoped; a teacher only ever sees their own groups):
    /groups           — My assigned groups
    /attendance       — Take today's attendance for a group
    /attendance_report— Attendance statistics for a group
    /students         — Assigned students with attendance percentages
    /essay_results    — Group essay results (aggregate header + paged rows)
    /group_report     — Combined attendance + essay report for a group

Inline Keyboards:
    - Main menu actions
    - Test list navigation
    - Essay topic selection
"""

from __future__ import annotations

import hashlib
import html
import logging
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

import telegram
from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.db import transaction

from apps.accounts.access import is_platform_admin
from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
    WebAppInfo,
)
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from apps.accounts.models import User

logger = logging.getLogger(__name__)


async def _require_private_chat(update: Update) -> bool:
    """Prevent personal tuition and student report details entering group chats."""
    chat = getattr(update, "effective_chat", None)
    if chat is None or getattr(chat, "type", None) == "private":
        return True
    await send_reply(
        update,
        "Shaxsiy moliyaviy va o'quvchi hisobotlari faqat bot bilan shaxsiy chatda ochiladi.",
    )
    return False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _get_or_create_user(update: Update) -> "User | None":
    """Get or create a user using only Telegram's immutable numeric ID."""
    from apps.accounts.services.telegram_identity import get_or_create_telegram_user
    from apps.accounts.services.telegram_identity import TelegramIdentityUnverified

    tg_user = update.effective_user
    if not tg_user:
        return None
    try:
        user, created = get_or_create_telegram_user(
            {
                "id": tg_user.id,
                "first_name": getattr(tg_user, "first_name", "") or "",
                "last_name": getattr(tg_user, "last_name", "") or "",
            }
        )
    except TelegramIdentityUnverified:
        logger.warning(
            "Legacy Telegram identity requires verification: tg_id=%d", tg_user.id
        )
        return None
    if created:
        logger.info(
            "Bot: new user registered: tg_id=%d, user_id=%d", tg_user.id, user.id
        )
    return user if user.is_active else None


# Async wrapper — allows sync Django ORM calls inside async handlers
_get_or_create_user_async = sync_to_async(_get_or_create_user)


async def _run_db(func, *args, **kwargs):
    """Run a synchronous Django DB operation from async context.

    Usage:
        results = await _run_db(lambda: list(Result.objects.filter(student=user)))
        count = await _run_db(Result.objects.filter(student=user).count)
    """
    return await sync_to_async(func)(*args, **kwargs)


async def send_reply(update: Update, text: str, **kwargs):
    """Send a reply that works from both message and callback query contexts.

    Note: Does NOT call query.answer() — the caller should handle that.
    Safety: if query.message is None (old/deleted message), falls back to
    sending a new message via bot.send_message.
    """
    if update.message:
        return await update.message.reply_text(text, **kwargs)
    elif update.callback_query:
        query = update.callback_query
        if query.message:
            return await query.message.reply_text(text, **kwargs)
        else:
            # Message too old or deleted — send new message to user
            return await query.bot.send_message(
                chat_id=query.from_user.id,
                text=text,
                **kwargs,
            )


async def edit_or_reply(update: Update, text: str, **kwargs):
    """Edit callback message if available, otherwise reply."""
    if update.callback_query:
        query = update.callback_query
        await query.answer()
        try:
            return await query.edit_message_text(text, **kwargs)
        except Exception:
            return await query.message.reply_text(text, **kwargs)
    elif update.message:
        return await update.message.reply_text(text, **kwargs)


def _error_keyboard(retry_callback: str | None = None) -> InlineKeyboardMarkup:
    """Friendly navigation keyboard for error states."""
    buttons = []
    if retry_callback:
        buttons.append(
            [InlineKeyboardButton("🔄 Qayta urinish", callback_data=retry_callback)]
        )
    buttons.append([InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")])
    return InlineKeyboardMarkup(buttons)


async def send_friendly_error(
    update: Update,
    message: str = "Amalni bajarishda qiyinchilik yuz berdi.",
    retry_callback: str | None = None,
) -> None:
    """Send user-friendly error with immediate navigation buttons so student is never stuck."""
    text = (
        f"✨ *Xabarnoma:*\n"
        f"{message}\n\n"
        f"Quyidagi tugmalar orqali davom etishingiz mumkin 👇"
    )
    await send_reply(
        update,
        text,
        parse_mode="Markdown",
        reply_markup=_error_keyboard(retry_callback),
    )


def _get_user_role(user: "User | None", tg_id: int | None = None) -> str:
    """Map verified, active LMS accounts to bot roles."""
    if not user or not getattr(user, "is_active", False):
        return "student"
    if not getattr(user, "telegram_identity_verified_at", None):
        return "student"
    if tg_id is not None and getattr(user, "telegram_chat_id", None) != tg_id:
        return "student"
    if is_platform_admin(user):
        return "admin"
    if getattr(user, "role", "") == "teacher":
        return "teacher"
    return "student"


def require_role(*roles: str):
    """Decorator to enforce role-based access control (RBAC) on bot handlers and callbacks."""
    from functools import wraps

    normalized_roles = [r.lower() for r in roles]

    def decorator(handler_func):
        @wraps(handler_func)
        async def wrapper(
            update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs
        ):
            try:
                chat = getattr(update, "effective_chat", None)
                if (
                    chat
                    and getattr(chat, "type", None) != "private"
                    and handler_func.__name__
                    in ("weekly_report_handler", "group_payments_handler")
                ):
                    if not await _require_private_chat(update):
                        return

                tg_user = getattr(update, "effective_user", None)
                tg_id = tg_user.id if tg_user else None
                user = await _get_or_create_user_async(update) if tg_user else None
                if user is None or not user.is_active or not user.telegram_identity_verified_at or user.telegram_chat_id != tg_id:
                    await send_reply(update, "Hisobni aniqlab bo'lmadi. /start ni bosing.")
                    return
                user_role = _get_user_role(user, tg_id)
                has_access = (
                    ("admin" in normalized_roles and user_role == "admin")
                    or ("teacher" in normalized_roles and user_role in ("teacher", "admin"))
                    or "student" in normalized_roles
                )

                if not has_access:
                    if "admin" in normalized_roles:
                        denied_msg = "⛔️ Bu bo'lim faqat administratorlar uchun!"
                    elif "teacher" in normalized_roles:
                        denied_msg = "⛔️ Bu buyruq faqat o'qituvchilar uchun!"
                    else:
                        denied_msg = "⛔️ Sizda bu amalni bajarish uchun ruxsat yo'q!"

                    if getattr(update, "callback_query", None):
                        try:
                            await update.callback_query.answer(
                                denied_msg, show_alert=True
                            )
                        except Exception:
                            pass
                        try:
                            if update.callback_query.message:
                                await update.callback_query.message.reply_text(
                                    denied_msg,
                                    reply_markup=_persistent_menu_keyboard(user_role),
                                )
                        except Exception:
                            pass
                    elif getattr(update, "message", None):
                        await update.message.reply_text(
                            denied_msg,
                            reply_markup=_persistent_menu_keyboard(user_role),
                        )
                    return

                return await handler_func(update, context, *args, **kwargs)
            except Exception as exc:
                logger.exception(
                    "Error in handler %s: %s",
                    getattr(handler_func, "__name__", "unknown"),
                    exc,
                )
                try:
                    await send_friendly_error(
                        update,
                        message="Amalni bajarishda qisqa uzilish yuz berdi. Kerakli bo'limni tanlang yoki /start ni bosing.",
                    )
                except Exception:
                    pass

        return wrapper

    return decorator


def _persistent_menu_keyboard(role: str = "student", is_admin: bool = False) -> ReplyKeyboardMarkup:
    """Fixed reply keyboard by role, labelled in the update's language (see menu_i18n)."""
    from .menu_i18n import menu_label as _ml

    def rows_of(*rows):
        return [[KeyboardButton(_ml(label)) for label in row] for row in rows]

    norm_role = (role or "student").lower()
    if norm_role in ("admin", "superadmin"):
        return ReplyKeyboardMarkup(rows_of(
            ("📥 Yangi to'lov cheklari (Tasdiqlash)", "📈 Umumiy statistika"),
            ("👨‍🏫 O'qituvchilarni tasdiqlash", "⚙️ Tizim sozlamalari"),
            ("👨‍🎓 O'quvchi rejimi", "👨‍🏫 O'qituvchi rejimi"),
        ), resize_keyboard=True)
    if norm_role == "teacher":
        rows = rows_of(
            ("📝 Yangi test yaratish (Smart Paste)", "📷 Titul varaqni tekshirish (OMR)"),
            ("👥 Mening guruhlarim va davomat", "📌 Vazifa berish"),
            ("📊 O'quvchilar natijalari (Excel)", "🌐 Web kabinetga kirish"),
        )
    else:
        rows = rows_of(
            ("📚 Mening vazifalarim", "📚 Test ishlash"),
            ("👥 Guruhlarim", "📝 Mock Test (#kod)"),
            ("✍️ Esse yozish", "🏆 Reyting"),
            ("👤 Natijalar / Profil", "💳 Obunani yangilash / To'lov qilish"),
        )
    if is_admin:
        rows.append([KeyboardButton(_ml("👑 Admin paneli"))])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def _student_main_menu_keyboard(is_admin: bool = False) -> InlineKeyboardMarkup:
    """Main menu inline keyboard for students."""
    buttons = [
        [
            InlineKeyboardButton("🏫 Sinfxonalarim", callback_data="menu_classrooms"),
            InlineKeyboardButton("📚 Vazifalarim", callback_data="menu_homework"),
        ],
        [
            InlineKeyboardButton("📝 Testlar", callback_data="menu_tests"),
            InlineKeyboardButton("🧠 Tezkor quiz", callback_data="menu_quiz"),
        ],
        [
            InlineKeyboardButton("📊 Natijalarim", callback_data="menu_results"),
            InlineKeyboardButton("✍️ Esse yozish", callback_data="menu_essays"),
        ],
        [
            InlineKeyboardButton("👤 Profilim", callback_data="menu_profile"),
            InlineKeyboardButton("💳 Obunam", callback_data="cb_myplan"),
        ],
        [
            InlineKeyboardButton("🔑 Guruhga qo'shilish", callback_data="menu_join_group"),
            InlineKeyboardButton("✨ Qo'shimcha", callback_data="menu_student_more"),
        ],
    ]
    if is_admin:
        buttons.append([InlineKeyboardButton("👑 Admin panelga qaytish", callback_data="menu_admin")])
    return InlineKeyboardMarkup(buttons)


def _student_more_keyboard() -> InlineKeyboardMarkup:
    """Less frequent actions remain available without crowding the home menu."""
    from django.conf import settings as _settings

    site_url = getattr(_settings, "SITE_URL", "https://grandec.uz").rstrip("/")
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📜 Sertifikatlarim", callback_data="menu_certs"),
         InlineKeyboardButton("⚔️ Arena", callback_data="menu_arena")],
        [InlineKeyboardButton("🏆 ELO reyting", callback_data="menu_leaderboard"),
         InlineKeyboardButton("🏆 Turnir", callback_data="menu_tournament")],
        [InlineKeyboardButton("👨‍👩‍👧 Ota-onalar nazorati", callback_data="menu_parents")],
        [InlineKeyboardButton("🌐 Web platforma", url=f"{site_url}/dashboard/")],
        [InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")],
    ])


def _teacher_main_menu_keyboard(is_admin: bool = False) -> InlineKeyboardMarkup:
    """Main menu inline keyboard for teachers."""
    from django.conf import settings as _settings
    from telegram import WebAppInfo

    _site_url = getattr(_settings, "SITE_URL", "https://grandec.uz").rstrip("/")
    buttons = [
        [
            InlineKeyboardButton("👥 Guruhlarim va davomat", callback_data="tgrplist"),
            InlineKeyboardButton("📤 Vazifa yuborish", callback_data="tassign_quick"),
        ],
        [
            InlineKeyboardButton("📝 Yangi test (Smart Paste)", callback_data="menu_teacher_newmock"),
            InlineKeyboardButton("📷 Titul varaq (OMR)", callback_data="menu_omr_scan"),
        ],
        [
            InlineKeyboardButton("📊 O'quvchilar natijalari", callback_data="menu_teacher_excel"),
            InlineKeyboardButton("📈 Guruh hisobotlari", callback_data="menu_teacher_reports"),
        ],
        [
            InlineKeyboardButton("👤 Shaxsiy kabinet", callback_data="menu_teacher_profile"),
            InlineKeyboardButton("🛠️ Ustoz markazi", callback_data="tch_main"),
        ],
        [
            InlineKeyboardButton("📱 Teacher Mini App", web_app=WebAppInfo(url=f"{_site_url}/tma/")),
            InlineKeyboardButton("🌐 Web kabinet", url=f"{_site_url}/dashboard"),
        ],
    ]
    if is_admin:
        buttons.append([InlineKeyboardButton("👑 Admin panelga qaytish", callback_data="menu_admin")])
    return InlineKeyboardMarkup(buttons)


def _admin_main_menu_keyboard() -> InlineKeyboardMarkup:
    """Main menu inline keyboard for superadmin."""
    from django.conf import settings as _settings
    from telegram import WebAppInfo

    _site_url = getattr(_settings, "SITE_URL", "https://grandec.uz").rstrip("/")
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "📥 Yangi to'lov cheklari", callback_data="adm_pending_receipts"
                ),
                InlineKeyboardButton("📈 Umumiy statistika", callback_data="adm_stats"),
            ],
            [
                InlineKeyboardButton("🏫 Markazlar", callback_data="adm_centers"),
                InlineKeyboardButton("👥 Guruhlar", callback_data="adm_groups"),
            ],
            [
                InlineKeyboardButton("📝 Barcha testlar", callback_data="adm_tests"),
                InlineKeyboardButton(
                    "👨‍🏫 O'qituvchilarni tasdiqlash",
                    callback_data="adm_pending_teachers",
                ),
            ],
            [
                InlineKeyboardButton(
                    "⚙️ Tizim sozlamalari", callback_data="adm_settings"
                ),
                InlineKeyboardButton("📱 Admin Mini App", web_app=WebAppInfo(url=f"{_site_url}/tma/")),
            ],
            [
                InlineKeyboardButton(
                    "👨‍🎓 O'quvchi rejimi", callback_data="adm_switch_student"
                ),
                InlineKeyboardButton(
                    "👨‍🏫 O'qituvchi rejimi",
                    callback_data="adm_switch_teacher",
                ),
            ],
            [
                InlineKeyboardButton(
                    "🌐 Admin Web Panel", url=f"{_site_url}/panel"
                ),
                InlineKeyboardButton(
                    "🔧 Django Admin", url=f"{_site_url}/admin/"
                ),
            ],
        ]
    )


def _main_menu_keyboard(role: str = "student", is_admin: bool = False) -> InlineKeyboardMarkup:
    """Main menu inline keyboard dispatcher by role."""
    norm_role = (role or "student").lower()
    if norm_role in ("admin", "superadmin"):
        return _admin_main_menu_keyboard()
    elif norm_role == "teacher":
        return _teacher_main_menu_keyboard(is_admin=is_admin)
    return _student_main_menu_keyboard(is_admin=is_admin)


# ---------------------------------------------------------------------------
# /start
# ---------------------------------------------------------------------------


def _start_account_state(telegram_id: int) -> str:
    """Classify the Telegram sender for /start without creating anything.

    ``new`` (no account), ``unverified`` (legacy numeric link that must be
    re-confirmed from the website), ``inactive`` or ``ok``.
    """
    from apps.accounts.models import User as UserModel

    user = UserModel.objects.filter(telegram_chat_id=telegram_id).only(
        "id", "is_active", "telegram_identity_verified_at"
    ).first()
    if user is None:
        return "new"
    if not user.is_active:
        return "inactive"
    if user.telegram_identity_verified_at is None:
        return "unverified"
    return "ok"


def _site_url() -> str:
    return getattr(settings, "SITE_URL", "https://grandec.uz").rstrip("/")


def _resolve_tg_lang(tg_user, user=None) -> str:
    """Resolve user language ('uz' | 'ru' | 'en') from DB profile or Telegram client."""
    saved = getattr(user, "language", "") if user is not None else ""
    if saved in ("uz", "ru", "en"):
        return saved
    raw = (getattr(tg_user, "language_code", "") or "").lower()
    if raw.startswith("ru"):
        return "ru"
    if raw.startswith("en"):
        return "en"
    return "uz"


def _mini_app_launcher_rows(lang: str = "uz", site_url: str | None = None) -> list[list[InlineKeyboardButton]]:
    """Primary Telegram Mini App + PIN Live + Browser inline buttons (uz/ru/en)."""
    base = (site_url or _site_url()).rstrip("/")
    labels = {
        "uz": (
            "📱 Mini App’ni ochish (Test ishlash)",
            "🎯 PIN Live imtihonga kirish",
            "🌐 Brauzerda ochish",
        ),
        "ru": (
            "📱 Открыть Mini App (Решать тесты)",
            "🎯 Войти в PIN Live экзамен",
            "🌐 Открыть в браузере",
        ),
        "en": (
            "📱 Open Mini App (Take Tests)",
            "🎯 Join PIN Live Exam",
            "🌐 Open in Browser",
        ),
    }
    tma_label, live_label, web_label = labels.get(lang, labels["uz"])
    return [
        [InlineKeyboardButton(tma_label, web_app=WebAppInfo(url=f"{base}/tests"))],
        [InlineKeyboardButton(live_label, web_app=WebAppInfo(url=f"{base}/live"))],
        [InlineKeyboardButton(web_label, url=base)],
    ]


def _prepend_launcher_rows(
    markup: InlineKeyboardMarkup, lang: str = "uz", site_url: str | None = None
) -> InlineKeyboardMarkup:
    """Prepend Mini App / PIN Live / Browser launcher rows onto an existing menu keyboard."""
    return InlineKeyboardMarkup(
        [*_mini_app_launcher_rows(lang, site_url), *markup.inline_keyboard]
    )


async def _reply_account_state(update: Update, state: str) -> None:
    """Explain why the bot cannot open the menu instead of a generic error."""
    if state == "unverified":
        await update.message.reply_text(
            "🔐 <b>Telegram hisobingizni qayta tasdiqlash kerak.</b>\n\n"
            "Xavfsizlik uchun eski bog'lanishlar tasdiqlanadi. Saytga kiring, "
            "<b>Profil → Telegram hisobini bog'lash</b> tugmasini bosing va bot "
            "ochgan havolani tasdiqlang. Shundan so'ng /start ni qayta yuboring.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("🔗 Profilda tasdiqlash", url=f"{_site_url()}/profile")]]
            ),
        )
        return
    if state == "inactive":
        await update.message.reply_text(
            "⛔️ Bu Telegram hisobiga bog'langan profil faol emas. "
            "Yordam uchun /paysupport yoki administratorga murojaat qiling."
        )
        return
    await update.message.reply_text(
        "⚠️ Hozir profilingizni ochib bo'lmadi. Bir ozdan so'ng /start ni qayta yuboring."
    )


async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /start command — welcome + auto-link + auth token support + RBAC onboarding."""
    from .bot_i18n import bt

    args = list(context.args) if getattr(context, "args", None) else []
    if (
        not args
        and getattr(update, "message", None)
        and isinstance(getattr(update.message, "text", None), str)
    ):
        parts = update.message.text.strip().split()
        if len(parts) > 1 and parts[0].startswith("/"):
            args = parts[1:]

    chat = getattr(update, "effective_chat", None)
    chat_type = getattr(chat, "type", None) if chat else None
    is_group_chat = chat_type in ("group", "supergroup")

    # 1-Click Group Deep-Link: /start link_GR-8492 or /start GR-8492 inside a group/supergroup
    if is_group_chat or (args and args[0].upper().startswith("LINK_GR-")):
        from apps.notifications.bot.group_assistant import (
            bind_telegram_group_by_code,
            send_group_welcome_message,
        )

        if args:
            raw_arg = args[0].strip()
            if raw_arg.lower().startswith("link_"):
                raw_arg = raw_arg[5:].strip()
            await bind_telegram_group_by_code(update, context, raw_arg)
            return
        elif is_group_chat and chat:
            await send_group_welcome_message(chat.id, context)
            return

    if args and (
        args[0].startswith("grp_")
        or args[0].startswith("invite_")
        or args[0].startswith("join_")
        or args[0].startswith("group_")
        or args[0].upper().startswith("GR-")
    ):
        from apps.courses.invitation_service import join_group_by_token, join_group_by_code

        inv_payload = args[0]
        for prefix in ("grp_", "invite_", "join_", "group_"):
            if inv_payload.startswith(prefix):
                inv_payload = inv_payload[len(prefix):]
                break
        inv_payload = inv_payload.strip()
        tg_user = update.effective_user
        if tg_user:
            user = await _run_db(lambda: _get_or_create_user(update))
            if not user:
                await _reply_account_state(update, await _run_db(_start_account_state, tg_user.id))
                return

            def _handle_bot_join():
                from django.core.exceptions import ValidationError
                from apps.courses.models import GroupInvitation

                def _clean_err(err: Exception) -> str:
                    if isinstance(err, ValidationError) and getattr(err, "messages", None):
                        return err.messages[0]
                    return str(err)

                if GroupInvitation.objects.filter(token=inv_payload).exists():
                    try:
                        return join_group_by_token(user, inv_payload)
                    except Exception as err:
                        return {"status": "error", "message": _clean_err(err)}
                try:
                    return join_group_by_code(user, inv_payload)
                except Exception as err:
                    return {"status": "error", "message": _clean_err(err)}

            res = await _run_db(_handle_bot_join)
            from html import escape as _esc

            from .bot_i18n import bt

            grp = _esc(str(res.get("group_name") or ""))
            msg = {
                "joined": bt("join_joined", group=grp),
                "already_member": bt("join_already", group=grp),
                "pending_approval": bt("join_pending", group=grp),
            }.get(res.get("status"), bt("join_failed", reason=_esc(str(res.get("message") or ""))))
            site_url = getattr(settings, "SITE_URL", "https://grandec.uz").rstrip("/")
            keyboard = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        bt("join_button"),
                        web_app=WebAppInfo(url=f"{site_url}/tma/?tab=tests"),
                    )
                ]
            ])
            await update.message.reply_text(
                f"{bt('join_header')}\n\n{msg}",
                parse_mode="HTML",
                reply_markup=keyboard if res.get("status") in ("joined", "already_member") else None,
            )
            return

    if args and args[0].startswith("parent_"):
        raw_parent_arg = args[0]
        tg_user = update.effective_user
        if tg_user:
            from apps.accounts.services.parent_link import redeem_parent_invitation

            parts = raw_parent_arg.split("_")
            if len(parts) == 3 and parts[1].isdigit():
                student_id = int(parts[1])
                token = parts[2]
                def _do_link():
                    try:
                        student = redeem_parent_invitation(
                            student_id=student_id, token=token, telegram_id=tg_user.id,
                            parent_name=tg_user.full_name or tg_user.first_name,
                        )
                    except ValueError:
                        return None
                    return student.get_full_name() or student.email

                student_name = await _run_db(_do_link)
                if student_name:
                    from .bot_i18n import bt

                    await update.message.reply_text(bt("parent_linked"))
                    return
                from .bot_i18n import bt

                await update.message.reply_text(bt("parent_link_invalid"))
                return
            from .bot_i18n import bt

            await update.message.reply_text(bt("parent_link_needed"))
            return

    if args and args[0].startswith("link_"):
        from apps.accounts.services.telegram_auth import approve_bot_auth_session
        from apps.accounts.services.telegram_link import confirm_link_challenge
        from apps.core.locale import resolve_lang

        tg_user = update.effective_user
        raw_link_token = args[0].removeprefix("link_")
        tg_username = getattr(tg_user, "username", "") or ""
        tg_lang_raw = (getattr(tg_user, "language_code", "") or "").lower()
        fallback_lang = "ru" if tg_lang_raw.startswith("ru") else ("en" if tg_lang_raw.startswith("en") else "uz")

        # First try unified hashed TelegramAuthToken (purpose=LINK)
        if tg_user:
            unified_outcome, _unified_sess, unified_user = await _run_db(
                approve_bot_auth_session,
                raw_link_token,
                {
                    "id": tg_user.id,
                    "first_name": getattr(tg_user, "first_name", "") or "",
                    "last_name": getattr(tg_user, "last_name", "") or "",
                    "username": tg_username,
                    "language_code": tg_lang_raw,
                },
                expected_purpose="LINK",
            )
            if unified_outcome != "not_found":
                active_lang = resolve_lang(unified_user, explicit=fallback_lang) if unified_user else fallback_lang
                if unified_outcome == "linked" and unified_user:
                    link_ok = {
                        "uz": f"✅ Telegram hisobingiz <b>{html.escape(unified_user.email)}</b> profiliga muvaffaqiyatli bog'landi! Endi saytga (grandec.uz) qaytishingiz mumkin.",
                        "ru": f"✅ Ваш Telegram успешно привязан к профилю <b>{html.escape(unified_user.email)}</b>! Можете вернуться на grandec.uz.",
                        "en": f"✅ Your Telegram account is now linked to <b>{html.escape(unified_user.email)}</b>! You can return to grandec.uz.",
                    }
                    link_btn = {
                        "uz": "🌐 grandec.uz ga qaytish",
                        "ru": "🌐 Вернуться на grandec.uz",
                        "en": "🌐 Return to grandec.uz",
                    }
                    profile_url = f"{_site_url()}/profile"
                    await update.message.reply_text(
                        link_ok[active_lang],
                        parse_mode="HTML",
                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(link_btn[active_lang], url=profile_url)]]),
                    )
                    return
                err_map = {
                    "already_linked": {
                        "uz": "❌ Bu Telegram hisobi boshqa foydalanuvchiga bog'langan.",
                        "ru": "❌ Этот аккаунт Telegram уже привязан к другому пользователю.",
                        "en": "❌ This Telegram account is already linked to another user.",
                    },
                    "expired": {
                        "uz": "⏰ Bog'lash havolasining muddati tugagan. Veb-saytda yangisini oling.",
                        "ru": "⏰ Срок действия ссылки истёк. Создайте новую на сайте.",
                        "en": "⏰ This link has expired. Please generate a new one on the website.",
                    },
                    "used": {
                        "uz": "❌ Bu bog'lash havolasi allaqachon ishlatilgan.",
                        "ru": "❌ Эта ссылка уже использована.",
                        "en": "❌ This link has already been used.",
                    },
                    "invalid": {
                        "uz": "❌ Bog'lash havolasi noto'g'ri.",
                        "ru": "❌ Недействительная ссылка привязки.",
                        "en": "❌ Invalid link token.",
                    },
                }
                await update.message.reply_text(err_map.get(unified_outcome, err_map["invalid"])[active_lang])
                return

        state = (
            await _run_db(
                confirm_link_challenge,
                raw_link_token,
                tg_user.id,
                telegram_username=tg_username,
            )
            if tg_user
            else "invalid"
        )
        if state == "confirmed" and tg_user:
            from apps.accounts.models import User

            user = await _run_db(
                lambda: User.objects.filter(telegram_chat_id=tg_user.id, is_active=True).first()
            )
            if user:
                role_label = (
                    "O'qituvchi / Ustoz"
                    if user.is_teacher
                    else ("Admin" if user.is_superuser else "O'quvchi")
                )
                plan_label = (
                    "PRO"
                    if user.has_pro_access
                    else (
                        "Starter"
                        if getattr(getattr(user, "profile", None), "plan", "")
                        == "starter"
                        else "Free (Bepul)"
                    )
                )
                conf_msg = (
                    f"🎉 <b>Muvaffaqiyatli bog'landi!</b>\n\n"
                    f"👤 Profil: <b>{user.get_full_name() or user.email}</b>\n"
                    f"📧 Email: <code>{user.email}</code>\n"
                    f"🎭 Rol: <b>{role_label}</b>\n"
                    f"💎 Tarif: <b>{plan_label}</b>\n\n"
                    f"Endi saytdagi barcha natijalaringiz, hisob balansingiz va kvotalaringiz ushbu bot bilan 100% sinxronlashdi!"
                )
                keyboard = (
                    _persistent_menu_keyboard(user.role.lower())
                    if hasattr(user, "role")
                    else None
                )
                await update.message.reply_text(
                    conf_msg, parse_mode="HTML", reply_markup=keyboard
                )
                return

        messages = {
            "confirmed": "✅ Telegram hisobingiz veb profilingizga bog'landi.",
            "conflict": "❌ Bu Telegram ID boshqa hisobga bog'langan. Administratorga murojaat qiling.",
            "expired": "⏰ Bog'lash havolasining muddati tugagan. Vebda yangisini oling.",
            "invalid": "❌ Bog'lash havolasi noto'g'ri yoki ishlatilgan.",
        }
        await update.message.reply_text(messages[state])
        return

    # --- Auth token flow: /start auth_<token> ---
    if args and args[0].startswith("auth_"):
        await _handle_auth_token(update, context, args[0])
        return

    # --- Parent linking flow: /start parent or /start parent_<code> ---
    if args and (args[0] == "parent" or args[0].startswith("parent_")):
        if args[0].startswith("parent_"):
            context.args = [args[0].removeprefix("parent_")]
        await parent_start_handler(update, context)
        return

    # --- Tournament flow: /start tournament ---
    if args and (args[0] == "tournament" or args[0].startswith("tournament_")):
        await tournament_handler(update, context)
        return

    # --- Group join link flow: /start group_<token>, /start join_<invite_code>, or /start GR-XXX ---
    if args and (
        args[0].startswith("group_")
        or args[0].startswith("join_")
        or args[0].upper().startswith("GR-")
    ):
        raw_arg = args[0]
        if raw_arg.startswith("group_"):
            token = raw_arg.removeprefix("group_")
        elif raw_arg.startswith("join_"):
            token = raw_arg.removeprefix("join_")
        else:
            token = raw_arg

        from apps.courses.group_service import join_group_by_token

        user = await _get_or_create_user_async(update)
        if user:
            try:
                status_code, joined_grp = await _run_db(join_group_by_token, user, token)
                keyboard = InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton(
                            "📱 Guruh testlarini topshirish",
                            web_app=WebAppInfo(url=f"{_site_url()}/tma/?tab=tests"),
                        )
                    ]
                ])
                if status_code == "ALREADY_MEMBER":
                    await update.message.reply_text(
                        f"ℹ️ <b>Siz allaqachon ushbu guruh a'zosisiz!</b>\n\n"
                        f"🏫 Guruh: <b>{joined_grp.name}</b>\n"
                        f"👨‍🏫 Ustoz: <b>{joined_grp.teacher.get_full_name() or joined_grp.teacher.email}</b>\n\n"
                        f"Guruh testlarini topshirish uchun quyidagi tugmani bosing:",
                        parse_mode="HTML",
                        reply_markup=keyboard,
                    )
                else:
                    await update.message.reply_text(
                        f"✅ <b>Guruhga muvaffaqiyatli qo'shildingiz!</b>\n\n"
                        f"🏫 Guruh: <b>{joined_grp.name}</b>\n"
                        f"👨‍🏫 O'qituvchi: <b>{joined_grp.teacher.get_full_name() or joined_grp.teacher.email}</b>\n\n"
                        f"⭐ <b>Sizga ustozingiz guruhi orqali avtomatik ravishda PRO tarifi ulandi!</b>\n"
                        f"(Cheksiz BMB testlari va kunlik 50 ta AI repetitor kvotasi)",
                        parse_mode="HTML",
                        reply_markup=keyboard,
                    )
                return
            except Exception as exc:
                logger.warning("Bot group join failed: %s", exc)

    # --- Exam / Test deep-link flow: /start test_<id> or /start exam_<id> ---
    if args and (args[0].startswith("test_") or args[0].startswith("exam_")):
        test_id_str = args[0].split("_", 1)[1]
        test_obj = None
        if test_id_str.isdigit():
            from apps.tests.models import Test
            from apps.tests.visibility import visible_tests

            tg_sender = update.effective_user
            viewer = None
            if tg_sender and await _run_db(_start_account_state, tg_sender.id) == "ok":
                viewer = await _get_or_create_user_async(update)

            def _load_test():
                # The deep link reveals a title only when the sender may open it.
                qs = visible_tests(Test.objects.all(), viewer)
                return qs.filter(id=int(test_id_str)).first()

            test_obj = await _run_db(_load_test)
        if test_obj:
            q_count = await _run_db(lambda: test_obj.questions.count())
            subject_label = await _run_db(lambda: test_obj.get_subject_display())
            duration = (
                bt("deep_link_minutes", minutes=test_obj.time_limit_minutes)
                if test_obj.has_time_limit
                else bt("deep_link_unlimited")
            )
            await update.message.reply_text(
                bt(
                    "deep_link_test_prompt",
                    title=html.escape(test_obj.title),
                    subject=html.escape(str(subject_label)),
                    count=q_count,
                    duration=html.escape(duration),
                ),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton(
                            bt("deep_link_test_open"),
                            web_app=WebAppInfo(url=f"{_site_url()}/tma/?test={test_obj.id}"),
                        )
                    ]
                ]),
            )
            return
        await update.message.reply_text(bt("deep_link_test_not_found"))

    # --- Homework deep-link flow: /start hw_<id> or /start homework_<id> ---
    if args and (args[0].startswith("hw_") or args[0].startswith("homework_")):
        hw_id_str = args[0].split("_", 1)[1]
        hw_obj = None
        if hw_id_str.isdigit():
            from apps.courses.homework_service import _is_current_recipient
            from apps.courses.models import Homework

            tg_sender = update.effective_user
            viewer = None
            if tg_sender and await _run_db(_start_account_state, tg_sender.id) == "ok":
                viewer = await _get_or_create_user_async(update)

            def _load_hw():
                if viewer is None:
                    return None
                hw = Homework.objects.select_related("test", "group").filter(
                    id=int(hw_id_str), status=Homework.Status.ACTIVE,
                ).first()
                if hw is None:
                    return None
                if _is_current_recipient(hw, viewer) or (hw.group_id and hw.group.teacher_id == viewer.pk):
                    return hw
                return None

            hw_obj = await _run_db(_load_hw)
        if hw_obj:
            due_str = hw_obj.due_date.strftime("%d.%m.%Y %H:%M") if hw_obj.due_date else "—"
            target_url = f"{_site_url()}/tma/?test={hw_obj.test_id}" if hw_obj.test_id else f"{_site_url()}/tma/"
            await update.message.reply_text(
                bt("deep_link_hw_prompt", title=html.escape(hw_obj.title), due=html.escape(due_str)),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton(bt("deep_link_hw_open"), web_app=WebAppInfo(url=target_url))
                ]]),
            )
            return
        await update.message.reply_text(bt("deep_link_hw_not_found"))
        return

    # --- Essay assignment / topic deep-link flow: /start essay_<id> ---
    if args and args[0].startswith("essay_"):
        essay_id_str = args[0].removeprefix("essay_")
        essay_info = None
        if essay_id_str.isdigit():
            from apps.essays.models import EssayAssignment, EssayTopic

            tg_sender = update.effective_user
            viewer = None
            if tg_sender and await _run_db(_start_account_state, tg_sender.id) == "ok":
                viewer = await _get_or_create_user_async(update)

            def _load_essay():
                eid = int(essay_id_str)
                if viewer is not None:
                    assign = EssayAssignment.objects.select_related("topic", "group").filter(pk=eid).first()
                    if assign and assign.group_id and (
                        assign.group.teacher_id == viewer.pk
                        or assign.group.students.filter(pk=viewer.pk).exists()
                    ):
                        return (assign.topic.title if assign.topic_id else f"#{assign.pk}", assign.topic_id or eid)
                topic = EssayTopic.objects.filter(pk=eid, is_active=True).first()
                if topic:
                    return (topic.title, topic.pk)
                return None

            essay_info = await _run_db(_load_essay)
        if essay_info:
            e_title, e_topic_id = essay_info
            await update.message.reply_text(
                bt("deep_link_essay_prompt", title=html.escape(e_title)),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        bt("deep_link_essay_open"),
                        web_app=WebAppInfo(url=f"{_site_url()}/tma/?essay={e_topic_id}"),
                    )
                ]]),
            )
            return
        await update.message.reply_text(bt("deep_link_essay_not_found"))
        return

    # --- Referral deep-link flow: /start ref_<code> ---
    if args and args[0].startswith("ref_"):
        ref_code = args[0]
        user = await _get_or_create_user_async(update)
        if user:
            from apps.accounts.services.referral import apply_referral_reward

            ok, msg = await _run_db(apply_referral_reward, user, ref_code)
            keyboard = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "🚀 Platformaga kirish",
                        web_app=WebAppInfo(url=f"{_site_url()}/tma/"),
                    )
                ]
            ])
            if ok:
                await update.message.reply_text(
                    f"🎉 <b>Xush kelibsiz! Taklif bonusi faollashtirildi!</b>\n\n"
                    f"Sizga do'stingiz tavsiyasi bilan:\n"
                    f"⭐️ <b>+1 ta bepul rasmiy Mock Test</b>\n"
                    f"⭐️ <b>+1 ta AI Esse tekshiruvi</b>\n"
                    f"sovg'a qilindi!\n\n"
                    f"O'z bilimingizni hoziroq sinab ko'ring:",
                    parse_mode="HTML",
                    reply_markup=keyboard,
                )
            else:
                await update.message.reply_text(
                    f"👋 <b>Xush kelibsiz!</b>\n\n"
                    f"{msg}\n\n"
                    f"GRAND EDUCATION platformasiga kirish:",
                    parse_mode="HTML",
                    reply_markup=keyboard,
                )
            return

    tg_user = update.effective_user
    if not tg_user or not getattr(update, "message", None):
        return

    state = await _run_db(_start_account_state, tg_user.id)

    # First-time user onboarding: choose a role before an account exists.
    if state == "new":
        active_lang = _resolve_tg_lang(tg_user)
        first_name_esc = html.escape(tg_user.first_name or "")
        new_welcome = {
            "uz": (
                f"Assalomu alaykum, <b>{first_name_esc}</b>! 👋\n\n"
                f"🎓 <b>GRANDEC</b> — Milliy sertifikat, Attestatsiya va IELTS/Multilevel "
                f"tayyorgarlik platformasiga xush kelibsiz!\n\n"
                f"Platformadagi rolingizni tanlang yoki Mini App’ni darhol oching:"
            ),
            "ru": (
                f"Здравствуйте, <b>{first_name_esc}</b>! 👋\n\n"
                f"🎓 <b>GRANDEC</b> — платформа подготовки к Миллий сертификат, Аттестации и IELTS/Multilevel!\n\n"
                f"Выберите вашу роль или сразу откройте Mini App:"
            ),
            "en": (
                f"Hello, <b>{first_name_esc}</b>! 👋\n\n"
                f"🎓 Welcome to <b>GRANDEC</b> — National Certificate, Attestation, and IELTS/Multilevel platform!\n\n"
                f"Choose your role or open the Mini App right away:"
            ),
        }
        role_labels = {
            "uz": ("🎓 Men o'quvchiman", "👨‍🏫 Men o'qituvchiman"),
            "ru": ("🎓 Я ученик", "👨‍🏫 Я преподаватель"),
            "en": ("🎓 I am a student", "👨‍🏫 I am a teacher"),
        }
        student_btn, teacher_btn = role_labels[active_lang]
        await update.message.reply_text(
            new_welcome[active_lang],
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                [
                    *_mini_app_launcher_rows(active_lang),
                    [
                        InlineKeyboardButton(student_btn, callback_data="role_select_student"),
                        InlineKeyboardButton(teacher_btn, callback_data="role_select_teacher"),
                    ],
                ]
            ),
        )
        return
    if state != "ok":
        await _reply_account_state(update, state)
        return

    user = await _get_or_create_user_async(update)
    if not user:
        await _reply_account_state(update, "error")
        return

    role = _get_user_role(user, tg_user.id)
    active_lang = _resolve_tg_lang(tg_user, user)
    name = html.escape(user.first_name or tg_user.first_name or "")

    if role == "admin":
        admin_greetings = {
            "uz": (
                f"👑 <b>Assalomu alaykum, Administrator ({name})!</b>\n\n"
                f"🏢 <b>GRANDEC</b> — Boshqaruv tizimi:\n\n"
                f"• 📥 <b>To'lov cheklari</b> — Foydalanuvchilar to'lovlarini tasdiqlash\n"
                f"• 📈 <b>Umumiy statistika</b> — O'quvchilar, esselar va testlar monitoringi\n"
                f"• 👨‍🏫 <b>O'qituvchilarni tasdiqlash</b> — Yangi ustozlarni faollashtirish\n"
                f"• 🌐 <b>Web panel</b> — {html.escape(_site_url())}/panel\n\n"
                f"Boshqaruv uchun quyidagi menyudan foydalaning 👇"
            ),
            "ru": (
                f"👑 <b>Здравствуйте, Администратор ({name})!</b>\n\n"
                f"🏢 <b>GRANDEC</b> — Система управления:\n\n"
                f"• 📥 <b>Чеки оплат</b> — Подтверждение платежей\n"
                f"• 📈 <b>Общая статистика</b> — Мониторинг учеников, эссе и тестов\n"
                f"• 👨‍🏫 <b>Подтверждение учителей</b> — Активация новых преподавателей\n"
                f"• 🌐 <b>Web-панель</b> — {html.escape(_site_url())}/panel\n\n"
                f"Используйте меню ниже 👇"
            ),
            "en": (
                f"👑 <b>Welcome, Administrator ({name})!</b>\n\n"
                f"🏢 <b>GRANDEC</b> — Management console:\n\n"
                f"• 📥 <b>Payment receipts</b> — Approve user payments\n"
                f"• 📈 <b>Analytics</b> — Students, essays, and tests monitoring\n"
                f"• 👨‍🏫 <b>Teacher approvals</b> — Activate new instructors\n"
                f"• 🌐 <b>Web panel</b> — {html.escape(_site_url())}/panel\n\n"
                f"Use the menu below 👇"
            ),
        }
        await update.message.reply_text(
            admin_greetings[active_lang],
            parse_mode="HTML",
            reply_markup=_persistent_menu_keyboard("admin"),
        )
        await update.message.reply_text(
            "👑 <b>Administrator boshqaruv paneli:</b>",
            parse_mode="HTML",
            reply_markup=_prepend_launcher_rows(_admin_main_menu_keyboard(), active_lang),
        )
    elif role == "teacher":
        teacher_greetings = {
            "uz": (
                f"👨‍🏫 <b>Assalomu alaykum, Ustoz {name}!</b> 👋\n\n"
                f"🎓 <b>GRANDEC</b> — O'qituvchilar kabinetiga xush kelibsiz.\n\n"
                f"Bu yerda siz:\n"
                f"• 👥 <b>Guruhlar</b> — a'zolar, takliflar va davomat\n"
                f"• 📝 <b>Biriktirilgan testlar</b> — Smart Paste yoki /newmock\n"
                f"• 📊 <b>Natijalar</b> — monitoring hisoboti (.xlsx)\n"
                f"• 📷 <b>Titul varaq (OMR)</b> — rasm yuborib tekshirish\n\n"
                f"Kerakli bo'limni tanlang 👇"
            ),
            "ru": (
                f"👨‍🏫 <b>Здравствуйте, Преподаватель {name}!</b> 👋\n\n"
                f"🎓 <b>GRANDEC</b> — Кабинет преподавателя.\n\n"
                f"Здесь вы можете:\n"
                f"• 👥 <b>Группы</b> — участники, приглашения и посещаемость\n"
                f"• 📝 <b>Тесты</b> — Smart Paste или /newmock\n"
                f"• 📊 <b>Результаты</b> — отчёт мониторинга (.xlsx)\n"
                f"• 📷 <b>Титульный лист (OMR)</b> — проверка по фото\n\n"
                f"Выберите раздел ниже 👇"
            ),
            "en": (
                f"👨‍🏫 <b>Hello, Teacher {name}!</b> 👋\n\n"
                f"🎓 <b>GRANDEC</b> — Teacher Workspace.\n\n"
                f"Here you can manage:\n"
                f"• 👥 <b>Groups</b> — members, invites, and attendance\n"
                f"• 📝 <b>Tests</b> — Smart Paste or /newmock\n"
                f"• 📊 <b>Results</b> — monitoring report (.xlsx)\n"
                f"• 📷 <b>Answer sheets (OMR)</b> — scan & grade by photo\n\n"
                f"Choose an option below 👇"
            ),
        }
        await update.message.reply_text(
            teacher_greetings[active_lang],
            parse_mode="HTML",
            reply_markup=_persistent_menu_keyboard("teacher"),
        )
        await update.message.reply_text(
            "👨‍🏫 <b>O'qituvchi boshqaruv paneli:</b>",
            parse_mode="HTML",
            reply_markup=_prepend_launcher_rows(_teacher_main_menu_keyboard(), active_lang),
        )
    else:
        student_greetings = {
            "uz": (
                f"Salom, <b>{name}</b>! 👋\n\n"
                f"🎓 <b>GRANDEC</b> — rasmiy o'quv boti.\n\n"
                f"Bu yerda:\n"
                f"• 📝 <b>Testlar</b> — ingliz tili, kimyo, biologiya, huquq va ona tili\n"
                f"• 🎯 <b>PIN Live</b> — jonli sinfxona imtihonlari\n"
                f"• 📊 <b>Natijalar</b> va Rasch tahlili\n"
                f"• 💳 <b>Tariflar</b> — PRO obuna holati\n\n"
                f"Quyidagi tugmalar orqali Mini App yoki bo'limni oching 👇"
            ),
            "ru": (
                f"Привет, <b>{name}</b>! 👋\n\n"
                f"🎓 <b>GRANDEC</b> — официальный учебный бот.\n\n"
                f"Здесь доступно:\n"
                f"• 📝 <b>Тесты</b> — английский, химия, биология, право и родной язык\n"
                f"• 🎯 <b>PIN Live</b> — живые экзамены в классе\n"
                f"• 📊 <b>Результаты</b> и Rasch-анализ\n"
                f"• 💳 <b>Тарифы</b> — статус подписки PRO\n\n"
                f"Откройте Mini App или выберите раздел ниже 👇"
            ),
            "en": (
                f"Hi, <b>{name}</b>! 👋\n\n"
                f"🎓 <b>GRANDEC</b> — official learning bot.\n\n"
                f"Here you can access:\n"
                f"• 📝 <b>Tests</b> — English, Chemistry, Biology, Law & Uzbek\n"
                f"• 🎯 <b>PIN Live</b> — live classroom exams\n"
                f"• 📊 <b>Results</b> & Rasch analytics\n"
                f"• 💳 <b>Plans</b> — PRO subscription status\n\n"
                f"Open the Mini App or pick a section below 👇"
            ),
        }
        student_menu_titles = {
            "uz": "🎓 <b>GRANDEC</b> — asosiy menyu:",
            "ru": "🎓 <b>GRANDEC</b> — главное меню:",
            "en": "🎓 <b>GRANDEC</b> — main menu:",
        }
        await update.message.reply_text(
            student_greetings[active_lang],
            parse_mode="HTML",
            reply_markup=_persistent_menu_keyboard("student"),
        )
        await update.message.reply_text(
            student_menu_titles[active_lang],
            parse_mode="HTML",
            reply_markup=_prepend_launcher_rows(_student_main_menu_keyboard(), active_lang),
        )


def _authenticate_or_provision_tg_user(auth_token_str: str, tg_user_data: dict):
    """Upsert user by Telegram identity and verify auth_token for instant 1-click SSO."""
    from django.contrib.auth import get_user_model
    from django.db import transaction
    from django.utils import timezone
    from apps.accounts.models import Profile
    from apps.notifications.models import TelegramAuthToken

    User = get_user_model()
    tg_id = tg_user_data["id"]
    tg_first = (tg_user_data.get("first_name") or "").strip()
    tg_last = (tg_user_data.get("last_name") or "").strip()
    tg_username = (tg_user_data.get("username") or "").strip()

    with transaction.atomic():
        try:
            auth_token = TelegramAuthToken.objects.select_for_update().get(token=auth_token_str)
        except TelegramAuthToken.DoesNotExist:
            return None, False

        if auth_token.is_expired or auth_token.consumed_at or auth_token.is_verified:
            return None, False

        user = User.objects.filter(telegram_chat_id=tg_id).first()
        is_new = False

        if user:
            if not user.is_active or not user.telegram_identity_verified_at:
                return None, False
            # Existing user - ensure telegram_chat_id and verified status
            update_fields = []
            if not user.telegram_chat_id:
                user.telegram_chat_id = tg_id
                update_fields.append("telegram_chat_id")
            if tg_username and not user.telegram_username:
                user.telegram_username = tg_username
                update_fields.append("telegram_username")
            if not user.telegram_identity_verified_at:
                user.telegram_identity_verified_at = timezone.now()
                update_fields.append("telegram_identity_verified_at")
            if update_fields:
                user.save(update_fields=update_fields)
        else:
            # Automatically provision student account with verified Telegram SSO
            base_email = f"tg_{tg_id}@grandec.uz"
            email = base_email
            counter = 1
            while User.objects.filter(email=email).exists():
                email = f"tg_{tg_id}_{counter}@grandec.uz"
                counter += 1

            user = User.objects.create(
                email=email,
                first_name=tg_first[:150],
                last_name=tg_last[:150],
                role=User.Role.STUDENT,
                telegram_chat_id=tg_id,
                telegram_username=tg_username[:64] if tg_username else None,
                telegram_identity_verified_at=timezone.now(),
                is_active=True,
            )
            user.set_unusable_password()
            user.save()
            is_new = True

        Profile.objects.get_or_create(user=user)
        full_name = user.get_full_name() or tg_first or "Telegram user"

        auth_token.user = user
        auth_token.telegram_chat_id = tg_id
        auth_token.full_name = full_name
        auth_token.phone_verified = False  # 1-click: no phone was shared
        auth_token.is_verified = True
        auth_token.verified_at = timezone.now()
        auth_token.conversation_state = "verified"
        auth_token.generate_short_code()
        auth_token.save()

        return user, is_new


async def _handle_auth_token(
    update: Update, context: ContextTypes.DEFAULT_TYPE, token_arg: str
) -> None:
    """Handle /start auth_<token> with instant 1-Click Telegram SSO.

    Automatically identifies or registers the user and verifies the token immediately.
    The web browser polls status and redirects straight to /dashboard with zero code input.
    """
    from django.conf import settings
    from apps.accounts.services.telegram_auth import approve_bot_auth_session
    from apps.notifications.models import TelegramAuthToken

    token = token_arg.removeprefix("auth_")
    tg_user = update.effective_user

    if not tg_user:
        await update.message.reply_text("Xatolik: Telegram foydalanuvchi aniqlanmadi.")
        return

    from apps.accounts.models import User as UserModel

    tg_lang_raw = (getattr(tg_user, "language_code", "") or "").lower()
    fallback_lang = "ru" if tg_lang_raw.startswith("ru") else ("en" if tg_lang_raw.startswith("en") else "uz")
    saved_lang = await _run_db(
        lambda: UserModel.objects.filter(telegram_chat_id=tg_user.id)
        .values_list("language", flat=True)
        .first()
    )
    active_lang = saved_lang if saved_lang in ("uz", "ru", "en") else fallback_lang

    # First check unified hashed bot login session (purpose=LOGIN, TTL=180s)
    unified_outcome, unified_sess, _ = await _run_db(
        approve_bot_auth_session,
        token,
        {
            "id": tg_user.id,
            "first_name": getattr(tg_user, "first_name", "") or "",
            "last_name": getattr(tg_user, "last_name", "") or "",
            "username": getattr(tg_user, "username", "") or "",
            "language_code": tg_lang_raw,
        },
        expected_purpose="LOGIN",
    )
    if unified_outcome != "not_found":
        _clear_auth_state(context)
        sess_lang = (getattr(unified_sess, "lang", "") or "").strip().lower()
        if sess_lang in ("uz", "ru", "en"):
            active_lang = sess_lang
        elif saved_lang in ("uz", "ru", "en"):
            active_lang = saved_lang
        elif fallback_lang in ("uz", "ru", "en"):
            active_lang = fallback_lang
        else:
            active_lang = "uz"

        site_url = (
            getattr(settings, "FRONTEND_URL", None)
            or getattr(settings, "SITE_URL", "https://grandec.uz")
        ).rstrip("/")
        login_url = f"{site_url}/login"
        raw_exchange_code = getattr(unified_sess, "_raw_exchange_code", "") or ""
        return_url = (
            f"{login_url}?tg_exchange={raw_exchange_code}"
            if raw_exchange_code
            else login_url
        )
        mini_app_url = f"{site_url}/"

        if unified_outcome == "approved":
            display_name = html.escape(
                " ".join(
                    p
                    for p in (
                        getattr(tg_user, "first_name", "") or "",
                        getattr(tg_user, "last_name", "") or "",
                    )
                    if p
                ).strip()
                or (getattr(tg_user, "username", "") or "GRANDEC")
            )
            ok_texts = {
                "uz": (
                    f"✅ <b>Kirish tasdiqlandi!</b>\n\n"
                    f"👤 <b>{display_name}</b>\n"
                    f"Holat: <b>Tasdiqlandi</b>\n\n"
                    f"Brauzeringizga (grandec.uz) qayting — tizim avtomatik ravishda ochiladi, "
                    f"yoki shu yerda Mini App’da davom eting."
                ),
                "ru": (
                    f"✅ <b>Вход подтверждён!</b>\n\n"
                    f"👤 <b>{display_name}</b>\n"
                    f"Статус: <b>Подтверждено</b>\n\n"
                    f"Вернитесь в браузер (grandec.uz) — вход выполнится автоматически, "
                    f"или откройте Mini App прямо здесь."
                ),
                "en": (
                    f"✅ <b>Login confirmed!</b>\n\n"
                    f"👤 <b>{display_name}</b>\n"
                    f"Status: <b>Confirmed</b>\n\n"
                    f"Return to your browser (grandec.uz) — you will be signed in automatically, "
                    f"or open the Mini App right here."
                ),
            }
            btn_labels = {
                "uz": ("🌐 Saytga qaytish (grandec.uz)", "📱 Shu yerda Mini App’da ochish"),
                "ru": ("🌐 Вернуться на сайт (grandec.uz)", "📱 Открыть здесь в Mini App"),
                "en": ("🌐 Return to grandec.uz", "📱 Open in Mini App here"),
            }
            return_label, mini_app_label = btn_labels[active_lang]
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton(return_label, url=return_url)],
                [InlineKeyboardButton(mini_app_label, web_app=WebAppInfo(url=mini_app_url))],
            ])
            await update.message.reply_text(
                ok_texts[active_lang], parse_mode="HTML", reply_markup=keyboard
            )
            return

        err_texts = {
            "expired": {
                "uz": "⏰ Kirish havolasining muddati tugagan.\n\ngrandec.uz sahifasiga qaytib, <b>Kirish</b> tugmasini qaytadan bosing.",
                "ru": "⏰ Срок действия ссылки для входа истёк.\n\nВернитесь на grandec.uz и нажмите <b>Войти</b> ещё раз.",
                "en": "⏰ This login link has expired.\n\nPlease return to grandec.uz and tap <b>Login</b> again.",
            },
            "used": {
                "uz": "ℹ️ Bu kirish havolasi allaqachon ishlatilgan.\n\nYangi kirish uchun grandec.uz sahifasida <b>Kirish</b> tugmasini qaytadan bosing.",
                "ru": "ℹ️ Эта ссылка для входа уже использована.\n\nВернитесь на grandec.uz и нажмите <b>Войти</b> снова.",
                "en": "ℹ️ This login link has already been used.\n\nPlease return to grandec.uz and tap <b>Login</b> again.",
            },
            "invalid": {
                "uz": "❌ Kirish havolasi noto'g'ri.\n\ngrandec.uz sahifasiga qaytib, <b>Kirish</b> tugmasini qaytadan bosing.",
                "ru": "❌ Недействительная ссылка для входа.\n\nВернитесь на grandec.uz и нажмите <b>Войти</b> ещё раз.",
                "en": "❌ Invalid login link.\n\nPlease return to grandec.uz and tap <b>Login</b> again.",
            },
        }
        retry_btn_labels = {
            "uz": "🌐 grandec.uz da qaytadan kirish",
            "ru": "🌐 Войти снова на grandec.uz",
            "en": "🌐 Login again on grandec.uz",
        }
        retry_keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton(retry_btn_labels[active_lang], url=login_url)]
        ])
        await update.message.reply_text(
            err_texts.get(unified_outcome, err_texts["invalid"])[active_lang],
            parse_mode="HTML",
            reply_markup=retry_keyboard,
        )
        return

    try:
        auth_token = await _run_db(TelegramAuthToken.objects.get, token=token)
    except TelegramAuthToken.DoesNotExist:
        await update.message.reply_text(
            "❌ Noto'g'ri yoki eskirgan token.\n\n"
            "Iltimos, veb-saytda qaytadan 'Telegram orqali kirish' tugmasini bosing."
        )
        return

    if auth_token.is_expired:
        await update.message.reply_text(
            "⏰ Token muddati tugagan (10 daqiqa).\n\n"
            "Iltimos, veb-saytda qaytadan 'Telegram orqali kirish' tugmasini bosing."
        )
        return

    if auth_token.consumed_at or auth_token.is_verified:
        await update.message.reply_text(
            "❌ Bu token allaqachon ishlatilgan.\n\n"
            "Iltimos, veb-saytda qaytadan 'Telegram orqali kirish' tugmasini bosing."
        )
        return

    user, is_new = await _run_db(
        _authenticate_or_provision_tg_user,
        token,
        {
            "id": tg_user.id,
            "first_name": getattr(tg_user, "first_name", "") or "",
            "last_name": getattr(tg_user, "last_name", "") or "",
            "username": getattr(tg_user, "username", "") or "",
        },
    )

    if not user:
        await update.message.reply_text(
            "❌ Token eskirgan yoki xatolik yuz berdi.\n\n"
            "Iltimos, saytda qaytadan 'Telegram orqali kirish' tugmasini bosing."
        )
        return

    _clear_auth_state(context)

    site_url = getattr(settings, "FRONTEND_URL", None) or getattr(settings, "SITE_URL", "https://grandec.uz")
    dashboard_url = f"{site_url.rstrip('/')}/dashboard"
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🚀 Saytga o'tish (Dashboard)", url=dashboard_url)]
    ])

    user_disp_name = user.get_full_name() or getattr(tg_user, "first_name", "") or "Foydalanuvchi"
    await update.message.reply_text(
        f"🎉 *Xush kelibsiz, {user_disp_name}!*\n\n"
        "Grand Education tizimiga 1-klikda muvaffaqiyatli kirdingiz!\n\n"
        "🌐 Brauzeringiz avtomatik ravishda platformaga yo'naltirilmoqda.",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )
    logger.info("TG 1-click SSO successful: user_id=%s, tg_id=%s, is_new=%s", user.pk, tg_user.id, is_new)


def _clear_auth_state(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Drop all Telegram-auth conversation keys."""
    for key in ("auth_state", "auth_token", "auth_name", "auth_phone"):
        context.user_data.pop(key, None)


def _complete_auth_login(auth_token_str: str, user, full_name: str, clean_phone: str):
    """Persist verification + mint the 6-digit code. Returns code or None.

    Shared by the fast path (existing account) and the new-account path.
    Callers must have checked phone uniqueness first.
    """
    from django.utils import timezone
    from apps.accounts.models import Profile
    from apps.notifications.models import TelegramAuthToken

    if user is None or not user.is_active:
        return None

    # Lock the token so a duplicate Telegram update cannot replace a code
    # after the first update has already verified it.
    with transaction.atomic():
        try:
            at = TelegramAuthToken.objects.select_for_update().get(
                token=auth_token_str,
            )
        except TelegramAuthToken.DoesNotExist:
            return None
        if at.is_expired or at.consumed_at or at.is_verified:
            return None

        has_verified_phone = bool(clean_phone)
        at.full_name = full_name
        at.phone_number = clean_phone if has_verified_phone else ""
        at.phone_verified = has_verified_phone
        at.conversation_state = "code_displayed"
        code = at.generate_short_code()
        at.user = user
        at.telegram_chat_id = getattr(user, "telegram_chat_id", None)
        at.is_verified = True
        at.verified_at = timezone.now()
        at.save(
            update_fields=[
                "full_name",
                "phone_number",
                "phone_verified",
                "conversation_state",
                "short_code",
                "user",
                "telegram_chat_id",
                "is_verified",
                "verified_at",
            ]
        )

        profile, _ = Profile.objects.get_or_create(user=user)
        if has_verified_phone and (not profile.phone or profile.phone == clean_phone):
            profile.phone = clean_phone
            profile.save(update_fields=["phone"])
    return code


async def _send_auth_code(
    update: Update, full_name: str, clean_phone: str, code: str, is_new: bool
) -> None:
    """Deliver the 6-digit website-login code (contact keyboard removed)."""
    code_display = "  ".join(code)
    identity_line = (
        f"📱 Telefon: `{clean_phone}` (✅ tasdiqlangan)"
        if clean_phone
        else "🔗 Telegram hisobingiz tasdiqlandi"
    )
    hello = (
        "🎉 *Ma'lumotlar saqlandi!*\n\n"
        if is_new
        else f"🎉 *Xush kelibsiz, {full_name}!*\n\n"
    )
    tail = (
        f"👤 Ism: *{full_name}*\n"
        f"{identity_line}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"🔑 *SIZNING KODINGIZ:*\n\n"
        f"`{code_display}`\n\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"⏰ Kod 10 daqiqa ichida eskiradi.\n\n"
        f"🌐 Veb-saytda shu kodni kiriting:\n"
        f'1. "Telegram orqali kirish" tugmasini bosing\n'
        f"2. Kodni kiriting\n"
        f"3. Tizimga kiring!"
    )
    if is_new:
        tail += "\n\n_Yangi hisob ochildi._"
    await update.message.reply_text(
        hello + tail,
        parse_mode="Markdown",
        reply_markup=ReplyKeyboardRemove(),
    )


async def _student_classrooms_reply(update: Update, user) -> None:
    """A student's active classrooms with open assignments and a link to each classroom."""
    from asgiref.sync import sync_to_async

    def build():
        from django.conf import settings as dj_settings
        from django.db.models import Count, Q
        from django.utils import timezone

        from apps.courses.models import Homework, StudentGroup

        now = timezone.now()
        groups = list(
            StudentGroup.objects.filter(students=user, status=StudentGroup.Status.ACTIVE)
            .select_related("teacher")
            .annotate(open_work=Count(
                "homeworks",
                filter=Q(homeworks__status=Homework.Status.ACTIVE, homeworks__due_date__gte=now)
                & (Q(homeworks__student__isnull=True) | Q(homeworks__student=user)),
                distinct=True,
            ))
            .order_by("name")[:10]
        )
        site = getattr(dj_settings, "SITE_URL", "https://grandec.uz").rstrip("/")
        return groups, site

    if user is None:
        await update.message.reply_text("Hisobni aniqlab bo'lmadi. /start ni bosing.")
        return
    groups, site = await sync_to_async(build)()
    if not groups:
        await update.message.reply_text(
            "👥 Siz hali hech qaysi guruhga qo'shilmagansiz.\nUstozingizdan taklif havolasi yoki guruh kodini so'rang.",
            reply_markup=_persistent_menu_keyboard("student"),
        )
        return
    lines = ["👥 <b>Guruhlarim</b>", ""]
    buttons = []
    for g in groups:
        teacher = g.teacher.get_full_name() if g.teacher_id else ""
        lines.append(f"• <b>{html.escape(g.name)}</b>" + (f" — {html.escape(teacher)}" if teacher else "")
                     + (f"\n   📌 Ochiq vazifalar: {g.open_work}" if g.open_work else ""))
        if site.startswith("https://"):
            buttons.append([InlineKeyboardButton(f"🔗 {g.name[:40]}", url=f"{site}/groups/{g.pk}")])
    buttons.append([InlineKeyboardButton("📚 Mening vazifalarim", callback_data="menu_homework")])
    await update.message.reply_text("\n".join(lines), parse_mode="HTML", reply_markup=InlineKeyboardMarkup(buttons))


async def auth_conversation_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle text messages during Telegram auth or essay submission."""
    essay_state = context.user_data.get("bot_essay_state")
    if essay_state in ("awaiting_text", "awaiting_submission"):
        await _handle_bot_essay_text(update, context)
        return
    if essay_state == ESSAY_OCR_EDIT_STATE:
        await _handle_ocr_corrected_text(update, context)
        return

    # -----------------------------------------------------------------------
    # Persistent Keyboard Button Taps & RBAC Enforcement
    # -----------------------------------------------------------------------
    from .menu_i18n import canonical_menu_text

    raw_text = canonical_menu_text((getattr(update.message, "text", "") or "").strip())

    # --- Teacher /newmock wizard: answer keys sent after choosing subject (+RASH) via buttons ---
    if context.user_data.get("awaiting_newmock_keys"):
        from apps.tests.mock_service import (
            create_quick_mock,
            looks_like_mock_keys,
        )

        if raw_text.lower() in ("/cancel", "bekor qilish", "cancel", "/bekor"):
            for key in ("awaiting_newmock_keys", "newmock_subject", "newmock_rash"):
                context.user_data.pop(key, None)
            await update.message.reply_text(
                "❌ Mock yaratish bekor qilindi. Qaytadan boshlash uchun /newmock yuboring."
            )
            return
        if not raw_text.startswith("/"):
            user = await _get_or_create_user_async(update)
            role = _get_user_role(
                user, update.effective_user.id if update.effective_user else None
            )
            if role not in ("teacher", "admin"):
                for key in ("awaiting_newmock_keys", "newmock_subject", "newmock_rash"):
                    context.user_data.pop(key, None)
                await update.message.reply_text(
                    "⛔️ Bu buyruq faqat o'qituvchilar uchun!",
                    reply_markup=_persistent_menu_keyboard(role),
                )
                return
            if not looks_like_mock_keys(raw_text):
                await update.message.reply_text(
                    "⚠️ Bu javoblar kalitiga o'xshamadi. Kalitni yuboring:\n"
                    "`1a2b3c4d5a...40b` yoki `1:A, 2:B, 3:C...`\n\n"
                    "Bekor qilish: /cancel",
                    parse_mode="Markdown",
                )
                return
            subject = context.user_data.get("newmock_subject", "uzbek")
            enable_rash = bool(context.user_data.get("newmock_rash"))
            for key in ("awaiting_newmock_keys", "newmock_subject", "newmock_rash"):
                context.user_data.pop(key, None)
            try:
                res = await _run_db(
                    create_quick_mock,
                    user,
                    raw_text,
                    subject=subject,
                    enable_rash=enable_rash,
                )
                await update.message.reply_text(
                    _newmock_created_text(res), parse_mode="Markdown"
                )
            except Exception as e:
                await update.message.reply_text(f"⚠️ Mock test yaratishda xatolik: {e}")
            return

    # --- Classroom, homework and ranking shortcuts (all roles) ---
    if raw_text == "🏆 Reyting":
        from .group_assistant import unified_leaderboard_handler

        await unified_leaderboard_handler(update, context)
        return
    if raw_text == "📌 Vazifa berish":
        user = await _get_or_create_user_async(update)
        role = _get_user_role(user, update.effective_user.id if update.effective_user else None)
        if role not in ("teacher", "admin"):
            await update.message.reply_text("⛔️ Bu buyruq faqat o'qituvchilar uchun!", reply_markup=_persistent_menu_keyboard(role))
            return
        await new_homework_handler(update, context)
        return
    if raw_text == "👥 Guruhlarim":
        user = await _get_or_create_user_async(update)
        role = _get_user_role(user, update.effective_user.id if update.effective_user else None)
        if role == "student":
            await _student_classrooms_reply(update, user)
            return

    # --- Student Persistent Buttons ---
    if raw_text in (
        "📚 Mening vazifalarim",
        "📚 Vazifalarim",
        "Mening vazifalarim",
        "Vazifalarim",
        "/vazifalarim",
        "/homework",
    ):
        from apps.notifications.bot.homework_commands import my_homework_handler
        await my_homework_handler(update, context)
        return
    elif raw_text in ("✍️ Esse yozish", "✍️ Esse"):
        await essays_handler(update, context)
        return
    elif raw_text in (
        "📚 Test ishlash",
        "📚 Test topshirish",
        "🧠 Test / Quiz",
        "🧠 Quiz",
        "📝 Testlar",
    ):
        await tests_handler(update, context)
        return
    elif raw_text in (
        "📷 Titul varaqni tekshirish (OMR)",
        "📷 Titul varaqni tekshirish",
        "📷 Titul varaq",
        "/omr",
        "Titul varaq",
    ):
        await omr_scan_prompt_handler(update, context)
        return
    elif raw_text in ("⚔️ Arena (1v1)", "⚔️ Arena"):
        await arena_handler(update, context)
        return
    elif raw_text in ("📜 Sertifikatlarim", "📜 Sertifikatlar"):
        await certificates_handler(update, context)
        return
    elif raw_text in (
        "💳 Obunani yangilash / To'lov qilish",
        "💳 Tariflar / Obuna",
        "💳 Tariflar",
        "💳 Obuna",
        "💳 Mening tarifim",
        "💳 To'lov",
        "💳 Tarif",
        "/tolov",
        "/pay",
    ):
        await plans_and_payment_handler(update, context)
        return
    elif raw_text in (
        "👤 Natijalar / Profil",
        "👤 Profil",
        "👤 Profilim",
        "📊 Natijalarim",
        "📊 Natijalar",
    ):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role == "teacher":
            await teacher_profile_handler(update, context)
        elif role == "admin":
            await admin_panel_handler(update, context)
        else:
            await profile_handler(update, context)
        return
    elif raw_text in ("📅 Davomat", "📅 Davomatim"):
        await myattendance_handler(update, context)
        return
    elif raw_text in (
        "👨‍👩‍👧 Ota-ona nazorati",
        "👨‍👩‍👧 Ota-onani ulash",
        "Ota-ona nazorati",
        "Ota-ona",
    ):
        await parent_start_handler(update, context)
        return
    elif raw_text in (
        "🏆 Yakshanba Turniri",
        "🏆 Turnir",
        "Yakshanba Turniri",
        "Turnir",
    ):
        await tournament_handler(update, context)
        return
    elif raw_text in ("📝 Mock Test (#kod)", "📝 Mock Test", "Mock Test"):
        context.user_data["awaiting_mock_code"] = True
        text = (
            "📝 *MILLIY SERTIFIKAT MOCK TESTGA ULANISH*\n\n"
            "Ustozingiz bergan Mock kodini botga yuboring:\n"
            "Masalan: `#MOCK-401` yoki `MOCK-401`\n\n"
            "📌 Kodni yozib yuborganingizdan so'ng, test darhol boshlanadi va rasmiy BMB darajangiz (A+, A, B+...) hisoblab beriladi."
        )
        await update.message.reply_text(text, parse_mode="Markdown")
        return

    # --- Teacher Persistent Buttons ---
    elif raw_text in ("📝 Yangi test yaratish (Smart Paste)", "📝 Yangi test yaratish", "📝 Yangi Mock yaratish (/newmock)", "📝 Yangi Mock yaratish"):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role not in ("teacher", "admin"):
            await update.message.reply_text(
                "⛔️ Bu buyruq faqat o'qituvchilar uchun!",
                reply_markup=_persistent_menu_keyboard(role),
            )
            return
        await newmock_handler(update, context)
        return
    elif raw_text in ("👥 Mening guruhlarim va davomat", "👥 Mening guruhlarim", "👥 Guruhlarim", "Mening guruhlarim"):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role not in ("teacher", "admin"):
            await update.message.reply_text(
                "⛔️ Bu buyruq faqat o'qituvchilar uchun!",
                reply_markup=_persistent_menu_keyboard(role),
            )
            return
        await groups_handler(update, context)
        return
    elif raw_text in (
        "📊 O'quvchilar natijalari (Excel)",
        "📊 O'quvchilar natijalari",
        "📊 O'quvchilar hisoboti (Excel)",
        "📊 O'quvchilar hisoboti",
        "O'quvchilar hisoboti (Excel)",
    ):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role not in ("teacher", "admin"):
            await update.message.reply_text(
                "⛔️ Bu buyruq faqat o'qituvchilar uchun!",
                reply_markup=_persistent_menu_keyboard(role),
            )
            return
        await teacher_excel_report_handler(update, context)
        return
    elif raw_text in ("📚 Testlar bazasi", "Testlar bazasi"):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role not in ("teacher", "admin"):
            await update.message.reply_text(
                "⛔️ Bu buyruq faqat o'qituvchilar uchun!",
                reply_markup=_persistent_menu_keyboard(role),
            )
            return
        await teacher_test_bank_handler(update, context)
        return
    elif raw_text in ("👤 Shaxsiy kabinet", "Shaxsiy kabinet"):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role == "teacher":
            await teacher_profile_handler(update, context)
            return
        elif role == "admin":
            await admin_panel_handler(update, context)
            return
        else:
            await profile_handler(update, context)
            return
    elif raw_text in ("🌐 Web kabinetga kirish", "Web kabinet"):
        await web_cabinet_handler(update, context)
        return

    # --- Superadmin Persistent Buttons ---
    elif raw_text in (
        "📥 Yangi to'lov cheklari (Tasdiqlash)",
        "📥 Yangi to'lov cheklari",
        "Yangi to'lov cheklari",
    ):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role != "admin":
            await update.message.reply_text(
                "⛔️ Bu bo'lim faqat administratorlar uchun!",
                reply_markup=_persistent_menu_keyboard(role),
            )
            return
        await admin_pending_receipts_handler(update, context)
        return
    elif raw_text in ("📈 Umumiy statistika", "Umumiy statistika"):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role != "admin":
            await update.message.reply_text(
                "⛔️ Bu bo'lim faqat administratorlar uchun!",
                reply_markup=_persistent_menu_keyboard(role),
            )
            return
        await admin_stats_handler(update, context)
        return
    elif raw_text in ("👨‍🏫 O'qituvchilarni tasdiqlash", "O'qituvchilarni tasdiqlash"):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role != "admin":
            await update.message.reply_text(
                "⛔️ Bu bo'lim faqat administratorlar uchun!",
                reply_markup=_persistent_menu_keyboard(role),
            )
            return
        await admin_pending_teachers_handler(update, context)
        return
    elif raw_text in ("⚙️ Tizim sozlamalari", "Tizim sozlamalari"):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role != "admin":
            await update.message.reply_text(
                "⛔️ Bu bo'lim faqat administratorlar uchun!",
                reply_markup=_persistent_menu_keyboard(role),
            )
            return
        await admin_settings_handler(update, context)
        return
    elif raw_text in ("🎓 O'quvchi menyusi", "👨‍🎓 O'quvchi rejimi"):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role != "admin":
            await update.message.reply_text(
                "⛔️ Bu buyruq faqat administratorlar uchun!"
            )
            return
        await update.message.reply_text(
            "🎓 O'quvchi rejimi ko'rinishi faollashtirildi 👇",
            reply_markup=_persistent_menu_keyboard("student", is_admin=True),
        )
        await update.message.reply_text(
            "🎓 *Ona Tili & Adabiyot* — O'quvchi boshqaruv paneli:",
            parse_mode="Markdown",
            reply_markup=_student_main_menu_keyboard(is_admin=True),
        )
        return
    elif raw_text in ("👨‍🏫 O'qituvchi menyusi", "👨‍🏫 O'qituvchi rejimi"):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role != "admin":
            await update.message.reply_text(
                "⛔️ Bu buyruq faqat administratorlar uchun!"
            )
            return
        await update.message.reply_text(
            "👨‍🏫 O'qituvchi rejimi ko'rinishi faollashtirildi 👇",
            reply_markup=_persistent_menu_keyboard("teacher", is_admin=True),
        )
        await update.message.reply_text(
            "👨‍🏫 *GRAND EDUCATION* — O'qituvchi boshqaruv paneli:",
            parse_mode="Markdown",
            reply_markup=_teacher_main_menu_keyboard(is_admin=True),
        )
        return
    elif raw_text in ("👑 Admin menyusi", "👑 Admin paneli", "👑 Admin panel"):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role != "admin":
            await update.message.reply_text(
                "⛔️ Bu bo'lim faqat administratorlar uchun!"
            )
            return
        await admin_panel_handler(update, context)
        return

    # Check for awaiting_create_group state
    if context.user_data.get("awaiting_create_group"):
        context.user_data.pop("awaiting_create_group", None)
        user = await _get_or_create_user_async(update)
        group_name = raw_text.strip()
        if len(group_name) < 2:
            await update.message.reply_text("Iltimos, guruh nomini to'liqroq kiriting.")
            return
        from apps.courses.models import StudentGroup

        grp = await _run_db(
            lambda: StudentGroup.objects.create(teacher=user, name=group_name)
        )
        invite_code = grp.invite_code or f"GR-{grp.id}"
        await update.message.reply_text(
            f"✅ *Yangi guruh muvaffaqiyatli ochildi!*\n\n"
            f"🏫 Guruh nomi: *{grp.name}*\n"
            f"📌 Taklif kodi: `#{invite_code}`\n\n"
            f"O'quvchilaringizga ushbu kodni yuboring. O'quvchi botga `#{invite_code}` deb yozishi "
            f"bilanoq guruhga qo'shiladi va unga avtomatik PRO tarifi beriladi!",
            parse_mode="Markdown",
            reply_markup=_persistent_menu_keyboard("teacher"),
        )
        return

    # Check for #MOCK-XXX or MOCK-XXX code input or awaiting_mock_code
    upper_raw = raw_text.upper().strip()
    is_awaiting_mock = bool(context.user_data.get("awaiting_mock_code"))
    if (
        upper_raw.startswith("#MOCK-")
        or (upper_raw.startswith("MOCK-") and len(upper_raw) >= 6)
        or is_awaiting_mock
    ):

        def _load_mock():
            from apps.tests.mock_service import find_mock_by_code, mock_subject_label
            from apps.tests.rash_architecture import assessment_subject, is_english_assessment

            m = find_mock_by_code(raw_text)
            if not m:
                return None
            # assessment_subject() reclassifies legacy English tests that were
            # stored with subject="uzbek", so the label can never be wrong.
            subject = assessment_subject(m)
            if is_english_assessment(m):
                scoring = "IELTS band va CEFR darajasi baholanadi."
            elif getattr(m, "enable_rash", False):
                scoring = "1PL RASH balli baholanadi (T = 50 + 10θ · A+…C)."
            else:
                scoring = "Natija xom foizlarda baholanadi."
            return {
                "id": m.id,
                "title": m.title,
                "total_questions": m.total_questions,
                "time_limit_minutes": m.time_limit_minutes,
                "subject_label": mock_subject_label(subject),
                "scoring": scoring,
            }

        mock_test = await _run_db(_load_mock)
        if mock_test:
            context.user_data.pop("awaiting_mock_code", None)
            text = (
                f"📋 *MOCK TEST TOPILDI*\n\n"
                f"📚 Fan: *{mock_test['subject_label']}*\n"
                f"📌 Test: *{mock_test['title']}*\n"
                f"🔢 Savollar soni: *{mock_test['total_questions']} ta*\n"
                f"⏱ Vaqt: *{mock_test['time_limit_minutes']} daqiqa*\n"
                f"🎯 {mock_test['scoring']}\n\n"
                f"Testni Telegramda boshlashga tayyormisiz?"
            )
            buttons = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "🚀 Testni boshlash",
                            callback_data=f"quiz_start_{mock_test['id']}",
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            "❌ Bekor qilish", callback_data="menu_main"
                        )
                    ],
                ]
            )
            await update.message.reply_text(
                text, parse_mode="Markdown", reply_markup=buttons
            )
            return
        elif (
            is_awaiting_mock
            or upper_raw.startswith("#MOCK-")
            or upper_raw.startswith("MOCK-")
        ):
            context.user_data.pop("awaiting_mock_code", None)
            await update.message.reply_text(
                f"❌ '{raw_text}' kodi bo'yicha Mock test topilmadi.\n"
                f"Iltimos, ustozingiz bergan kodni to'g'ri kiritganingizni tekshiring (masalan: `#MOCK-401`).",
                parse_mode="Markdown",
            )
            return

    # Check for #GR-XXX, GR-XXX group invite code, token or awaiting_group_invite input
    is_awaiting_invite = bool(context.user_data.get("awaiting_group_invite"))
    if is_awaiting_invite or upper_raw.startswith("#GR-") or (
        upper_raw.startswith("GR-") and len(upper_raw) >= 5
    ) or (upper_raw.startswith("JOIN_") or upper_raw.startswith("GRP_")):
        context.user_data.pop("awaiting_group_invite", None)
        clean_code = raw_text.strip().removeprefix("#").strip()
        for prefix in ("join_", "grp_", "invite_", "group_"):
            if clean_code.lower().startswith(prefix):
                clean_code = clean_code[len(prefix):].strip()
                break

        from apps.courses.invitation_service import join_group_by_code, join_group_by_token

        user = await _get_or_create_user_async(update)
        def _join_action():
            from django.core.exceptions import ValidationError
            from apps.courses.models import GroupInvitation

            def _clean_err(err: Exception) -> str:
                if isinstance(err, ValidationError) and getattr(err, "messages", None):
                    return err.messages[0]
                return str(err)

            if GroupInvitation.objects.filter(token=clean_code).exists():
                try:
                    return join_group_by_token(user, clean_code)
                except Exception as err:
                    return {"status": "error", "message": _clean_err(err)}
            try:
                return join_group_by_code(user, clean_code)
            except Exception as err:
                return {"status": "error", "message": _clean_err(err)}

        res = await _run_db(_join_action)
        site_url = getattr(settings, "SITE_URL", "https://grandec.uz").rstrip("/")
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "📱 Sinfxona testlarini ochish (Mini App)",
                    web_app=WebAppInfo(url=f"{site_url}/tma/?tab=classroom"),
                )
            ]
        ])
        if res.get("status") in ("joined", "already_member"):
            group_name = res.get("group_name", "Guruh")
            teacher_name = res.get("teacher_name", "O'qituvchi")
            await update.message.reply_text(
                f"✅ <b>Guruhga muvaffaqiyatli qo'shildingiz!</b>\n\n"
                f"🏫 Guruh nomi: <b>{group_name}</b>\n"
                f"👨‍🏫 O'qituvchi: <b>{teacher_name}</b>\n\n"
                f"📚 <b>Sizga ustozingiz klassrumidagi barcha vazifalar va testlar bepul taqdim etiladi!</b>\n"
                f"• Sinfxona testlari va dars topshiriqlariga to'liq kirish\n"
                f"• Barcha natijalaringiz ustozingiz guruh jurnalida aks etadi.",
                parse_mode="HTML",
                reply_markup=keyboard,
            )
            return
        else:
            await update.message.reply_text(
                f"❌ '{raw_text}' kodi bo'yicha guruh topilmadi yoki ulanishda xatolik yuz berdi ({res.get('message', 'Noma\'lum xatolik')}).\n\n"
                f"Iltimos, ustozingiz bergan taklif kodini to'g'ri kiritganingizni tekshiring (masalan: `GR-101`).",
                parse_mode="Markdown",
                reply_markup=_persistent_menu_keyboard("student"),
            )
            return

    # Phone contacts alone cannot claim a teacher account. Use the existing
    # authenticated web account-link flow, which verifies ownership explicitly.
    contact = getattr(update.message, "contact", None)
    if contact and context.user_data.get("awaiting_teacher_contact"):
        context.user_data.pop("awaiting_teacher_contact", None)
        await update.message.reply_text(
            "O'qituvchi hisobini ulash uchun avval LMS hisobingizga kiring va "
            "profilingizdagi Telegram ulash funksiyasidan foydalaning."
        )
        return

    # A phone suffix or reusable six-digit code is not proof of guardianship.
    if context.user_data.get("awaiting_parent_code") and (contact or (raw_text.isdigit() and len(raw_text) == 6)):
        context.user_data.pop("awaiting_parent_code", None)
        await update.message.reply_text("O'quvchidan xavfsiz ota-ona ulanish havolasini oling.")
        return

    # Teacher /newmock command with strict RBAC
    if raw_text.lower().startswith("/newmock") or raw_text.lower().startswith(
        "#newmock"
    ):
        user = await _get_or_create_user_async(update)
        role = _get_user_role(
            user, update.effective_user.id if update.effective_user else None
        )
        if role not in ("teacher", "admin"):
            await update.message.reply_text(
                "⛔️ Bu buyruq faqat o'qituvchilar uchun!",
                reply_markup=_persistent_menu_keyboard(role),
            )
            return

        parts = raw_text.split(maxsplit=1)
        from apps.tests.mock_service import create_quick_mock, parse_newmock_args

        subject, enable_rash, key_str = parse_newmock_args(
            parts[1] if len(parts) > 1 else ""
        )
        if not key_str:
            # No keys yet → interactive wizard: subject → (RASH toggle) → keys.
            await new_test_smart_paste_prompt(update, context)
            return

        try:
            res = await _run_db(
                create_quick_mock,
                user,
                key_str,
                subject=subject,
                enable_rash=enable_rash,
            )
            await update.message.reply_text(
                _newmock_created_text(res), parse_mode="Markdown"
            )
        except Exception as e:
            await update.message.reply_text(f"Xatolik: {e}")
        return

    from django.utils import timezone

    auth_state = context.user_data.get("auth_state")
    if not auth_state or auth_state == "idle":
        help_text = (
            "👋 Assalomu alaykum! Kerakli bo'limni tanlash uchun quyidagi menyu tugmalaridan foydalaning:\n\n"
            "✍️ *Esse yozish* — AI orqali 12 mezonli esse tahlili va tahriri\n"
            "📚 *Test ishlash* — Fast CBT Mini App yoki Telegram chat orqali quiz\n"
            "📝 *Mock Test (#kod)* — Ustozingiz kodi orqali mock imtihon\n"
            "⚔️ *Arena (1v1)* — Boshqa o'quvchilar bilan real vaqtda bellashuv\n"
            "👤 *Natijalar / Profil* — Ballar, sertifikatlar va shaxsiy statistika\n"
            "💳 *Tariflar / Obuna* — Starter va Premium obunalar hamda to'lov"
        )
        await update.message.reply_text(
            help_text,
            parse_mode="Markdown",
            reply_markup=_persistent_menu_keyboard(),
        )
        return

    auth_token_str = context.user_data.get("auth_token")
    if not auth_token_str:
        return

    text = (update.message.text or "").strip()
    tg_user = update.effective_user

    if auth_state == "awaiting_name":
        # Name for a NEW account — the verified phone is already stored.
        if update.message.contact:
            await update.message.reply_text(
                "Iltimos, ism-familiyangizni matn bilan yozing."
            )
            return
        if len(text) < 3 or len(text) > 100:
            await update.message.reply_text(
                "Iltimos, to'liq ism-familiyani kiriting (3-100 belgi)."
            )
            return
        clean_phone = context.user_data.get("auth_phone", "")
        if not clean_phone:
            _clear_auth_state(context)
            await update.message.reply_text(
                "Sessiya eskirgan. Veb-saytda qaytadan 'Telegram orqali kirish' tugmasini bosing.",
                reply_markup=ReplyKeyboardRemove(),
            )
            return
        user = await _get_or_create_user_async(update)
        if user is None:
            _clear_auth_state(context)
            await update.message.reply_text(
                "Telegram hisobingiz bog'lanishini qayta tasdiqlang yoki administratorga murojaat qiling.",
                reply_markup=ReplyKeyboardRemove(),
            )
            return
        name_parts = text.split(" ", 1)
        user.first_name = name_parts[0][:150]
        user.last_name = (name_parts[1] if len(name_parts) > 1 else "")[:150]
        await _run_db(user.save, update_fields=["first_name", "last_name"])
        await _finish_new_account(
            update, context, auth_token_str, user, text, clean_phone
        )
        return

    elif auth_state == "awaiting_phone":
        # Prefer verified contact if shared via Telegram button
        import re as _re

        contact = getattr(update.message, "contact", None)
        if contact and contact.phone_number:
            # Enforce one true number: only Telegram-verified contact is accepted
            if not contact.user_id or contact.user_id != tg_user.id:
                await update.message.reply_text(
                    "Kontakt sizga tegishli emas. Iltimos, o'z kontaktingizni yuboring.",
                    reply_markup=ReplyKeyboardMarkup(
                        [
                            [
                                KeyboardButton(
                                    text="📱 Telefonni yuborish", request_contact=True
                                )
                            ]
                        ],
                        resize_keyboard=True,
                        one_time_keyboard=True,
                    ),
                )
                return
            clean_phone = (
                contact.phone_number.replace(" ", "")
                .replace("-", "")
                .replace("(", "")
                .replace(")", "")
            )
            if not _re.fullmatch(r"\+?\d{7,15}", clean_phone):
                await update.message.reply_text(
                    "Noto'g'ri telefon raqam. Iltimos, tugmani qayta bosing.",
                    reply_markup=ReplyKeyboardMarkup(
                        [
                            [
                                KeyboardButton(
                                    text="📱 Telefonni yuborish", request_contact=True
                                )
                            ]
                        ],
                        resize_keyboard=True,
                        one_time_keyboard=True,
                    ),
                )
                return
        else:
            # Only verified contact allowed — reject typed numbers
            keyboard = ReplyKeyboardMarkup(
                [[KeyboardButton(text="📱 Telefonni yuborish", request_contact=True)]],
                resize_keyboard=True,
                one_time_keyboard=True,
            )
            await update.message.reply_text(
                "Iltimos, telefon raqamingizni tasdiqlash uchun tugmani bosing:\n📱 Telefonni yuborish",
                reply_markup=keyboard,
            )
            return

        # Check for an existing account before provisioning. A phone match
        # requires authenticated linking; only a new number proceeds to name.
        from apps.accounts.services.telegram_identity import (
            TelegramAuthAmbiguous,
            TelegramAuthConflict,
            TelegramIdentityUnverified,
            resolve_bot_auth_user,
        )

        try:
            user, _how = await _run_db(resolve_bot_auth_user, tg_user.id, clean_phone)
        except (
            TelegramAuthConflict,
            TelegramAuthAmbiguous,
            TelegramIdentityUnverified,
        ) as exc:
            _clear_auth_state(context)
            await update.message.reply_text(
                str(exc), reply_markup=ReplyKeyboardRemove()
            )
            return
        except ValueError as exc:
            _clear_auth_state(context)
            await update.message.reply_text(
                str(exc) or "Hisob faol emas.", reply_markup=ReplyKeyboardRemove()
            )
            return

        if user is None:
            # New number — remember it and ask for a name to open an account.
            context.user_data["auth_phone"] = clean_phone
            context.user_data["auth_state"] = "awaiting_name"
            await update.message.reply_text(
                "Bu raqamda hisob topilmadi.\n\n"
                "Yangi hisob ochish uchun to'liq ism-familiyangizni yozing:\n"
                "(Masalan: Ali Karimov)",
                reply_markup=ReplyKeyboardRemove(),
            )
            return

        # Existing account with a verified Telegram link: fast code.
        await _finish_existing_account(
            update,
            context,
            auth_token_str,
            user,
            user.get_full_name() or tg_user.first_name or "",
            clean_phone,
        )
        return


async def _finish_existing_account(
    update, context, auth_token_str, user, full_name, clean_phone
) -> None:
    """Complete bot login for a matched account: uniqueness guard + code."""
    from apps.accounts.services.telegram_identity import find_users_by_phone

    tg_user = update.effective_user

    def _phone_taken_by_other():
        return any(u.pk != user.pk for u in find_users_by_phone(clean_phone))

    if await _run_db(_phone_taken_by_other):
        _clear_auth_state(context)
        await update.message.reply_text(
            "Bu telefon raqami boshqa hisobga bog'langan. Boshqa raqam bilan urinib ko'ring yoki administratorga murojaat qiling.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    code = await _run_db(
        _complete_auth_login, auth_token_str, user, full_name, clean_phone
    )
    if code is None:
        _clear_auth_state(context)
        await update.message.reply_text(
            "❌ Token eskirgan yoki topilmadi.\n"
            "Veb-saytda qaytadan 'Telegram orqali kirish' tugmasini bosing."
        )
        return

    await _send_auth_code(update, full_name, clean_phone, code, is_new=False)
    _clear_auth_state(context)
    logger.info(
        "TG auth fast code: user_id=%s, tg_id=%s",
        user.pk,
        tg_user.id if tg_user else "?",
    )


async def _finish_new_account(
    update, context, auth_token_str, user, full_name, clean_phone
) -> None:
    """Complete bot login for a just-provisioned account."""
    from apps.accounts.services.telegram_identity import find_users_by_phone

    tg_user = update.effective_user

    def _phone_taken_by_other():
        return any(u.pk != user.pk for u in find_users_by_phone(clean_phone))

    if await _run_db(_phone_taken_by_other):
        _clear_auth_state(context)
        await update.message.reply_text(
            "Bu telefon raqami boshqa hisobga bog'langan. Boshqa raqam bilan urinib ko'ring yoki administratorga murojaat qiling.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    code = await _run_db(
        _complete_auth_login, auth_token_str, user, full_name, clean_phone
    )
    if code is None:
        _clear_auth_state(context)
        await update.message.reply_text(
            "❌ Token eskirgan yoki topilmadi.\n"
            "Veb-saytda qaytadan 'Telegram orqali kirish' tugmasini bosing."
        )
        return

    await _send_auth_code(update, full_name, clean_phone, code, is_new=True)
    _clear_auth_state(context)
    logger.info(
        "TG auth code generated: user=%s, tg_id=%s",
        full_name,
        tg_user.id if tg_user else "?",
    )


# ---------------------------------------------------------------------------
# /help
# ---------------------------------------------------------------------------


async def help_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /help command safely."""
    try:
        user = await _get_or_create_user_async(update)
        role = (
            _get_user_role(user, update.effective_user.id if update.effective_user else None)
            if user
            else "student"
        )
    except Exception:
        role = "student"

    from .bot_i18n import bt

    text = f"{bt('help_title')}\n\n{bt('help_student')}\n"
    if role in ("teacher", "admin"):
        text += f"\n{bt('help_teacher')}\n"
    if role == "admin":
        text += f"\n{bt('help_admin')}\n"
    text += f"\n{bt('help_web')}"

    try:
        await send_reply(update, text, parse_mode="HTML")
    except Exception as exc:
        logger.warning("help_handler HTML reply failed (%s), retrying plain text", exc)
        clean = text.replace("<b>", "").replace("</b>", "")
        try:
            await send_reply(update, clean)
        except Exception as inner_exc:
            logger.exception("help_handler fallback failed: %s", inner_exc)


# ---------------------------------------------------------------------------
# /profile
# ---------------------------------------------------------------------------


async def profile_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /profile command — show user stats."""
    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi.")
        return

    from apps.results.models import Result, Certificate
    from apps.essays.models import EssaySubmission
    from apps.games.models import UserGameScore, UserBadge

    def _get_profile_data():
        results = Result.objects.filter(student=user)
        essays = EssaySubmission.objects.filter(student=user)
        game_scores = list(UserGameScore.objects.filter(user=user))
        certificates = Certificate.objects.filter(student=user)
        badges = UserBadge.objects.filter(user=user)
        total_xp = sum(gs.total_xp for gs in game_scores)
        total_coins = sum(gs.total_coins for gs in game_scores)
        return {
            "test_count": results.count(),
            "passed_count": results.filter(is_passed=True).count(),
            "essay_count": essays.count(),
            "graded_count": essays.filter(status="graded").count(),
            "cert_count": certificates.count(),
            "games_played": sum(gs.games_played for gs in game_scores),
            "total_xp": total_xp,
            "total_coins": total_coins,
            "badge_count": badges.count(),
        }

    data = await _run_db(_get_profile_data)

    text = (
        f"👤 *Profil*\n\n"
        f"📛 Ism: *{user.get_full_name()}*\n"
        f"📧 Email: `{user.email}`\n"
        f"🎭 Roli: *{user.get_role_display() if hasattr(user, 'get_role_display') else user.role}*\n\n"
        f"📊 *Statistika:*\n"
        f"  📝 Testlar: *{data['test_count']}* topshirish, *{data['passed_count']}* o'tilgan\n"
        f"  ✍️ Esselar: *{data['essay_count']}* yozilgan, *{data['graded_count']}* baholangan\n"
        f"  🏆 Sertifikatlar: *{data['cert_count']}*\n"
        f"  🎮 O'yinlar: *{data['games_played']}* o'ynalgan\n"
        f"  ⚡ XP: *{data['total_xp']}*\n"
        f"  🪙 Tanga: *{data['total_coins']}*\n"
        f"  🎖️ Badgelar: *{data['badge_count']}*"
    )

    await send_reply(update, text, parse_mode="Markdown")


# ---------------------------------------------------------------------------
# /tests
# ---------------------------------------------------------------------------


async def tests_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /tests & '📚 Test ishlash': Testlar → Fan → Test (server attempts)."""
    from apps.notifications.bot.chat_test import show_subjects

    await show_subjects(update, context)


# ---------------------------------------------------------------------------
# /results — Barcha natijalar (test + esse + tahlil)
# ---------------------------------------------------------------------------


async def _show_students_results(
    update: Update, context: ContextTypes.DEFAULT_TYPE, teacher
) -> None:
    """Show all students' results for teachers/admins."""

    def _get_students_overview():
        from django.contrib.auth import get_user_model
        from django.db.models import Avg, Count, Q, Value
        from django.db.models.functions import Coalesce
        from apps.results.models import Result
        from apps.essays.models import EssaySubmission

        User = get_user_model()

        # Aggregated test stats per student — 1 query instead of N+1
        test_rows = (
            Result.objects.filter(student__role="student")
            .values("student_id")
            .annotate(
                test_count=Count("id"),
                test_avg=Coalesce(Avg("percentage"), Value(0)),
                test_passed=Count("id", filter=Q(is_passed=True)),
            )
        )
        test_stats = {r["student_id"]: r for r in test_rows}

        # Aggregated graded-essay stats per student
        essay_rows = (
            EssaySubmission.objects.filter(student__role="student", status="graded")
            .values("student_id")
            .annotate(
                essay_count=Count("id"),
                essay_avg=Coalesce(Avg("total_score"), Value(0)),
            )
        )
        essay_stats = {r["student_id"]: r for r in essay_rows}

        overview = []
        for student in User.objects.filter(role="student").order_by("first_name"):
            t = test_stats.get(student.id, {})
            e = essay_stats.get(student.id, {})
            test_count = t.get("test_count", 0)
            essay_count = e.get("essay_count", 0)

            if test_count > 0 or essay_count > 0:
                overview.append(
                    {
                        "id": student.id,
                        "name": student.get_full_name() or student.email,
                        "test_count": test_count,
                        "test_avg": round(float(t.get("test_avg") or 0), 1),
                        "test_passed": t.get("test_passed", 0),
                        "essay_count": essay_count,
                        "essay_avg": round(float(e.get("essay_avg") or 0), 1),
                    }
                )

        # Sort by overall score (descending)
        overview.sort(
            key=lambda x: (x["test_avg"] + x["essay_avg"] * 100 / 24) / 2, reverse=True
        )
        return overview

    students = await _run_db(_get_students_overview)

    if not students:
        await send_reply(
            update,
            "📊 *O'quvchilar natijalari*\n\n"
            "Hali hech qanday o'quvchi natija ko'rsatmagan.",
            parse_mode="Markdown",
            reply_markup=_main_menu_keyboard(),
        )
        return

    lines = ["📊 *O'QUVCHILAR NATIJALARI*\n"]

    # Top 3 badge
    medals = ["🥇", "🥈", "🥉"]
    for i, s in enumerate(students[:20]):  # Top 20
        medal = medals[i] if i < 3 else f"{i + 1}."
        grade = (
            "A"
            if s["test_avg"] >= 80
            else "B"
            if s["test_avg"] >= 60
            else "C"
            if s["test_avg"] >= 40
            else "D"
        )
        lines.append(
            f"{medal} *{s['name']}*\n"
            f"   📝 {s['test_count']} test (o'rt: {s['test_avg']}%) {grade}\n"
            f"   ✍️ {s['essay_count']} esse (o'rt: {s['essay_avg']}/24)"
        )

    if len(students) > 20:
        lines.append(f"\n... va yana *{len(students) - 20}* o'quvchi")

    # Buttons for each student (first 8)
    buttons = []
    for s in students[:8]:
        buttons.append(
            [
                InlineKeyboardButton(
                    f"👤 {s['name'][:25]}", callback_data=f"student_result_{s['id']}"
                )
            ]
        )
    buttons.append([InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")])

    await send_reply(
        update,
        "\n".join(lines),
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def _show_student_detail(
    update: Update, context: ContextTypes.DEFAULT_TYPE, student_id: int
) -> None:
    """Show detailed results for a specific student (teacher/admin view)."""

    def _get_student_detail():
        from django.contrib.auth import get_user_model
        from django.conf import settings
        from django.db.models import Avg
        from apps.results.models import Result
        from apps.essays.models import EssaySubmission

        User = get_user_model()
        student = User.objects.filter(id=student_id, role="student").first()
        if not student:
            return None

        test_results = list(
            Result.objects.filter(student=student)
            .select_related("test")
            .order_by("-calculated_at")[:10]
        )
        essay_results = list(
            EssaySubmission.objects.filter(student=student, status="graded")
            .select_related("topic")
            .order_by("-graded_at")[:10]
        )

        all_tests = Result.objects.filter(student=student)
        all_essays = EssaySubmission.objects.filter(student=student, status="graded")

        test_avg = 0
        test_passed = 0
        test_total = all_tests.count()
        if test_total > 0:
            test_avg = round(
                float(all_tests.aggregate(avg=Avg("percentage"))["avg"] or 0), 1
            )
            test_passed = all_tests.filter(is_passed=True).count()

        essay_avg = 0
        essay_count = all_essays.count()
        if essay_count > 0:
            essay_avg = round(
                float(all_essays.aggregate(avg=Avg("total_score"))["avg"] or 0), 1
            )

        target = getattr(settings, "ESSAY_TARGET_SCALE", 75)

        return {
            "student": student,
            "test_results": test_results,
            "essay_results": essay_results,
            "test_total": test_total,
            "test_passed": test_passed,
            "test_avg": test_avg,
            "essay_count": essay_count,
            "essay_avg": essay_avg,
            "essay_target": target,
        }

    data = await _run_db(_get_student_detail)

    if not data:
        await send_reply(update, "O'quvchi topilmadi.")
        return

    s = data["student"]
    lines = [
        f"👤 *{s.get_full_name()}* natijalari\n",
        "━━━━━━━━━━━━━━━━━━━━",
    ]

    # Test results
    if data["test_results"]:
        lines.append("📝 *TEST NATIJALARI*\n")
        for r in data["test_results"]:
            icon = "✅" if r.is_passed else "❌"
            lines.append(f"{icon} *{r.test.title}* — {r.percentage}%")
        lines.append(
            f"\n📊 O'rtacha: *{data['test_avg']}%* ({data['test_passed']}/{data['test_total']} o'tilgan)"
        )
    else:
        lines.append("📝 Testlar: yo'q")

    # Essay results
    if data["essay_results"]:
        lines.append("\n✍️ *ESSE NATIJALARI*\n")
        for e in data["essay_results"]:
            topic = e.topic.title if e.topic else "?"
            score = float(e.total_score) if e.total_score else 0
            lines.append(f"• *{topic}* — {score}/24")
        lines.append(f"\n📊 O'rtacha: *{data['essay_avg']}/24*")
    else:
        lines.append("\n✍️ Esselar: yo'q")

    # Back button
    buttons = [[InlineKeyboardButton("🔙 Orqaga", callback_data="menu_results")]]

    await send_reply(
        update,
        "\n".join(lines),
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def results_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /results command — show ALL results with analysis.

    For students: own results.
    For teachers/admins: all students' results + individual student view.
    """
    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi.")
        return

    # --- Teacher/Admin: show all students ---
    if user.role in ("teacher", "admin"):
        await _show_students_results(update, context, user)
        return

    from django.conf import settings

    def _get_all_results():
        from apps.results.models import Result
        from apps.essays.models import EssaySubmission

        # Test results
        test_results = list(
            Result.objects.filter(student=user)
            .select_related("test")
            .order_by("-calculated_at")[:10]
        )

        # Essay results
        essay_results = list(
            EssaySubmission.objects.filter(student=user, status="graded")
            .select_related("topic")
            .order_by("-graded_at")[:10]
        )

        # Stats
        all_tests = Result.objects.filter(student=user)
        all_essays = EssaySubmission.objects.filter(student=user, status="graded")

        test_avg = 0
        test_passed = 0
        test_total = all_tests.count()
        if test_total > 0:
            from django.db.models import Avg

            avg_data = all_tests.aggregate(avg=Avg("percentage"))
            test_avg = round(float(avg_data["avg"] or 0), 1)
            test_passed = all_tests.filter(is_passed=True).count()

        essay_avg = 0
        essay_count = all_essays.count()
        if essay_count > 0:
            from django.db.models import Avg

            avg_data = all_essays.aggregate(avg=Avg("total_score"))
            essay_avg = round(float(avg_data["avg"] or 0), 1)

        target = getattr(settings, "ESSAY_TARGET_SCALE", 75)

        return {
            "test_results": test_results,
            "essay_results": essay_results,
            "test_total": test_total,
            "test_passed": test_passed,
            "test_avg": test_avg,
            "essay_count": essay_count,
            "essay_avg": essay_avg,
            "essay_target": target,
        }

    data = await _run_db(_get_all_results)

    has_tests = len(data["test_results"]) > 0
    has_essays = len(data["essay_results"]) > 0

    if not has_tests and not has_essays:
        await send_reply(
            update,
            "📊 *Barcha natijalar*\n\n"
            "Hali natijalar yo'q.\n\n"
            "📝 Test topshiring yoki ✍️ esse yozing!",
            parse_mode="Markdown",
            reply_markup=_main_menu_keyboard(),
        )
        return

    # --- Build message ---
    lines = ["📊 *BARCHA NATIJALAR*\n"]

    # --- Test results section ---
    if has_tests:
        lines.append("━━━━━━━━━━━━━━━━━━━━")
        lines.append("📝 *TEST NATIJALARI*\n")

        for i, r in enumerate(data["test_results"], 1):
            icon = "✅" if r.is_passed else "❌"
            lines.append(
                f"{icon} *{r.test.title}*\n"
                f"   📈 {r.percentage}%  ({r.correct_answers}/{r.total_questions})\n"
                f"   📅 {r.calculated_at.strftime('%d.%m.%Y')}"
            )

        lines.append("")
        lines.append(
            f"📊 *Test xulosasi:*\n"
            f"   Jami: *{data['test_total']}* topshirish\n"
            f"   O'tilgan: *{data['test_passed']}* ✅\n"
            f"   O'tmagan: *{data['test_total'] - data['test_passed']}* ❌\n"
            f"   O'rtacha ball: *{data['test_avg']}%*"
        )

    # --- Essay results section ---
    if has_essays:
        lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━━━")
        lines.append("✍️ *ESSE NATIJALARI*\n")

        for i, e in enumerate(data["essay_results"], 1):
            topic_name = e.topic.title if e.topic else "Mavzu yo'q"
            score = float(e.total_score) if e.total_score else 0
            converted = round(score / 24 * data["essay_target"]) if score > 0 else 0
            grade = (
                "A"
                if score >= 20
                else "B"
                if score >= 16
                else "C"
                if score >= 12
                else "D"
                if score >= 8
                else "F"
            )

            lines.append(
                f"{i}. *{topic_name}*\n"
                f"   🎯 {score}/24 ball ({grade})\n"
                f"   📐 ~{converted}/{data['essay_target']} umumiy tizimda\n"
                f"   📅 {e.graded_at.strftime('%d.%m.%Y') if e.graded_at else 'N/A'}"
            )

        lines.append("")
        lines.append(
            f"📊 *Esse xulosasi:*\n"
            f"   Jami: *{data['essay_count']}* esse baholangan\n"
            f"   O'rtacha ball: *{data['essay_avg']}/24*\n"
            f"   O'rtacha (umumiy): *{round(data['essay_avg'] / 24 * data['essay_target'])}/{data['essay_target']}*"
        )

    # --- Overall analysis ---
    if has_tests and has_essays:
        lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━━━")
        lines.append("📋 *UMUMIY TAHHLIL*\n")

        # Strength/weakness
        if data["test_avg"] >= 70 and data["essay_avg"] >= 16:
            lines.append("💪 *Kuchli tomonlaringiz:*")
            lines.append("   Testlarda va esselarda yaxshi natijalar ko'rsatmoqdasiz!")
        elif data["test_avg"] >= 70:
            lines.append("💪 *Testlar:* Yaxshi natija!")
            lines.append("⚠️ *Esselar:* Ko'proq mashq qiling.")
        elif data["essay_avg"] >= 16:
            lines.append("💪 *Esselar:* Yaxshi yozayapsiz!")
            lines.append("⚠️ *Testlar:* Ko'proq tayyorlaning.")
        else:
            lines.append("⚠️ *Tavsiya:*")
            lines.append("   Har kuni 1 ta test topshiring va 1 ta esse yozing.")

        # Conversion
        test_converted = round(data["test_avg"] / 100 * data["essay_target"])
        essay_converted = round(data["essay_avg"] / 24 * data["essay_target"])
        overall = round((test_converted + essay_converted) / 2)

        lines.append("")
        lines.append(
            f"📈 *Umumiy baho:* ~*{overall}/{data['essay_target']}*\n"
            f"   (Testlar: ~{test_converted} + Esselar: ~{essay_converted})"
        )

    text = "\n".join(lines)

    # Telegram max message length is 4096
    if len(text) > 4000:
        text = text[:3950] + "\n\n... (to'liq versiya veb-saytda)"

    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📝 Testlar", callback_data="menu_tests"),
                InlineKeyboardButton("✍️ Esselar", callback_data="menu_essays"),
            ],
            [InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")],
        ]
    )

    await send_reply(update, text, parse_mode="Markdown", reply_markup=keyboard)


# ---------------------------------------------------------------------------
# /essay_submit — submit free-form essay directly to the canonical grader
# ---------------------------------------------------------------------------


async def essay_submit_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Start the bot essay flow; /essay_submit <text> also submits directly."""
    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi.")
        return

    supplied_text = " ".join(context.args or []).strip()
    if supplied_text:
        await _submit_bot_essay(update, context, supplied_text)
        return

    context.user_data["bot_essay_state"] = "awaiting_text"
    await send_reply(
        update,
        "Esse matningizni keyingi xabarda yuboring. 50 000 belgigacha qabul qilinadi.\n"
        "Bekor qilish uchun /cancel_essay yuboring.",
    )


async def _handle_bot_essay_text(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    text = (getattr(update.message, "text", "") or "").strip()
    if not text:
        await send_reply(
            update, "Matnli esse yuboring yoki /cancel_essay bilan bekor qiling."
        )
        return
    await _submit_bot_essay(update, context, text)


async def _submit_bot_essay(
    update: Update, context: ContextTypes.DEFAULT_TYPE, essay_text: str
) -> None:
    """Submit a free-form TEXT essay through the canonical cached grader."""
    from apps.payments.models import SubscriptionUsage

    await _submit_essay_with_quota(
        update,
        context,
        essay_text,
        kind=SubscriptionUsage.Kind.TEXT_ESSAY,
    )


def _update_identity(update, text: str = "") -> str:
    """Stable per-delivery identifier for the essay idempotency key.

    ``update_id`` is the real Telegram value and is always present on a genuine
    update, so production always keys on it. The remaining branches keep a
    repeatable identity for lightweight update doubles / future transports:
    they must never fall back to ``id(update)``, because two *distinct*
    deliveries in one process could then share a key and the second essay would
    silently replay the first reservation instead of being charged.
    """
    update_id = getattr(update, "update_id", None)
    if update_id is not None:
        return str(update_id)
    message = getattr(update, "message", None)
    message_id = getattr(message, "message_id", None)
    if message_id is not None:
        return f"m{message_id}"
    query = getattr(update, "callback_query", None)
    query_id = getattr(query, "id", None)
    if query_id:
        return f"c{query_id}"
    # Last resort: the essay content itself. Distinct essays stay distinct, and
    # a redelivery of the very same essay still replays instead of double
    # charging.
    digest = hashlib.sha256(text.strip().encode("utf-8")).hexdigest()
    return f"t{digest[:24]}"


async def _submit_essay_with_quota(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    essay_text: str,
    *,
    kind: str,
    idempotency_key: str | None = None,
) -> None:
    """Persist and queue an essay, charging the commercial allowance once.

    The order mirrors the platform-wide essay pipeline: validate → reserve
    quota atomically → create the submission → start grading → commit. The
    reservation is RELEASED when no fresh grading job was delivered (duplicate
    text, provider dispatch failure), so a student is never charged for a
    submission that was not accepted, while an internal AI retry on an already
    queued submission can never be charged twice.
    """
    from apps.essays.models import EssaySubmission
    from apps.essays.services import WordCounter, start_grading
    from apps.essays.views import MAX_ESSAY_LENGTH
    from apps.payments.entitlements import (
        QuotaDenied,
        commit_usage,
        enforce_essay_quota,
        release_usage,
    )
    from apps.payments.models import SubscriptionUsage as _Usage

    kind_label = "rasmli" if kind == _Usage.Kind.IMAGE_ESSAY else "matnli"

    if len(essay_text) > MAX_ESSAY_LENGTH:
        _clear_essay_state(context)
        await send_reply(
            update, f"Esse juda uzun. Maksimal {MAX_ESSAY_LENGTH:,} belgi."
        )
        return
    if not essay_text.strip():
        await send_reply(update, "Esse matni bo'sh bo'lmasligi kerak.")
        return

    user = await _get_or_create_user_async(update)
    if not user:
        _clear_essay_state(context)
        await send_reply(update, "Hisobni aniqlab bo'lmadi. /start ni bosing.")
        return

    topic_id = context.user_data.get("bot_essay_topic_id")

    def _check_existing():
        topic = None
        if topic_id:
            from apps.essays.models import EssayTopic

            topic = EssayTopic.objects.filter(id=topic_id).first()
        return (
            EssaySubmission.objects.filter(
                student=user,
                topic=topic,
                essay_text=essay_text,
                status__in=(
                    EssaySubmission.Status.PENDING,
                    EssaySubmission.Status.GRADED,
                ),
            )
            .order_by("-id")
            .first()
        )

    existing = await _run_db(_check_existing)
    if existing:
        _clear_essay_state(context)
        label = (
            "allaqachon qabul qilingan"
            if existing.status == EssaySubmission.Status.PENDING
            else f"allaqachon baholangan: {existing.total_score}/{existing.max_score}"
        )
        await send_reply(
            update,
            f"Bu bir xil {kind_label} esse {label}. Yangi matnni tahrir "
            f"qilsangizgina yangi baho olinadi.",
            reply_markup=_result_keyboard(existing.id),
        )
        return

    # -- QuotaService check (Module 2): Free 1 essay/day limit & Starter/PRO checks --
    from apps.bot.quota import check_bot_essay_quota, record_bot_essay_consumption

    allowed, quota_msg, quota_kb = await _run_db(
        check_bot_essay_quota, user, _site_url()
    )
    if not allowed:
        _clear_essay_state(context)
        await send_reply(update, quota_msg, parse_mode="HTML", reply_markup=quota_kb)
        return

    # -- Atomic allowance reservation, before anything is persisted ---------
    # The key is derived from the Telegram update identity: Telegram delivers
    # updates at least once with a stable update_id, so a redelivered update
    # replays the existing reservation instead of charging the student twice.
    telegram_id = getattr(update.effective_user, "id", 0)
    key = idempotency_key or (
        f"bot:{kind}:{telegram_id}:{_update_identity(update, essay_text)}"
    )
    try:
        reservation = await _run_db(
            enforce_essay_quota,
            user,
            kind,
            idempotency_key=key,
            source="telegram_bot",
        )
    except QuotaDenied as exc:
        _clear_essay_state(context)
        await send_reply(update, exc.message, reply_markup=_essay_denied_keyboard())
        return

    topic_id = context.user_data.get("bot_essay_topic_id")

    def _create_and_queue():
        topic = None
        if topic_id:
            from apps.essays.models import EssayTopic

            topic = EssayTopic.objects.filter(id=topic_id).first()

        existing = (
            EssaySubmission.objects.filter(
                student=user,
                topic=topic,
                essay_text=essay_text,
                status__in=(
                    EssaySubmission.Status.PENDING,
                    EssaySubmission.Status.GRADED,
                ),
            )
            .order_by("-id")
            .first()
        )
        if existing:
            return existing, None, "existing"

        submission = EssaySubmission.objects.create(
            student=user,
            topic=topic,
            essay_text=essay_text,
            word_count=WordCounter.count(essay_text),
            status=EssaySubmission.Status.DRAFT,
            # Provenance for teacher group reporting (WEB / TELEGRAM / TMA).
            source=EssaySubmission.Source.TELEGRAM,
        )
        result = start_grading(submission, fail_status=EssaySubmission.Status.ERROR)
        return submission, result, "submitted"

    submission, result, state = await _run_db(_create_and_queue)
    _clear_essay_state(context)

    if state == "existing":
        # Nothing new was queued for grading, so the allowance is not spent.
        await _run_db(release_usage, reservation)
        label = (
            "allaqachon qabul qilingan"
            if submission.status == EssaySubmission.Status.PENDING
            else f"allaqachon baholangan: {submission.total_score}/{submission.max_score}"
        )
        await send_reply(
            update,
            f"Bu bir xil {kind_label} esse {label}. Yangi matnni tahrir "
            f"qilsangizgina yangi baho olinadi.",
            reply_markup=_result_keyboard(submission.id),
        )
        return

    if not result or not result.get("success"):
        await _run_db(release_usage, reservation)
        await send_reply(
            update,
            "Baholash navbatga qo'yilmadi: "
            f"{(result or {}).get('error', 'qayta urinib ko‘ring')}.",
        )
        return

    # The grading job was accepted: the allowance is consumed exactly once,
    # even though the AI evaluation itself is still running asynchronously.
    await _run_db(commit_usage, reservation)
    try:
        await _run_db(
            record_bot_essay_consumption,
            user,
            kind,
            key,
        )
    except Exception:
        pass

    await send_reply(
        update,
        "⏳ *Esse qabul qilindi!*\n\n"
        "Baholash boshlandi (AI tahlili fon rejimida ishlamoqda). Natija tayyor bo'lgach, shu yerga yuboriladi. 🚀",
        parse_mode="Markdown",
        reply_markup=_result_keyboard(submission.id),
    )


async def cancel_essay_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    _clear_essay_state(context)
    await send_reply(update, "Esse topshirish bekor qilindi.")


# ---------------------------------------------------------------------------
# Commercial plans, quotas and manual UZS payments (Stars removed)
# ---------------------------------------------------------------------------

#: Interactive states for the essay flows (kept in ``context.user_data``).
ESSAY_CHOICE_STATE = "awaiting_choice"
ESSAY_IMAGE_PAGES_STATE = "awaiting_image_pages"
ESSAY_OCR_CONFIRM_STATE = "awaiting_ocr_confirm"
ESSAY_OCR_EDIT_STATE = "awaiting_ocr_text"

_ESSAY_STATE_KEYS = (
    "bot_essay_state",
    "essay_pages",
    "essay_ocr_text",
    "bot_essay_topic_id",
)


def _clear_essay_state(context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Drop every key used by the essay flows. True when something was set."""
    cleared = False
    for key in _ESSAY_STATE_KEYS:
        if context.user_data.pop(key, None) is not None:
            cleared = True
    return cleared


def _site_url() -> str:
    from django.conf import settings as _settings

    return getattr(_settings, "SITE_URL", "http://localhost:8000").rstrip("/")


def _result_keyboard(submission_id: int) -> InlineKeyboardMarkup:
    """Link the student to their OWN result page or check status in bot."""
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "📊 Natijani tekshirish",
                    callback_data=f"essay_check:{submission_id}",
                ),
                InlineKeyboardButton(
                    "📄 Web'da ko'rish",
                    url=f"{_site_url()}/essays/result/{submission_id}/",
                ),
            ],
            [InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")],
        ]
    )


def _essay_denied_keyboard() -> InlineKeyboardMarkup:
    from apps.bot.quota import get_essay_denied_keyboard

    return get_essay_denied_keyboard(_site_url())


def _pages_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("➕ Yana sahifa", callback_data="cb_pages_more")],
            [
                InlineKeyboardButton(
                    "📤 Tekshirishga yuborish", callback_data="cb_pages_done"
                ),
                InlineKeyboardButton(
                    "❌ Bekor qilish", callback_data="cb_pages_cancel"
                ),
            ],
        ]
    )


def _ocr_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ Tasdiqlash", callback_data="cb_ocr_confirm")],
            [
                InlineKeyboardButton("✏️ Tahrirlash", callback_data="cb_ocr_edit"),
                InlineKeyboardButton("🔄 Qayta yuborish", callback_data="cb_ocr_retry"),
            ],
        ]
    )


def _plan_quota_line(plan) -> str:
    """Compact Uzbek summary of a plan's essay quota configuration."""

    def bucket(limit, unlimited: bool, noun: str) -> str:
        if unlimited:
            return f"{noun}: cheklanmagan"
        if limit is None:
            return f"{noun}: Pro/Premium 🔒"
        return f"{noun}: {limit}/hafta"

    return " · ".join(
        [
            bucket(
                plan.image_essay_weekly_limit, plan.is_unlimited_image_essays, "Rasmli"
            ),
            bucket(
                plan.text_essay_weekly_limit, plan.is_unlimited_text_essays, "Matnli"
            ),
        ]
    )


# ---------------------------------------------------------------------------
# /essay — pick the submission channel
# ---------------------------------------------------------------------------


async def essay_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/essay — ask how the student wants to submit the essay."""
    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi. /start ni bosing.")
        return
    _clear_essay_state(context)
    context.user_data["bot_essay_state"] = ESSAY_CHOICE_STATE
    await send_reply(
        update,
        "✍️ *Esse topshirish*\n\nEsenni qanday yuborasiz?",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("⌨️ Matn orqali", callback_data="cb_essay_text")],
                [InlineKeyboardButton("🖼 Rasm orqali", callback_data="cb_essay_image")],
                [InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")],
            ]
        ),
    )


async def _handle_essay_text_choice(update, context) -> None:
    """Switch to the text-essay flow."""
    context.user_data["bot_essay_state"] = "awaiting_text"
    await send_reply(
        update,
        "Esse matnini keyingi xabarda yuboring (50 000 belgigacha).\n"
        "Bekor qilish uchun /cancel yuboring.",
    )


async def _handle_essay_image_choice(update, context) -> None:
    """Switch to the image-essay flow (page collection)."""
    from django.conf import settings as _settings

    max_pages = int(getattr(_settings, "ESSAY_IMAGE_MAX_PAGES", 10))
    _clear_essay_state(context)
    context.user_data["bot_essay_state"] = ESSAY_IMAGE_PAGES_STATE
    context.user_data["essay_pages"] = []
    await send_reply(
        update,
        "🖼 Esse sahifalarini rasm ko'rinishida yuboring "
        f"(maksimal {max_pages} sahifa).\n\n"
        "Bir nechta sahifani ketma-ket yuborishingiz mumkin. "
        "Tugagach «Tekshirishga yuborish» tugmasini bosing.",
        reply_markup=_pages_keyboard(),
    )


# ---------------------------------------------------------------------------
# Image essays — page collection, OCR and confirmation
# ---------------------------------------------------------------------------


async def essay_image_message_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Collect essay page images while the image-essay flow is active.

    Registered in a LOWER handler group than the payment-screenshot handler, so
    when this flow is not active it returns immediately and lets that handler
    receive its own photos.
    """
    current_state = context.user_data.get("bot_essay_state")
    if current_state not in (
        ESSAY_IMAGE_PAGES_STATE,
        "awaiting_submission",
        "awaiting_text",
    ):
        return
    message = update.message
    if message is None:
        return

    if current_state in ("awaiting_submission", "awaiting_text"):
        context.user_data["bot_essay_state"] = ESSAY_IMAGE_PAGES_STATE
        context.user_data["essay_pages"] = []

    from django.conf import settings as _settings

    max_pages = int(getattr(_settings, "ESSAY_IMAGE_MAX_PAGES", 10))
    max_bytes = int(getattr(_settings, "ESSAY_IMAGE_MAX_BYTES", 10 * 1024 * 1024))

    file_id = ""
    file_size = 0
    if message.photo:
        largest = message.photo[-1]
        file_id, file_size = largest.file_id, largest.file_size or 0
    elif message.document:
        document = message.document
        if not (document.mime_type or "").lower().startswith("image/"):
            await send_reply(update, "Faqat rasm (JPEG/PNG) yuborishingiz mumkin.")
            return
        file_id, file_size = document.file_id, document.file_size or 0
    if not file_id:
        return

    if file_size and file_size > max_bytes:
        await send_reply(
            update,
            f"Rasm hajmi juda katta ({file_size // 1024} KB). "
            f"Maksimal {max_bytes // (1024 * 1024)} MB.",
            reply_markup=_pages_keyboard(),
        )
        return

    pages = context.user_data.setdefault("essay_pages", [])
    if len(pages) >= max_pages:
        await send_reply(
            update,
            f"Bitta essening maksimal sahifa soni: {max_pages}. "
            "Iltimos, «Tekshirishga yuborish» yoki «Bekor qilish»ni tanlang.",
            reply_markup=_pages_keyboard(),
        )
        return

    # One multi-page essay is ONE image-essay submission, not one per photo.
    pages.append(file_id)
    await send_reply(
        update,
        f"✅ {len(pages)} ta sahifa qabul qilindi.",
        reply_markup=_pages_keyboard(),
    )


async def _handle_pages_more(update, context) -> None:
    """Prompt for the next page without ending the flow."""
    if context.user_data.get("bot_essay_state") != ESSAY_IMAGE_PAGES_STATE:
        await send_reply(update, "Rasm yuborish bosqichi faol emas. /essay ni bosing.")
        return
    count = len(context.user_data.get("essay_pages") or [])
    await send_reply(
        update,
        f"Keyingi sahifani yuboring. Hozir: {count} ta sahifa.",
        reply_markup=_pages_keyboard(),
    )


async def _handle_pages_cancel(update, context) -> None:
    """Abandon the image-essay flow (no quota is consumed)."""
    _clear_essay_state(context)
    await send_reply(
        update,
        "Rasmli esse yuborish bekor qilindi.",
        reply_markup=_main_menu_keyboard(),
    )


async def _handle_pages_done(update, context) -> None:
    """Transcribe the collected pages, then ask the student to confirm."""
    import asyncio

    from apps.essays.ocr import (
        OCRFailed,
        OCRUnavailable,
        OCRValidationError,
        extract_text,
    )

    pages = list(context.user_data.get("essay_pages") or [])
    if not pages:
        await send_reply(
            update,
            "Avval kamida bitta sahifa rasm yuboring.",
            reply_markup=_pages_keyboard(),
        )
        return

    await send_reply(update, "🔍 Rasmlar tahlil qilinmoqda, biroz kuting...")

    # Downloads are I/O and OCR is CPU/HTTP bound, so neither blocks the loop.
    try:
        raw_pages = []
        for file_id in pages:
            telegram_file = await context.bot.get_file(file_id)
            raw_pages.append(bytes(await telegram_file.download_as_bytearray()))
        result = await asyncio.to_thread(extract_text, raw_pages)
    except OCRUnavailable as exc:
        # No OCR provider configured: never fabricate text, never charge quota.
        await send_reply(update, str(exc), reply_markup=_pages_keyboard())
        return
    except OCRValidationError as exc:
        await send_reply(
            update,
            f"Rasm qabul qilinmadi: {exc}",
            reply_markup=_pages_keyboard(),
        )
        return
    except OCRFailed as exc:
        await send_reply(
            update,
            f"{exc}\nQayta urinib ko'ring yoki esseni matn ko'rinishida yuboring (/essay).",
            reply_markup=_pages_keyboard(),
        )
        return
    except Exception:
        logger.exception(
            "Unexpected OCR failure for chat=%s",
            getattr(update.effective_chat, "id", None),
        )
        await send_reply(
            update,
            "Rasmdan matn ajratishda kutilmagan xatolik. Keyinroq urinib ko'ring.",
            reply_markup=_pages_keyboard(),
        )
        return

    preview = result.text if len(result.text) <= 1200 else result.text[:1200] + "\n…"
    warning = ""
    if result.is_probably_incomplete:
        warning = (
            "\n⚠️ Rasmdan juda kam matn aniqlandi. Iltimos, matnni tekshirib, "
            "kerak bo'lsa tahrirlang.\n"
        )
    context.user_data["essay_ocr_text"] = result.text
    context.user_data["bot_essay_state"] = ESSAY_OCR_CONFIRM_STATE
    await send_reply(
        update,
        "Rasmdan quyidagi matn aniqlandi:\n\n"
        f"{preview}\n"
        f"{warning}\n"
        "Tasdiqlasangiz, esse baholashga yuboriladi.",
        reply_markup=_ocr_confirm_keyboard(),
    )


async def _handle_ocr_confirm(update, context) -> None:
    """Grade the CONFIRMED OCR text as one image essay."""
    from apps.payments.models import SubscriptionUsage

    text = (context.user_data.get("essay_ocr_text") or "").strip()
    if not text:
        await send_reply(update, "Matn topilmadi. /essay bilan qaytadan boshlang.")
        return
    await _submit_essay_with_quota(
        update,
        context,
        text,
        kind=SubscriptionUsage.Kind.IMAGE_ESSAY,
    )


async def _handle_ocr_edit(update, context) -> None:
    """Ask for a corrected transcription before grading."""
    context.user_data["bot_essay_state"] = ESSAY_OCR_EDIT_STATE
    await send_reply(
        update,
        "Tuzatilgan esse matnini keyingi xabarda yuboring. "
        "/cancel bilan bekor qilish mumkin.",
    )


async def _handle_ocr_retry(update, context) -> None:
    """Discard the pages and start the image flow over."""
    from django.conf import settings as _settings

    max_pages = int(getattr(_settings, "ESSAY_IMAGE_MAX_PAGES", 10))
    _clear_essay_state(context)
    context.user_data["bot_essay_state"] = ESSAY_IMAGE_PAGES_STATE
    context.user_data["essay_pages"] = []
    await send_reply(
        update,
        f"🖼 Sahifalarni qaytadan yuboring (maksimal {max_pages} sahifa).",
        reply_markup=_pages_keyboard(),
    )


async def _handle_ocr_corrected_text(update, context) -> None:
    """Text state handler for a manually corrected OCR transcription."""
    from apps.payments.models import SubscriptionUsage

    text = (getattr(update.message, "text", "") or "").strip()
    if not text:
        await send_reply(
            update,
            "Matn bo'sh. Iltimos, esse matnini yuboring yoki /cancel ni bosing.",
        )
        return
    await _submit_essay_with_quota(
        update,
        context,
        text,
        kind=SubscriptionUsage.Kind.IMAGE_ESSAY,
    )


# ---------------------------------------------------------------------------
# /plans, card payments & receipt uploads
# ---------------------------------------------------------------------------


async def plans_and_payment_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Show Grand Education card details, plans and payment receipt instructions."""
    from django.conf import settings as _settings

    from apps.payments.card import UNAVAILABLE_MESSAGE, get_payment_card, notify_admin_card_missing

    card = get_payment_card()
    if card is None:
        await _run_db(notify_admin_card_missing)
        await send_reply(update, UNAVAILABLE_MESSAGE)
        return
    card_number, card_holder = card.number, card.holder
    starter_price = getattr(_settings, "PLAN_STARTER_PRICE", 0) or 7000
    pro_price = getattr(_settings, "PLAN_PRO_PRICE", 0) or 15000
    premium_price = getattr(_settings, "PLAN_PREMIUM_PRICE", 0) or 27000

    context.user_data["payment_state"] = "awaiting_screenshot"

    text = (
        f"💎 *GRAND EDUCATION TARIF VA OBUNA REJALARI*\n\n"
        f"1️⃣ 📦 *STARTER — {starter_price:,} so'm / oy*\n"
        f"• 5 ta to'liq test\n"
        f"• Haftasiga 3 ta esse tekshirish (matnli)\n"
        f"• Xatolar va zaif mavzular tahlili\n\n"


        f"2️⃣ 🔥 *PRO — {pro_price:,} so'm / oy (Tavsiya etiladi)*\n"
        f"• Haftasiga 15 ta esse (rasmli va matnli)\n"
        f"• Kunlik Mock testlar va CBT testlar\n"
        f"• 24/7 AI repetitor izohlari\n\n"
        f"3️⃣ 👑 *PREMIUM — {premium_price:,} so'm / oy*\n"
        f"• ✍️ Cheksiz esse baholash (12 mezon)\n"
        f"• 📚 Cheksiz Mock testlar va 1v1 Arena\n"
        f"• 👨‍🏫 Ustoz tekshiruvi\n\n"

        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"💳 *KARTA ORQALI TO'LOV:*\n"
        f"Karta raqami: `{card_number}`\n"
        f"Karta egasi: *{card_holder}*\n\n"
        f"📲 *TO'LOVNI FAOLLASHTIRISH:*\n"
        f"1. Quyidagi tugmalar orqali kerakli tarifni tanlang.\n"
        f"2. To'lov chekini (screenshot/kvitansiya) to'g'ridan-to'g'ri shu chatga *rasm* qilib yuboring.\n"
        f"3. Chek kelgach, 5-15 daqiqa ichida admin tekshiradi va obunangiz faollashadi!"
    )

    buttons = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"⚡️ Starter ({starter_price:,} so'm)",
                    callback_data="pay_plan_starter",
                ),
                InlineKeyboardButton(
                    f"🚀 Pro ({pro_price:,} so'm)", callback_data="pay_plan_pro"
                ),
            ],
            [
                InlineKeyboardButton(
                    f"👑 Premium ({premium_price:,} so'm)",
                    callback_data="pay_plan_premium",
                ),
            ],
            [
                InlineKeyboardButton(
                    "💳 Click / Payme orqali to'lash", url="https://grandec.uz/pricing"
                ),
                InlineKeyboardButton("📊 Mening limitlarim", callback_data="cb_limits"),
            ],
            [
                InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main"),
            ],
        ]
    )
    await send_reply(update, text, parse_mode="Markdown", reply_markup=buttons)


async def plans_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/plans — list purchasable plans with UZS card-transfer prices."""
    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi. /start ni bosing.")
        return

    def _load():
        from apps.payments.models import SubscriptionPlan

        return list(
            SubscriptionPlan.objects.filter(is_active=True, is_public=True)
            .exclude(plan_type=SubscriptionPlan.PlanType.TEACHER_SPONSORED)
            .order_by("sort_order", "price_monthly")
        )

    plans = await _run_db(_load)
    if not plans:
        await send_reply(
            update, "Hozircha tariflar mavjud emas. Keyinroq urinib ko'ring."
        )
        return

    lines = ["💎 *Grandec tariflari*", ""]
    buttons = []
    for plan in plans:
        price = int(plan.price_monthly or 0)
        lines.append(f"📦 *{plan.name}* — {price:,} so'm / {plan.duration_days} kun")
        lines.append(f"   {_plan_quota_line(plan)}")
        if price > 0:
            lines.append(
                "   💳 To'lov: karta o'tkazmasi (UZS), chekni yuboring — "
                "administrator tasdiqlaydi. Yoki GRANDEC vaucher kodini kiriting."
            )
        lines.append("")

    lines.append("To'lovni karta o'tkazmasi (UZS) yoki vaucher bilan amalga oshirishingiz mumkin.")
    buttons.insert(0, [InlineKeyboardButton("💳 Click / Payme orqali to'lash", url="https://grandec.uz/pricing")])
    buttons.append([InlineKeyboardButton("📊 Limitlarim", callback_data="cb_limits")])
    buttons.append([InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")])
    await send_reply(
        update,
        "\n".join(lines),
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def buy_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/buy [plan] — manual UZS card-transfer instructions (Stars removed)."""
    from apps.payments.models import SubscriptionPlan

    args = [a for a in (context.args or []) if a]
    if not args:
        await plans_handler(update, context)
        return

    token = args[0].strip().lower()

    def _resolve():
        queryset = SubscriptionPlan.objects.filter(is_active=True, is_public=True)
        if token.isdigit():
            return queryset.filter(id=int(token)).first()
        return queryset.filter(plan_type=token).first()

    plan = await _run_db(_resolve)
    if plan is None:
        await send_reply(update, "Reja topilmadi. /plans ni bosing.")
        return
    price = int(plan.price_monthly or 0)
    await send_reply(
        update,
        f"💳 *{plan.name}* — {price:,} so'm / {plan.duration_days} kun\n\n"
        "Karta raqami va to'lov bo'yicha ma'lumot: https://grandec.uz/pricing\n"
        "To'lovdan so'ng chek rasmini shu botga yuboring — administrator "
        "tasdiqlagach obuna faollashadi. Yoki GRANDEC-XXXX-XXXX vaucher "
        "kodini saytda kiriting.",
        parse_mode="Markdown",
    )


async def _tg_buy_callback(update, context, plan_id: int) -> None:
    """Legacy tg_buy_<id> button — Stars checkout is disabled."""
    await send_reply(
        update,
        "Telegram Stars orqali to'lov o'chirilgan. /plans dan tarifni "
        "tanlang va karta orqali to'lov qiling, yoki vaucher kiriting.",
    )


async def _send_stars_invoice(update, context, plan) -> None:
    """Defunct: Stars invoices are no longer sent."""
    await send_reply(update, "Telegram Stars orqali to'lov o'chirilgan. /plans ni bosing.")


async def pre_checkout_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Reject every Stars pre-checkout: checkout removed."""
    from apps.payments import stars

    query = update.pre_checkout_query
    if query is None:
        return
    ok, error, _order = await _run_db(
        stars.validate_pre_checkout,
        payload=query.invoice_payload,
        currency=query.currency,
        total_amount=query.total_amount,
        payer_telegram_id=getattr(getattr(query, "from_user", None), "id", None),
    )
    try:
        if ok:
            await query.answer(ok=True)
        else:
            await query.answer(
                ok=False,
                error_message=(error or "To'lovni tasdiqlab bo'lmadi.")[:200],
            )
    except Exception:
        logger.exception(
            "pre_checkout answer failed for payload=%s",
            query.invoice_payload,
        )


def _payment_summary(subscription) -> dict:
    """Read the paid subscription's plan name safely (inside the sync layer)."""
    if subscription is None:
        return {}
    plan = subscription.plan
    return {
        "plan_name": plan.name if plan else "",
        "expires_at": (
            subscription.expires_at.strftime("%d.%m.%Y")
            if subscription.expires_at
            else ""
        ),
    }


async def successful_payment_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Defunct: Stars successful_payment updates no longer activate access.

    Unregistered in ``register_handlers`` and the service layer refuses
    activation, so a (possibly forged) Stars payment can never grant a plan.
    """
    return


# ---------------------------------------------------------------------------
# /myplan, /limits, /paysupport, /cancel
# ---------------------------------------------------------------------------

_SOURCE_LABELS = {
    "override": "Admin kvota ustunligi",
    "sponsored": "Ustoz guruhi (homiylik)",
    "subscription": "To'langan obuna",
    "default": "Bepul / standart",
}


async def myplan_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/myplan — show the effective plan and entitlement card."""
    from django.utils import timezone

    from apps.payments.entitlements import get_effective_entitlement

    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi. /start ni bosing.")
        return

    def _load():
        entitlement = get_effective_entitlement(user)
        return {
            "source": entitlement.source,
            "plan_name": entitlement.plan_name,
            "is_sponsored": entitlement.is_sponsored,
            "expires_at": entitlement.expires_at,
        }

    data = await _run_db(_load)

    expires_str = "Cheksiz"
    if data["expires_at"]:
        days = max(0, (data["expires_at"] - timezone.now()).days)
        expires_str = f"{data['expires_at']:%d.%m.%Y} ({days} kun qoldi)"

    status_icon = "🎁" if data["is_sponsored"] else "💎"
    source_label = _SOURCE_LABELS.get(data["source"], data["source"])

    card = (
        f"💳 *TARIF REJASI KARTASI*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 Foydalanuvchi: *{user.get_full_name() or user.username}*\n"
        f"{status_icon} Joriy tarif: *{data['plan_name']}*\n"
        f"🔖 Manba: *{source_label}*\n"
        f"⏳ Amal qilish muddati: *{expires_str}*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    )
    if data["is_sponsored"]:
        card += (
            "🎁 *Ustoz homiyligi:* Ushbu tarif ustozingiz tomonidan taqdim etilgan.\n\n"
        )
    else:
        card += "💡 *Qo'shimcha imkoniyatlar uchun tarifni yangilashingiz mumkin.*\n\n"

    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📊 Limitlarim", callback_data="cb_limits"),
                InlineKeyboardButton("💎 Tariflar", callback_data="cb_plans"),
            ],
            [
                InlineKeyboardButton("💳 Kurs to'lovlari", callback_data="cb_tuition"),
                InlineKeyboardButton("📅 Davomat", callback_data="cb_attendance"),
            ],
            [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
        ]
    )
    await send_reply(update, card, parse_mode="Markdown", reply_markup=keyboard)


async def mytuition_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/mytuition — private tuition overview card for a student or verified parent."""
    from apps.tuition.services import (
        children_tuition_overview,
        student_tuition_overview,
    )

    if not await _require_private_chat(update):
        return

    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Hisobni aniqlab bo'lmadi. /start ni bosing.")
        return

    def _overview():
        if user.role == "parent":
            children = children_tuition_overview(user)
            return [{**child, "is_child": True} for child in children]
        if user.role == "student":
            return [{**student_tuition_overview(user, limit=8), "is_child": False}]
        return []

    rows = await _run_db(_overview)
    if not rows:
        keyboard = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("💎 Tarif rejasi", callback_data="cb_myplan")],
                [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
            ]
        )
        await send_reply(
            update,
            "💳 *KURS TO'LOVLARI*\n━━━━━━━━━━━━━━━━━━━━━━━━━\nSiz uchun ko'rish mumkin bo'lgan kurs to'lovi topilmadi.",
            parse_mode="Markdown",
            reply_markup=keyboard,
        )
        return

    lines = [
        "💳 *KURS TO'LOVLARI KARTASI*",
        "━━━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    for row in rows:
        name = row.get("student_name", "")
        if row["is_child"]:
            lines.append(f"👤 O'quvchi: *{name}*")

        paid = _format_uzs(row.get("confirmed_paid_uzs", 0))
        debt = _format_uzs(row.get("outstanding_uzs", 0))
        debt_icon = "⚠️" if (row.get("outstanding_uzs", 0) > 0) else "✅"

        lines.append(f"✅ To'langan: *{paid} so'm*")
        lines.append(f"{debt_icon} Qoldiq qarz: *{debt} so'm*")
        lines.append("─────────────────────────")

        invoices = row.get("invoices", [])
        if invoices:
            lines.append("📋 *Hisob-fakturalar:*")
            for inv in invoices[:5]:
                status_emoji = "🟢" if inv.get("status") == "paid" else "🟡"
                lines.append(
                    f"  {status_emoji} *{inv['period_label']}*: {inv['status_label']} "
                    f"(qoldiq: {_format_uzs(inv['balance_uzs'])} so'm)"
                )
        lines.append("")

    lines.append("📌 _Eslatma: Platforma tarifi va kurs to'lovi alohida to'lanadi._")

    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🧾 Dalil yuborish", callback_data="payment_proof")],
            [
                InlineKeyboardButton("💎 Platforma tarifi", callback_data="cb_myplan"),
                InlineKeyboardButton("📅 Davomat", callback_data="cb_attendance"),
            ],
            [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
        ]
    )
    await send_reply(
        update, "\n".join(lines), parse_mode="Markdown", reply_markup=keyboard
    )


async def course_payment_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """/course_payment — private own/open invoice status; parents use /mytuition."""
    from apps.tuition.models import CourseInvoice

    if not await _require_private_chat(update):
        return

    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Hisobni aniqlab bo'lmadi. /start ni bosing.")
        return
    if user.role != "student":
        await send_reply(
            update, "Bu buyruq faqat o'quvchining shaxsiy hisoblari uchun."
        )
        return

    def _load():
        return list(
            CourseInvoice.objects.filter(student_id=user.pk)
            .select_related(
                "policy",
                "course",
            )
            .order_by("-billing_period_start", "-pk")[:12]
        )

    invoices = await _run_db(_load)
    if not invoices:
        await send_reply(update, "Siz uchun kurs hisob-fakturasi mavjud emas.")
        return
    lines = ["💳 *Kurs to'lovlari*", ""]
    for invoice in invoices:
        lines.append(
            f"• {invoice.period_label}: {invoice.status_label} · "
            f"qoldiq {_format_uzs(invoice.balance_uzs)} so'm"
            + (" (to'lov tasdig'i kutilmoqda)" if invoice.awaiting_confirmation else "")
        )
    await send_reply(update, "\n".join(lines), parse_mode="Markdown")


async def payment_history_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """/payment_history — this linked user's private course-payment history."""
    try:
        from apps.tuition.models import CoursePayment
        from apps.payments.card import BOT_UNAVAILABLE_MESSAGE, get_payment_card

        if not await _require_private_chat(update):
            return

        user = await _get_or_create_user_async(update)
        if not user:
            await send_reply(update, "Hisobni aniqlab bo'lmadi. /start ni bosing.")
            return

        card = get_payment_card()
        if card is None:
            await send_reply(update, BOT_UNAVAILABLE_MESSAGE)
            return

        def _load():
            if user.role == "parent":
                from apps.accounts.models import ParentStudentLink

                child_ids = ParentStudentLink.objects.filter(
                    parent=user,
                    is_approved=True,
                    student__is_active=True,
                ).values_list("student_id", flat=True)
                return list(
                    CoursePayment.objects.filter(student_id__in=child_ids)
                    .select_related(
                        "invoice",
                        "student",
                    )
                    .order_by("-created_at")[:20]
                )
            if user.role != "student":
                return []
            return list(
                CoursePayment.objects.filter(student_id=user.pk)
                .select_related(
                    "invoice",
                )
                .order_by("-created_at")[:20]
            )

        payments = await _run_db(_load)
        if not payments:
            await send_reply(update, "To'lovlar tarixi bo'sh.")
            return
        lines = ["🧾 *Kurs to'lovlari tarixi*", ""]
        for payment in payments:
            period = (
                payment.invoice.period_label
                if payment.invoice_id
                else "Hisobga biriktirilmagan"
            )
            student_name = (
                f"{payment.student.get_full_name() or payment.student.email} · "
                if user.role == "parent"
                else ""
            )
            lines.append(
                f"• {student_name}{period}: {_format_uzs(payment.amount_uzs)} so'm · "
                f"{payment.get_status_display()}"
            )
        await send_reply(update, "\n".join(lines), parse_mode="Markdown")
    except Exception as exc:
        logger.exception("payment_history_handler error: %s", exc)
        from apps.payments.card import BOT_UNAVAILABLE_MESSAGE

        await send_reply(update, BOT_UNAVAILABLE_MESSAGE)


async def payment_proof_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """/payment_proof <invoice_id> <amount> [reference] records a private claim."""
    if not await _require_private_chat(update):
        return

    from apps.tuition.models import CourseInvoice, PaymentMethod
    from django.db import IntegrityError
    from apps.tuition import services as tuition_services

    user = await _get_or_create_user_async(update)
    if not user or user.role not in ("student", "parent"):
        await send_reply(
            update,
            "Hisobni aniqlab bo'lmadi yoki buyruq faqat o'quvchi va tasdiqlangan ota-onalar uchun.",
        )
        return
    args = [value.strip() for value in (context.args or [])]
    if len(args) < 2:
        await send_reply(
            update, "Format: /payment_proof <hisob_id> <summa> [to'lov_raqami]"
        )
        return
    try:
        invoice_id = int(args[0])
        amount = Decimal(args[1].replace(",", "."))
        reference = " ".join(args[2:])[:120]
        if amount <= 0:
            raise ValueError
    except (ValueError, InvalidOperation):
        await send_reply(update, "Hisob raqami yoki summa noto'g'ri.")
        return

    def _submit():
        from apps.accounts.models import ParentStudentLink

        student_id = user.pk
        if user.role == "parent":
            student_id = (
                ParentStudentLink.objects.filter(
                    parent=user,
                    is_approved=True,
                    student__is_active=True,
                )
                .values_list("student_id", flat=True)
                .first()
            )
            if student_id is None:
                return None, "Tasdiqlangan farzand hisobiga to'lov bog'lanmadi."
        invoice = (
            CourseInvoice.objects.filter(pk=invoice_id, student_id=student_id)
            .select_related(
                "policy",
                "student",
            )
            .first()
        )
        if invoice is None:
            return None, "Hisob-faktura topilmadi."
        try:
            payment = tuition_services.register_payment(
                student=invoice.student,
                invoice=invoice,
                amount=amount,
                method=PaymentMethod.CARD,
                reference=reference,
                submitted_by=user,
            )
        except tuition_services.TuitionError as exc:
            return None, str(exc)
        return payment, None

    try:
        payment, error = await _run_db(_submit)
    except IntegrityError:
        await send_reply(update, "Bu to'lov raqami avval yuborilgan.")
        return
    if error:
        await send_reply(update, f"To'lov dalilini qabul qilib bo'lmadi: {error}")
        return
    await send_reply(
        update,
        f"✅ {payment.pk}-raqamli to'lov da'vosi qabul qilindi, tasdiqlash kutilmoqda. "
        "Bu tasdiqlanmaguncha to'lov hisoblanmaydi.",
    )


@require_role("TEACHER")
async def weekly_report_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """/weekly_report [group_id] [history] — authorized private teacher reports."""
    if not await _require_private_chat(update):
        return

    from apps.attendance.services import teacher_groups
    from apps.weekly_reports import delivery as report_delivery
    from apps.weekly_reports.models import WeeklyGroupReport

    user = await _get_or_create_user_async(update)
    if not user or not await _run_db(_is_teacher_account, user):
        await send_reply(
            update, "Bu buyruq faqat o'qituvchilar va administratorlar uchun."
        )
        return
    args = [value.strip() for value in (context.args or [])]
    group_id = None
    if args and args[0].isdigit():
        group_id = int(args.pop(0))
    include_history = bool(args and args[0].lower() in ("history", "tarix"))
    can_view_history = is_platform_admin(user) or await _run_db(
        user.has_perm,
        "weekly_reports.view_weeklygroupreport",
    )
    include_history = include_history and can_view_history

    def _load():
        groups = teacher_groups(user)
        qs = WeeklyGroupReport.objects.filter(group__in=groups).select_related("group")
        if group_id:
            qs = qs.filter(group_id=group_id)
        if not include_history:
            qs = qs.filter(is_current=True)
        return list(qs.order_by("-period_start", "-version")[:20])

    reports = await _run_db(_load)
    if not reports:
        await send_reply(update, "Sizga tegishli haftalik hisobot topilmadi.")
        return
    lines = ["📊 *Haftalik hisobotlar*", ""]
    for report in reports:
        summary = await _run_db(report_delivery.visible_summary, report, user)
        attendance = summary.get("attendance", {})
        essays = summary.get("essays", {})
        tests = summary.get("tests", {})
        lines.append(
            f"*{report.group.name} · {report.period_label} (v{report.version})*\n"
            f"Davomat: {attendance.get('attendance_percentage', '—')}% · "
            f"Kechikdi: {attendance.get('late', 0)} · "
            f"Sababsiz yo'qlik: {attendance.get('unexcused_absences', 0)}\n"
            f"Esse: {essays.get('graded', 0)} baholangan / {essays.get('pending_ai', 0)} kutilmoqda · "
            f"Test: {tests.get('completed_attempts', 0)} yakunlangan"
        )
        finance = summary.get("finance")
        if finance:
            lines.append(
                f"Moliya jami qoldiq: {_format_uzs(finance.get('outstanding_uzs', 0))} so'm"
            )
    await send_reply(update, "\n".join(lines)[:4000], parse_mode="Markdown")


@require_role("TEACHER")
async def group_payments_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """/group_payments <group_id> — aggregate-only for explicit finance readers."""
    if not await _require_private_chat(update):
        return

    from apps.accounts.access import is_platform_admin
    from apps.tuition import services as tuition_services
    from apps.tuition.permissions import can_view_tuition
    from apps.courses.models import StudentGroup

    user = await _get_or_create_user_async(update)
    if not user or not await _run_db(_is_teacher_account, user):
        await send_reply(update, "Bu buyruq faqat vakolatli xodimlar uchun.")
        return
    if not can_view_tuition(user):
        await send_reply(
            update, "To'lovlarni ko'rish uchun alohida moliyaviy ruxsat kerak."
        )
        return
    args = [value.strip() for value in (context.args or [])]
    if len(args) != 1 or not args[0].isdigit():
        await send_reply(update, "Format: /group_payments <guruh_id>")
        return

    def _load():
        groups = StudentGroup.objects.filter(pk=int(args[0]))
        if not is_platform_admin(user):
            groups = groups.filter(teacher=user)
        group = groups.first()
        if group is None:
            return None, None
        period_start, period_end = tuition_services.month_bounds(
            tuition_services.today()
        )
        return group, tuition_services.group_finance_summary(
            group, period_start, period_end
        )

    group, summary = await _run_db(_load)
    if group is None:
        await send_reply(update, "Guruh topilmadi.")
        return
    await send_reply(
        update,
        f"💳 *{group.name} — umumiy to'lovlar*\n"
        f"To'langan: {summary.get('paid_count', 0)} · "
        f"To'lanmagan: {summary.get('unpaid_count', 0)} · "
        f"Qoldiq: {_format_uzs(summary.get('outstanding_uzs', 0))} so'm",
        parse_mode="Markdown",
    )


def _format_uzs(value) -> str:
    return f"{int(value or 0):,}".replace(",", " ")


async def limits_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/limits — server-calculated remaining allowances and cooldown."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.payments.entitlements import (
        cooldown_seconds_remaining,
        format_duration,
        get_remaining_limits,
    )

    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi. /start ni bosing.")
        return

    data = await _run_db(get_remaining_limits, user)
    cooldown = await _run_db(cooldown_seconds_remaining, user)

    def bucket_line(key: str, label: str) -> str:
        bucket = data[key]
        if bucket["unlimited"]:
            return f"• {label}: Cheklanmagan"
        if bucket["limit"] is None:
            return f"• {label}: Faqat Pro/Premium 🔒"
        return f"• {label}: {bucket['remaining']}/{bucket['limit']} qoldi"

    lines = [f"📊 *Limitlaringiz* — {data['plan_name']}", ""]
    lines.append(bucket_line("image_essay", "Rasmli esse"))
    lines.append(bucket_line("text_essay", "Matnli esse"))
    lines.append(bucket_line("test", "Testlar"))

    if cooldown > 0:
        until = timezone.localtime(timezone.now() + timedelta(seconds=cooldown))
        lines.append("")
        lines.append(
            f"⏳ Keyingi matnli esse: *{until:%H:%M}* "
            f"({format_duration(cooldown)}dan keyin)"
        )

    lines.append("")
    lines.append(
        f"🔄 Davr: {str(data['period_start'])[:10]} — {str(data['period_end'])[:10]}"
    )
    lines.append("")
    lines.append("Barcha raqamlar serverda hisoblanadi.")
    await send_reply(
        update,
        "\n".join(lines),
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("💎 Tariflar", callback_data="cb_plans")],
                [InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")],
            ]
        ),
    )


async def paysupport_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """/paysupport — payment support information."""
    from django.conf import settings as _settings

    admin_username = getattr(_settings, "PAYMENT_ADMIN_USERNAME", "")
    lines = [
        "🆘 *To'lov bo'yicha yordam*",
        "",
        "• To'lov karta o'tkazmasi (UZS) orqali amalga oshiriladi: "
                "summatni to'g'ri kiriting (referens kod bilan) va chekni yuboring.",
        "• Administrator chekni tasdiqlagach obuna faollashadi. "
        "Shuningdek GRANDEC vaucher kodidan foydalanishingiz mumkin.",
        "• To'lovlar tarixini saytdagi profil bo'limidan ko'rishingiz mumkin.",
        "• Xato yechilgan to'lov yoki obuna bo'yicha savollar uchun "
        "biz bilan bog'laning.",
    ]
    if admin_username:
        lines.append(f"👤 Administrator: @{admin_username.lstrip('@')}")
    lines.append(f"🌐 Obuna sahifasi: {_site_url()}/subscribe/")
    lines.append("")
    lines.append("Murojaatda to'lov vaqti va summasini yozib yuboring.")
    await send_reply(update, "\n".join(lines), parse_mode="Markdown")


async def cancel_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/cancel — safely abandon whatever interactive flow is in progress."""
    cleared = []
    if _clear_essay_state(context):
        cleared.append("esse yuborish")
    if context.user_data.pop("payment_state", None):
        cleared.append("to'lov")
    context.user_data.pop("selected_plan_id", None)
    context.user_data.pop("selected_plan_slug", None)
    for key, label in (
        ("awaiting_mock_code", "test kodi"),
        ("awaiting_create_group", "guruh yaratish"),
        ("awaiting_teacher_contact", "ustozni bog'lash"),
        ("awaiting_parent_code", "ota-onani bog'lash"),
        ("awaiting_newmock_keys", "yangi mock"),
    ):
        if context.user_data.pop(key, None):
            cleared.append(label)
    context.user_data.pop("newmock_subject", None)
    context.user_data.pop("newmock_rash", None)
    if context.user_data.get("auth_state"):
        _clear_auth_state(context)
        cleared.append("kirish")

    user = await _get_or_create_user_async(update)
    role = _get_user_role(user, update.effective_user.id if update.effective_user else None)
    if cleared:
        await send_reply(
            update,
            "✅ Bekor qilindi: " + ", ".join(cleared) + ".",
            reply_markup=_main_menu_keyboard(role),
        )
    else:
        await send_reply(
            update,
            "Bekor qilinadigan amal yo'q.",
            reply_markup=_main_menu_keyboard(role),
        )


# ---------------------------------------------------------------------------
# /essays
# ---------------------------------------------------------------------------


async def essays_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /essays or '✍️ Esse yozish' — show topics with inline buttons."""
    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi.")
        return

    from apps.essays.models import EssayTopic, EssaySubmission

    def _get_essay_data():
        topics = list(
            EssayTopic.objects.filter(is_active=True).order_by("-created_at")[:10]
        )
        user_subs = {
            s.topic_id: s for s in EssaySubmission.objects.filter(student=user)
        }
        return topics, user_subs

    topics, user_subs = await _run_db(_get_essay_data)

    if not topics:
        await send_reply(
            update,
            "✍️ *Esse yozish*\n\n"
            "Hozircha tizimda tayyor mavzular mavjud emas. Biroq siz erkin mavzuda esse yozishingiz mumkin:",
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "📝 Erkin mavzuda yozish", callback_data="cb_topic_select:0"
                        )
                    ],
                    [InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")],
                ]
            ),
        )
        return

    text = "✍️ *Esse yozish*\n\nMavzuni tanlang yoki erkin mavzuda yozing 👇\n\n"
    buttons = []

    for i, topic in enumerate(topics, 1):
        lock = "🔒" if topic.password else "📝"
        sub = user_subs.get(topic.id)
        if sub:
            if sub.status == "graded":
                status = (
                    f"✅ {sub.total_score}/{sub.max_score}"
                    if sub.total_score
                    else "✅ Baholangan"
                )
            else:
                status = f"⏳ {sub.get_status_display()}"
        else:
            status = "🆕 Yangi"

        text += (
            f"{i}. {lock} *{topic.title}*\n"
            f"   📏 {topic.word_limit_min}-{topic.word_limit_max} so'z · ⏱ {topic.time_limit_minutes} daqiqa\n"
            f"   📌 Holat: {status}\n\n"
        )

        buttons.append(
            [
                InlineKeyboardButton(
                    f"✍️ {topic.title[:32]}",
                    callback_data=f"cb_topic_select:{topic.id}",
                )
            ]
        )

    buttons.append(
        [
            InlineKeyboardButton(
                "📝 Erkin mavzu (Mavzusiz yozish)", callback_data="cb_topic_select:0"
            )
        ]
    )
    buttons.append([InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")])

    await send_reply(
        update,
        text,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def essay_topic_select_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, topic_id: int
) -> None:
    """Set active topic and prompt user to submit text or photo."""
    query = update.callback_query
    if query:
        try:
            await query.answer()
        except Exception:
            pass

    context.user_data["bot_essay_state"] = "awaiting_submission"
    context.user_data["bot_essay_topic_id"] = topic_id if topic_id > 0 else None

    title = "Erkin mavzu (Mavzusiz)"
    desc = ""
    limits_line = ""

    if topic_id > 0:
        from apps.essays.models import EssayTopic

        topic = await _run_db(lambda: EssayTopic.objects.filter(id=topic_id).first())
        if topic:
            title = topic.title
            if topic.description:
                desc = f"\n💬 _{topic.description}_\n"
            t_min = (
                f"⏱ {topic.time_limit_minutes} daqiqa"
                if topic.time_limit_minutes
                else ""
            )
            w_lim = f"📏 {topic.word_limit_min}-{topic.word_limit_max} so'z"
            limits_line = f"\n{t_min} · {w_lim}\n"

    text = (
        f"✍️ *Esse yozish*\n\n"
        f"📚 Mavzu: *{title}*{desc}{limits_line}\n"
        f"Endi essangizni yuborishingiz mumkin:\n"
        f"1️⃣ *Matn yuborish:* Esse matnini shu yerga yozing yoki nusxalab yuboring ⌨️\n"
        f"2️⃣ *Rasm yuborish:* Daftaringiz sahifasini rasm holatida yuboring 📸\n\n"
        f"_Jarayonni to'xtatish uchun quyidagi tugmani bosing:_"
    )

    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("❌ Bekor qilish", callback_data="cancel_essay")],
            [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
        ]
    )

    await send_reply(update, text, parse_mode="Markdown", reply_markup=keyboard)


async def essay_improve_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, submission_id: int
) -> None:
    """Improve essay via AI and return the upgraded version directly in chat."""
    query = update.callback_query
    user = await _get_or_create_user_async(update)
    if not user:
        if query:
            await query.answer("Foydalanuvchi aniqlanmadi")
        return

    if query:
        try:
            await query.answer("🪄 AI orqali takomillashtirilmoqda...")
        except Exception:
            pass

    from apps.essays.models import EssaySubmission
    from apps.essays.services import generate_improved_essay

    def _check_cached_or_consume():
        sub = EssaySubmission.objects.filter(id=submission_id, student=user).first()
        if not sub:
            return False, "Esse topilmadi."
        if sub.improved_content:
            return True, ""
        from apps.payments.ai_quota import check_and_consume_ai_quota

        return check_and_consume_ai_quota(user)

    allowed, _ = await _run_db(_check_cached_or_consume)
    if not allowed:
        msg = (
            "⚠️ *Sizning bugungi AI limitingiz tugadi!*\n\n"
            "Cheksiz AI tahlili va barcha imkoniyatlar uchun tarifingizni yangilang."
        )
        buttons = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "💳 Tarifni yangilash", callback_data="cb_plans"
                    )
                ],
                [
                    InlineKeyboardButton(
                        "🔙 Natijaga qaytish",
                        callback_data=f"essay_check:{submission_id}",
                    )
                ],
                [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
            ]
        )
        await send_reply(update, msg, parse_mode="Markdown", reply_markup=buttons)
        return

    def _improve():
        sub = EssaySubmission.objects.filter(id=submission_id, student=user).first()
        if not sub:
            return None, None, "Esse topilmadi."
        try:
            content = generate_improved_essay(sub)
            orig_text = getattr(sub, "essay_text", "") or ""
            return content, orig_text, None
        except Exception as exc:
            return None, None, str(exc)

    content, orig_text, err = await _run_db(_improve)
    if err or not content:
        msg = f"❌ Esseni qayta yozishda xatolik yuz berdi: {err or 'Noma`lum xatolik'}\n\nIltimos, qaytadan urinib ko'ring."
        buttons = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "🔙 Natijaga qaytish",
                        callback_data=f"essay_check:{submission_id}",
                    )
                ],
                [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
            ]
        )
        await send_reply(update, msg, reply_markup=buttons)
        return

    preview = content[:3200]
    orig_snippet = (orig_text or "")[:400]
    orig_section = (
        f"📝 *Asl matn (parcha):*\n_{orig_snippet}..._\n\n" if orig_snippet else ""
    )

    msg = (
        "🪄 *AI orqali qayta yozilgan variant (Oldin / Keyin):*\n\n"
        f"{orig_section}"
        f"✨ *Xatolari to'g'irlangan takomillashtirilgan namuna matn:*\n\n"
        f"{preview}\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "💡 *Repetitor maslahati:* Matnda imlo, tinish belgilari va gap bo'laklari bog'lanishidagi "
        "kamchiliklar to'g'rilandi. Fikrni dalillashda asardan iqtiboslar keltirish tavsiya etiladi."
    )
    buttons = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "👨‍🏫 Ustoz tekshiruviga yuborish",
                    callback_data=f"essay_review:{submission_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    "📄 PDF xulosani yuklab olish",
                    callback_data=f"essay_pdf:{submission_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    "🔙 Natijaga qaytish", callback_data=f"essay_check:{submission_id}"
                )
            ],
            [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
        ]
    )
    await send_reply(update, msg, parse_mode="Markdown", reply_markup=buttons)


async def essay_review_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, submission_id: int
) -> None:
    """Request teacher review for an essay submission."""
    query = update.callback_query
    user = await _get_or_create_user_async(update)
    if not user:
        if query:
            await query.answer("Foydalanuvchi aniqlanmadi")
        return

    if query:
        try:
            await query.answer()
        except Exception:
            pass

    from apps.essays.models import EssaySubmission
    from apps.essays.services import TeacherReviewService

    def _request():
        sub = EssaySubmission.objects.filter(id=submission_id, student=user).first()
        if not sub:
            return False, "Esse topilmadi."
        try:
            TeacherReviewService.request_teacher_review(
                sub, user, "Telegram bot orqali tekshirish so'rovi"
            )
            return True, None
        except Exception as exc:
            return False, str(exc)

    ok, err = await _run_db(_request)
    if not ok:
        msg = f"ℹ️ {err or 'Ustoz ko`rigini so`rashda xatolik yuz berdi.'}"
    else:
        msg = (
            "✅ *Ustoz ko'rigiga yuborildi!*\n\n"
            "Sizning essingiz o'qituvchiga tekshirish uchun taqdim etildi. "
            "O'qituvchi baholagach, xulosa shu yerga yuboriladi. 👨‍🏫"
        )

    buttons = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🔙 Natijaga qaytish", callback_data=f"essay_check:{submission_id}"
                )
            ],
            [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
        ]
    )
    await send_reply(update, msg, parse_mode="Markdown", reply_markup=buttons)


async def essay_check_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, submission_id: int
) -> None:
    """Check essay grading status and show interactive action buttons."""
    query = update.callback_query
    user = await _get_or_create_user_async(update)
    if not user:
        if query:
            await query.answer("Foydalanuvchi aniqlanmadi")
        return

    if query:
        try:
            await query.answer()
        except Exception:
            pass

    from apps.essays.models import EssaySubmission

    sub = await _run_db(
        lambda: EssaySubmission.objects.filter(id=submission_id, student=user).first()
    )
    if not sub:
        await send_reply(
            update,
            "❌ Esse topilmadi.",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")]]
            ),
        )
        return

    if sub.status in (EssaySubmission.Status.PENDING, EssaySubmission.Status.DRAFT):
        text = (
            "⏳ *Essangiz hali tekshirilmoqda...*\n\n"
            "AI tahlili fon rejimida davom etmoqda. Iltimos, birozdan so'ng qayta tekshiring:"
        )
        buttons = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "🔄 Qayta tekshirish",
                        callback_data=f"essay_check:{submission_id}",
                    )
                ],
                [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
            ]
        )
        await send_reply(update, text, parse_mode="Markdown", reply_markup=buttons)
        return

    topic_title = sub.topic.title if sub.topic else "Erkin mavzu"
    score = str(sub.total_score) if sub.total_score is not None else "-"
    max_score = str(sub.max_score) if sub.max_score else "20"
    status_line = "✅ O'tdi" if sub.is_passed else "❌ O'tmadi"

    text = (
        f"📊 *ESSE NATIJASI (BMB 20 BALLIK SHKALA)*\n\n"
        f"📚 Mavzu: *{topic_title}*\n"
        f"📝 Holat: *{sub.get_status_display()}*\n"
        f"📊 Ball: *{score}/{max_score}*\n"
    )
    if sub.converted_score is not None:
        text += f"📈 Umumiy shkalada: *{sub.converted_score}/75*\n"
    text += f"📋 Natija: {status_line}\n\n"

    from apps.essays.models import EssayCriterionScore

    crit_maxes = EssayCriterionScore.CRITERION_MAX_SCORES

    def _get_criteria():
        return (
            list(sub.criteria.order_by("criterion_id"))
            if hasattr(sub, "criteria")
            else []
        )

    criteria_qs = await _run_db(_get_criteria)
    if criteria_qs:
        text += "📋 *12 Mezon bo'yicha tahlil:*\n"
        for c in criteria_qs[:12]:
            c_max = crit_maxes.get(c.criterion_id, 2.0)
            text += f"  • {c.criterion_id}. {c.name}: *{c.score}/{c_max}*\n"
        text += "\n"

    raw_res = sub.raw_result or {}
    spelling_errors = raw_res.get("spelling_errors", [])
    if spelling_errors:
        text += f"✍️ *Topilgan imlo xatolari ({len(spelling_errors)} ta):*\n"
        for se in spelling_errors[:4]:
            text += f"  • _{se.get('word', '')}_ ➔ *{se.get('correction', '')}* ({se.get('explanation', '')})\n"
        text += "\n"

    if sub.summary:
        text += f"💬 *Xulosa:* _{sub.summary}_\n\n"

    text += "Kerakli amalni tanlang 👇"

    buttons = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🪄 AI tahririni ko'rish", callback_data=f"essay_improve:{sub.id}"
                ),
                InlineKeyboardButton(
                    "👨‍🏫 Ustoz tekshiruviga yuborish",
                    callback_data=f"essay_review:{sub.id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    "📄 Batafsil PDF xulosa", callback_data=f"essay_pdf:{sub.id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    "🌐 Web'da ko'rish", url=f"{_site_url()}/essays/result/{sub.id}/"
                ),
                InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main"),
            ],
        ]
    )
    await send_reply(update, text, parse_mode="Markdown", reply_markup=buttons)


async def essay_pdf_download_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, submission_id: int
) -> None:
    """Generate and send official PDF certificate/result document directly to Telegram chat."""
    query = update.callback_query
    user = await _get_or_create_user_async(update)
    if not user:
        if query:
            await query.answer("Foydalanuvchi aniqlanmadi")
        return

    if query:
        try:
            await query.answer("📄 PDF sertifikat tayyorlanmoqda...")
        except Exception:
            pass

    from apps.essays.models import EssaySubmission
    from apps.essays.services import generate_essay_result_pdf

    def _gen():
        sub = EssaySubmission.objects.filter(id=submission_id, student=user).first()
        if not sub:
            return None, "Esse topilmadi."
        try:
            pdf_buf = generate_essay_result_pdf(sub)
            return (sub, pdf_buf), None
        except Exception as exc:
            return None, str(exc)

    res, err = await _run_db(_gen)
    if not res:
        await send_friendly_error(
            update, f"PDF yaratishda xatolik: {err or 'Esse topilmadi'}"
        )
        return

    sub, pdf_buf = res
    topic_title = sub.topic.title if sub.topic else "Erkin mavzu"
    score_str = f"{sub.total_score or 0}/{sub.max_score or 24}"
    caption = (
        f"📄 *ESSE TAHLILI VA SERTIFIKATI*\n\n"
        f"📚 Mavzu: *{topic_title}*\n"
        f"📊 Natija: *{score_str}* (75 lik shkalada: *{sub.converted_score or 0}*)\n"
        f"🎓 Rasmiy tekshiruv hujjati ilova qilindi."
    )
    buttons = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🪄 AI orqali qayta yozish", callback_data=f"essay_improve:{sub.id}"
                ),
                InlineKeyboardButton(
                    "👨‍🏫 O'qituvchiga tekshirtirish",
                    callback_data=f"essay_review:{sub.id}",
                ),
            ],
            [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
        ]
    )

    try:
        await context.bot.send_document(
            chat_id=user.telegram_chat_id,
            document=pdf_buf,
            filename=f"esse_sertifikat_{sub.id}.pdf",
            caption=caption,
            parse_mode="Markdown",
            reply_markup=buttons,
        )
    except Exception as exc:
        logger.exception("Failed to send essay PDF document: %s", exc)
        await send_friendly_error(update, f"PDF yuborishda xatolik yuz berdi: {exc}")


async def certificates_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle /certificates — list user's earned certificates with download buttons."""
    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi.")
        return

    from apps.results.models import Certificate

    def _get_certs():
        return list(
            Certificate.objects.filter(student=user)
            .select_related("result__test", "result__course")
            .order_by("-issued_at")[:10]
        )

    certs = await _run_db(_get_certs)
    if not certs:
        await send_reply(
            update,
            "📜 *Sizda hali sertifikatlar yo'q.*\n\n"
            "Testlarni muvaffaqiyatli topshiring va platforma PDF sertifikatlariga ega bo'ling! 🎓",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "🧠 Quiz topshirish", callback_data="menu_quiz"
                        )
                    ],
                    [InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")],
                ]
            ),
        )
        return

    text = "📜 *Sizning sertifikatlaringiz:*\n\n"
    buttons = []
    for i, c in enumerate(certs, 1):
        c_title = (
            c.result.course.title
            if c.result and c.result.course
            else (c.result.test.title if c.result and c.result.test else "Kurs")
        )
        date_str = c.issued_at.strftime("%d.%m.%Y") if c.issued_at else ""
        text += (
            f"{i}. 🎓 *{c_title}*\n"
            f"   📋 Sertifikat: `{c.certificate_number}`\n"
            f"   📅 Berilgan: {date_str}\n\n"
        )
        buttons.append(
            [
                InlineKeyboardButton(
                    f"📥 Yuklab olish ({c.certificate_number})",
                    callback_data=f"cert_dl:{c.id}",
                )
            ]
        )

    buttons.append([InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")])
    await send_reply(
        update, text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons)
    )


async def certificate_download_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, cert_id: int
) -> None:
    """Send certificate PDF document directly to Telegram chat."""
    query = update.callback_query
    user = await _get_or_create_user_async(update)
    if not user:
        if query:
            await query.answer("Foydalanuvchi aniqlanmadi")
        return

    if query:
        try:
            await query.answer("Sertifikat yuborilmoqda...")
        except Exception:
            pass

    from apps.results.models import Certificate
    from apps.certificates.services.generation import generate_certificate
    from apps.certificates.services.rash import rash_certificate_current

    def _get_cert_path():
        cert = Certificate.objects.filter(id=cert_id, student=user).first()
        if not cert:
            return None, None
        if cert.rash_revision_id and (getattr(update.effective_chat, "type", None) != "private" or not rash_certificate_current(cert)):
            return None, None
        if not cert.file and cert.result:
            try:
                generate_certificate(cert.result)
                cert.refresh_from_db()
            except Exception:
                pass
        if cert.file:
            return cert.file.path, cert.certificate_number
        return None, None

    cert_path, cert_num = await _run_db(_get_cert_path)
    if not cert_path or not update.effective_chat:
        await send_reply(update, "❌ Sertifikat fayli topilmadi.")
        return

    try:
        import os

        with open(cert_path, "rb") as doc_f:
            await context.bot.send_document(
                chat_id=update.effective_chat.id,
                document=doc_f,
                filename=os.path.basename(cert_path) or f"Sertifikat_{cert_num}.pdf",
                caption=f"📜 Sertifikat: *{cert_num}*",
                parse_mode="Markdown",
            )
    except Exception as exc:
        logger.exception("Sertifikat yuborishda xatolik: %s", exc)
        await send_reply(update, f"PDF yuborishda xatolik yuz berdi: {exc}")


async def myattendance_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle /myattendance — display student attendance overview card."""
    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi.")
        return

    from apps.attendance.models import AttendanceRecord
    from django.db.models import Count, Q

    def _get_attendance():
        counts = AttendanceRecord.objects.filter(student=user).aggregate(
            present=Count("id", filter=Q(status=AttendanceRecord.Status.PRESENT)),
            late=Count("id", filter=Q(status=AttendanceRecord.Status.LATE)),
            absent=Count("id", filter=Q(status=AttendanceRecord.Status.ABSENT)),
            excused=Count("id", filter=Q(status=AttendanceRecord.Status.EXCUSED)),
        )
        total = (
            (counts.get("present") or 0)
            + (counts.get("late") or 0)
            + (counts.get("absent") or 0)
            + (counts.get("excused") or 0)
        )
        present_effective = (counts.get("present") or 0) + (counts.get("late") or 0)
        pct = round(present_effective / total * 100, 1) if total > 0 else 100.0
        return counts, total, pct

    counts, total, pct = await _run_db(_get_attendance)

    status_emoji = "🟢" if pct >= 80 else ("🟡" if pct >= 60 else "🔴")

    card = (
        f"📅 *DAVOMAT KARTASI*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 O'quvchi: *{user.get_full_name()}*\n"
        f"📈 Umumiy ko'rsatkich: {status_emoji} *{pct}%*\n"
        f"🔢 Jami qayd etilgan darslar: *{total} ta*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"✅ Kelgan: *{counts.get('present') or 0} ta*\n"
        f"⏰ Kechikkan: *{counts.get('late') or 0} ta*\n"
        f"📄 Sababli: *{counts.get('excused') or 0} ta*\n"
        f"❌ Kelmagan: *{counts.get('absent') or 0} ta*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━"
    )

    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("💳 Kurs to'lovlari", callback_data="cb_tuition")],
            [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
        ]
    )
    await send_reply(update, card, parse_mode="Markdown", reply_markup=keyboard)


# ---------------------------------------------------------------------------
# Arena 1v1 Bot Duel Handlers
# ---------------------------------------------------------------------------


async def arena_bot_start_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Start an interactive 1v1 Arena duel against AI bot in Telegram chat."""
    query = update.callback_query
    user = await _get_or_create_user_async(update)
    if not user:
        if query:
            await query.answer("Foydalanuvchi aniqlanmadi")
        return

    if query:
        try:
            await query.answer("⚔️ Duel tayyorlanmoqda...")
        except Exception:
            pass

    from apps.arena import services
    from apps.arena.models import ArenaQuestion

    def _setup():
        room = services.create_bot_room(user)
        question = ArenaQuestion.objects.filter(room=room, position=0).first() if room else None
        return room, question

    room, q0 = await _run_db(_setup)
    if not room or not q0:
        await send_reply(update, "Bot bilan duel hozir mavjud emas.")
        return

    context.user_data["arena_duel"] = {
        "room_code": room.room_code,
        "current_idx": 0,
        "player_score": 0,
        "bot_score": 0,
        "player_correct": 0,
        "bot_correct": 0,
    }

    await _show_arena_question(
        update, context, room.room_code, q0, 0, room.total_questions
    )


async def _show_arena_question(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    room_code: str,
    q,
    idx: int,
    total: int,
) -> None:
    opt_a = getattr(q, "option_a", getattr(q, "choice_a", ""))
    opt_b = getattr(q, "option_b", getattr(q, "choice_b", ""))
    opt_c = getattr(q, "option_c", getattr(q, "choice_c", ""))
    opt_d = getattr(q, "option_d", getattr(q, "choice_d", ""))

    text = (
        f"⚔️ *ARENA DUEL — {idx + 1}/{total}-savol*\n"
        f"👤 Siz VS 🤖 Arena Bot\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"❓ *{q.question_text}*\n\n"
        f"A) {opt_a}\n"
        f"B) {opt_b}\n"
        f"C) {opt_c}\n"
        f"D) {opt_d}\n"
    )
    buttons = [
        [
            InlineKeyboardButton("A", callback_data=f"ar_ans:{room_code}:{idx}:a"),
            InlineKeyboardButton("B", callback_data=f"ar_ans:{room_code}:{idx}:b"),
        ],
        [
            InlineKeyboardButton("C", callback_data=f"ar_ans:{room_code}:{idx}:c"),
            InlineKeyboardButton("D", callback_data=f"ar_ans:{room_code}:{idx}:d"),
        ],
        [InlineKeyboardButton("❌ Duelni tark etish", callback_data="menu_arena")],
    ]
    await send_reply(
        update, text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons)
    )


async def arena_answer_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    room_code: str,
    idx: int,
    choice: str,
) -> None:
    query = update.callback_query
    user = await _get_or_create_user_async(update)
    if not user:
        if query:
            await query.answer("Foydalanuvchi aniqlanmadi")
        return

    if query:
        try:
            await query.answer()
        except Exception:
            pass

    from apps.arena import services
    from apps.arena.models import ArenaRoom, ArenaQuestion

    def _process():
        room = ArenaRoom.objects.filter(room_code=room_code).first()
        if not room:
            return None
        q = ArenaQuestion.objects.filter(room=room, position=idx).first()
        if not q:
            return None

        player_res = (
            services.submit_answer(room, user.id, choice, idx, time_seconds=3.0) or {}
        )
        bot_user_id = room.player2_id
        bot_dec = services.bot_decide_answer(room, idx, bot_user_id)
        bot_res = (
            services.submit_answer(
                room,
                bot_user_id,
                bot_dec["answer"],
                idx,
                time_seconds=bot_dec.get("delay", 3.0),
            )
            or {}
        )

        return {
            "room": room,
            "q": q,
            "player_ok": player_res.get("is_correct", False),
            "player_pts": player_res.get("points", 0),
            "bot_ok": bot_res.get("is_correct", False),
            "bot_pts": bot_res.get("points", 0),
            "correct_ans": q.correct_answer.upper(),
        }

    res = await _run_db(_process)
    if not res:
        await send_reply(update, "Xatolik yuz berdi.")
        return

    duel_state = context.user_data.get("arena_duel", {})
    duel_state["player_score"] = duel_state.get("player_score", 0) + res["player_pts"]
    duel_state["bot_score"] = duel_state.get("bot_score", 0) + res["bot_pts"]
    if res["player_ok"]:
        duel_state["player_correct"] = duel_state.get("player_correct", 0) + 1
    if res["bot_ok"]:
        duel_state["bot_correct"] = duel_state.get("bot_correct", 0) + 1

    room = res["room"]
    next_idx = idx + 1
    total = room.total_questions

    p_icon = "✅" if res["player_ok"] else "❌"
    b_icon = "✅" if res["bot_ok"] else "❌"

    round_text = (
        f"🎯 *{idx + 1}-savol yakunlandi:*\n"
        f"To'g'ri javob: *{res['correct_ans']}*\n\n"
        f"👤 Siz: {p_icon} (+{res['player_pts']} ball)\n"
        f"🤖 Bot: {b_icon} (+{res['bot_pts']} ball)\n\n"
        f"📊 *Hisob:* Siz: *{duel_state['player_score']}* | Bot: *{duel_state['bot_score']}*"
    )

    if next_idx < total:
        buttons = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "➡️ Keyingi savol",
                        callback_data=f"ar_next:{room_code}:{next_idx}",
                    )
                ],
            ]
        )
    else:
        buttons = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "🏁 Duelni yakunlash", callback_data=f"ar_finish:{room_code}"
                    )
                ],
            ]
        )

    await send_reply(update, round_text, parse_mode="Markdown", reply_markup=buttons)


async def arena_next_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    room_code: str,
    next_idx: int,
) -> None:
    query = update.callback_query
    if query:
        try:
            await query.answer()
        except Exception:
            pass

    from apps.arena.models import ArenaRoom, ArenaQuestion

    def _get_q():
        room = ArenaRoom.objects.filter(room_code=room_code).first()
        if not room:
            return None, None
        q = ArenaQuestion.objects.filter(room=room, position=next_idx).first()
        return room, q

    room, q = await _run_db(_get_q)
    if not room or not q:
        await send_reply(update, "Savol topilmadi.")
        return
    await _show_arena_question(
        update, context, room_code, q, next_idx, room.total_questions
    )


async def arena_finish_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    room_code: str,
) -> None:
    query = update.callback_query
    user = await _get_or_create_user_async(update)
    if not user:
        if query:
            await query.answer("Foydalanuvchi aniqlanmadi")
        return

    if query:
        try:
            await query.answer()
        except Exception:
            pass

    from apps.arena import services
    from apps.arena.models import ArenaRoom, ArenaProfile

    def _finish():
        room = ArenaRoom.objects.filter(room_code=room_code).first()
        if not room:
            return None
        profile_before = services.get_or_create_profile(user)
        old_rating = profile_before.rating
        services.finish_duel(room_code)
        profile_after = ArenaProfile.objects.get(user=user)
        new_rating = profile_after.rating
        return {
            "room": room,
            "old_rating": old_rating,
            "new_rating": new_rating,
            "streak": profile_after.current_win_streak,
        }

    res = await _run_db(_finish)
    duel_state = context.user_data.pop("arena_duel", {})
    p_score = duel_state.get("player_score", 0)
    b_score = duel_state.get("bot_score", 0)
    p_corr = duel_state.get("player_correct", 0)

    if res:
        diff = res["new_rating"] - res["old_rating"]
        diff_str = f"+{diff}" if diff >= 0 else str(diff)
        rating_line = f"🎯 ELO reyting: *{res['old_rating']} ➔ {res['new_rating']}* ({diff_str})\n"
        streak_line = f"🔥 Streak: *{res['streak']}*\n"
    else:
        rating_line = ""
        streak_line = ""

    if p_score > b_score:
        outcome = "🏆 *G'ALABA! Qoyilmaqom bellashuv!* 🎉"
    elif p_score == b_score:
        outcome = "🤝 *DURANG! Kuchlar teng keldi!*"
    else:
        outcome = "😔 *MAG'LUBIYAT! Keyingi safar albatta g'alaba qozonasiz!*"

    text = (
        f"🏁 *ARENA DUEL YAKUNLANDI!*\n\n"
        f"{outcome}\n\n"
        f"👤 Siz: *{p_score} ball* ({p_corr}/5)\n"
        f"🤖 Bot: *{b_score} ball*\n\n"
        f"{rating_line}"
        f"{streak_line}"
    )
    buttons = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("⚔️ Yangi duel", callback_data="arena_bot_start")],
            [InlineKeyboardButton("🏆 ELO Reyting", callback_data="arena_lb")],
            [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
        ]
    )
    await send_reply(update, text, parse_mode="Markdown", reply_markup=buttons)


async def arena_invite_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Create a 1v1 Arena custom room and provide instant Telegram share invite link."""
    query = update.callback_query
    if query:
        try:
            await query.answer("⚔️ Xona yaratilmoqda...")
        except Exception:
            pass

    user = await _get_or_create_user_async(update)
    if not user:
        await send_friendly_error(
            update, "Foydalanuvchi ma'lumotlarini aniqlab bo'lmadi."
        )
        return

    from urllib.parse import quote_plus
    from django.conf import settings as _settings
    from apps.arena import services

    site_url = getattr(_settings, "SITE_URL", "https://grandec.uz").rstrip("/")

    try:
        room = await _run_db(services.create_custom_room, user)
    except Exception as exc:
        logger.exception("Failed to create custom arena room: %s", exc)
        await send_friendly_error(
            update, "Xona yaratishda xatolik yuz berdi.", retry_callback="arena_create"
        )
        return

    share_text = f"⚔️ Men bilan GRAND EDUCATION Quiz Arenada 1v1 bellashishga tayyormisan? Xona kodi: {room.room_code}"
    share_url = f"https://t.me/share/url?url={site_url}/arena/{room.room_code}/&text={quote_plus(share_text)}"

    msg_text = (
        f"⚔️ *DUEL XONASI YARATILDI!*\n\n"
        f"🔑 *Xona kodi:* `{room.room_code}`\n\n"
        f"Do'stingizni jangga chorlash uchun quyidagi tugmani bosing va unga taklif yuboring:\n\n"
        f"Do'stingiz ushbu havola orqali yoki botda `/arena_join {room.room_code}` buyrug'i bilan xonaga ulanishi mumkin."
    )
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "📲 Do'stni Telegram orqali chorlash", url=share_url
                )
            ],
            [
                InlineKeyboardButton(
                    "⚔️ Xonaga kirish (Web Arena)",
                    url=f"{site_url}/arena/{room.room_code}/",
                )
            ],
            [InlineKeyboardButton("🔙 Arenaga qaytish", callback_data="menu_arena")],
        ]
    )

    if query and query.message:
        try:
            await query.edit_message_text(
                msg_text, parse_mode="Markdown", reply_markup=keyboard
            )
            return
        except Exception:
            pass
    await send_reply(update, msg_text, parse_mode="Markdown", reply_markup=keyboard)


# ---------------------------------------------------------------------------
# Inline keyboard callback handlers
# ---------------------------------------------------------------------------


async def _dispatch_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE, handler
) -> None:
    """Dispatch to a handler that uses send_reply — safe from both message and callback.

    The handler must use send_reply() instead of update.message.reply_text().
    """
    await handler(update, context)


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle inline keyboard callback queries with robust error & timeout catching."""
    query = update.callback_query
    if query:
        try:
            await query.answer()
        except Exception:
            pass

    data = query.data if query else ""

    user = await _get_or_create_user_async(update)
    if user and getattr(user, "is_banned", False):
        if query:
            try:
                await query.answer(
                    "🚫 Hisobingiz bloklangan! Savollar bo'yicha: @grandec_admin",
                    show_alert=True,
                )
            except Exception:
                pass
        return

    try:
        if data == "menu_main":
            # Leaving the code-entry screen must not treat the next message as a code.
            context.user_data.pop("awaiting_mock_code", None)
            # Same for the /newmock wizard (subject chosen, waiting for answer keys).
            context.user_data.pop("awaiting_newmock_keys", None)
            context.user_data.pop("newmock_subject", None)
            context.user_data.pop("newmock_rash", None)
            user = await _get_or_create_user_async(update)
            role = _get_user_role(
                user, update.effective_user.id if update.effective_user else None
            )
            if role == "admin":
                title = "👑 *GRAND EDUCATION* — Administrator boshqaruv paneli\n\nQuyidagi bo'limlardan foydalaning 👇"
            elif role == "teacher":
                title = "👨‍🏫 *GRAND EDUCATION* — O'qituvchi boshqaruv paneli\n\nQuyidagi bo'limlardan foydalaning 👇"
            else:
                title = "🎓 *Ona Tili & Adabiyot* — Bosh menyu\n\nQuyidagi tugmalardan foydalaning 👇"
            await query.edit_message_text(
                title,
                parse_mode="Markdown",
                reply_markup=_main_menu_keyboard(role),
            )
        elif data == "menu_student_more":
            await query.edit_message_text(
                "✨ Qo'shimcha imkoniyatlar\n\nKerakli bo'limni tanlang.",
                reply_markup=_student_more_keyboard(),
            )
        elif data == "menu_classrooms":
            await sinfxonalarim_handler(update, context)
        elif data == "menu_join_group":
            context.user_data["awaiting_group_invite"] = True
            await send_reply(
                update,
                "🔑 <b>Guruhga qo'shilish</b>\n\n"
                "Iltimos, ustozingiz bergan taklif kodini (masalan: <code>GR-1234</code>) "
                "yoki to'liq taklif havolasini ushbu chatga xabar qilib yuboring:",
                parse_mode="HTML",
            )
        elif data == "role_select_student":
            await role_select_student_callback(update, context)
        elif data == "role_select_teacher":
            await role_select_teacher_callback(update, context)
        elif data.startswith("adm_appr_tchr_"):
            target_id = _safe_callback_int(data, prefix="adm_appr_tchr_")
            if target_id is not None:
                await admin_approve_teacher_callback(update, context, target_id)
            else:
                await query.answer("Noto'g'ri so'rov.", show_alert=True)
        elif data.startswith("adm_rej_tchr_"):
            target_id = _safe_callback_int(data, prefix="adm_rej_tchr_")
            if target_id is not None:
                await admin_reject_teacher_callback(update, context, target_id)
            else:
                await query.answer("Noto'g'ri so'rov.", show_alert=True)
        elif data.startswith("publish_feedback_"):
            fb_id = _safe_callback_int(data, prefix="publish_feedback_")
            if fb_id is not None:
                await admin_publish_feedback_callback(update, context, fb_id)
            else:
                await query.answer("Noto'g'ri so'rov.", show_alert=True)
        elif data.startswith("reject_feedback_"):
            fb_id = _safe_callback_int(data, prefix="reject_feedback_")
            if fb_id is not None:
                await admin_reject_feedback_callback(update, context, fb_id)
            else:
                await query.answer("Noto'g'ri so'rov.", show_alert=True)
        elif data in ("menu_admin", "adm_main"):
            if query.message:
                await query.message.reply_text(
                    "👑 Admin boshqaruv paneli:",
                    reply_markup=_persistent_menu_keyboard("admin"),
                )
            await admin_panel_handler(update, context)
        elif data == "adm_pending_receipts":
            await admin_pending_receipts_handler(update, context)
        elif data == "adm_stats":
            await admin_stats_handler(update, context)
        elif data == "adm_pending_teachers":
            await admin_pending_teachers_handler(update, context)
        elif data == "adm_settings":
            await admin_settings_handler(update, context)
        elif data == "adm_switch_student":
            user = await _get_or_create_user_async(update)
            role = _get_user_role(
                user, update.effective_user.id if update.effective_user else None
            )
            if role != "admin":
                await query.answer(
                    "⛔️ Bu buyruq faqat administratorlar uchun!", show_alert=True
                )
                return
            if query.message:
                await query.message.reply_text(
                    "🎓 O'quvchi rejimi ko'rinishi faollashtirildi 👇",
                    reply_markup=_persistent_menu_keyboard("student", is_admin=True),
                )
                await query.message.reply_text(
                    "🎓 *Ona Tili & Adabiyot* — O'quvchi boshqaruv paneli:",
                    parse_mode="Markdown",
                    reply_markup=_student_main_menu_keyboard(is_admin=True),
                )
        elif data == "adm_switch_teacher":
            user = await _get_or_create_user_async(update)
            role = _get_user_role(
                user, update.effective_user.id if update.effective_user else None
            )
            if role != "admin":
                await query.answer(
                    "⛔️ Bu buyruq faqat administratorlar uchun!", show_alert=True
                )
                return
            if query.message:
                await query.message.reply_text(
                    "👨‍🏫 O'qituvchi rejimi ko'rinishi faollashtirildi 👇",
                    reply_markup=_persistent_menu_keyboard("teacher", is_admin=True),
                )
                await query.message.reply_text(
                    "👨‍🏫 *GRAND EDUCATION* — O'qituvchi boshqaruv paneli:",
                    parse_mode="Markdown",
                    reply_markup=_teacher_main_menu_keyboard(is_admin=True),
                )
        elif data == "menu_teacher_newmock":
            await newmock_handler(update, context)
        elif data.startswith("nm_subj_"):
            # /newmock wizard step 1: subject chooser (5 subjects)
            await newmock_subject_callback(update, context, data[len("nm_subj_"):])
        elif data.startswith("nm_mode_"):
            # /newmock wizard step 2: RASH (enable_rash=True) vs plain mock for RASH subjects
            _nm_subject, _, _nm_mode = data[len("nm_mode_"):].partition("_")
            await newmock_mode_callback(
                update, context, _nm_subject, _nm_mode or "plain"
            )
        elif data == "menu_omr_scan":
            await omr_scan_prompt_handler(update, context)
        elif data == "menu_web_cabinet":
            await web_cabinet_handler(update, context)
        elif data == "menu_teacher_excel":
            await teacher_excel_report_handler(update, context)
        elif data == "menu_teacher_attendance":
            await attendance_handler(update, context)
        elif data == "menu_teacher_reports":
            await group_report_handler(update, context)
        elif data == "menu_teacher_profile":
            await teacher_profile_handler(update, context)
        elif data.startswith("texcel_"):
            group_id = _safe_callback_int(data, prefix="texcel_")
            if group_id is not None:
                await teacher_group_excel_callback(update, context, group_id)
        elif data.startswith("tpdf_"):
            group_id = _safe_callback_int(data, prefix="tpdf_")
            if group_id is not None:
                await teacher_group_pdf_callback(update, context, group_id)
        elif data == "menu_mock_join":
            context.user_data["awaiting_mock_code"] = True
            text = (
                "📝 *MILLIY SERTIFIKAT MOCK TESTGA ULANISH*\n\n"
                "Ustozingiz bergan Mock kodini botga yuboring:\n"
                "Masalan: `#MOCK-401` yoki `MOCK-401`\n\n"
                "Kodni yuboring yoki /cancel orqali bekor qiling."
            )
            buttons = InlineKeyboardMarkup(
                [[InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")]]
            )
            await query.edit_message_text(
                text, parse_mode="Markdown", reply_markup=buttons
            )
        elif data == "menu_homework":
            from apps.notifications.bot.homework_commands import (
                render_homework_list,
                verified_user_for_telegram,
            )
            tg_user = update.effective_user
            user = await _run_db(verified_user_for_telegram, tg_user.id) if tg_user else None
            if not user:
                await query.edit_message_text(
                    "Avval /start orqali hisobingizni tasdiqlang.",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")]
                    ]),
                )
                return
            text, _btns = await _run_db(render_homework_list, user)
            from django.conf import settings as _settings
            site_url = getattr(_settings, "SITE_URL", "https://grandec.uz").rstrip("/")
            app_url = f"{site_url}/tma/?tab=homework"
            rows = [
                [
                    InlineKeyboardButton("📱 Mini App orqali ochish", web_app=WebAppInfo(url=app_url)),
                    InlineKeyboardButton("🌐 Vebda ochish", url=app_url),
                ],
                [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
            ]
            await query.edit_message_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(rows))
        elif data in ("menu_tests", "menu_quiz"):
            # One canonical chat test flow; the legacy quiz listed tests
            # without the visibility/entitlement policy.
            from apps.notifications.bot.chat_test import show_subjects

            await show_subjects(update, context)
        elif data in ("menu_certs", "menu_certificates", "cb_certs"):
            await _dispatch_handler(update, context, certificates_handler)
        elif data in ("menu_myplan", "cb_myplan"):
            await _dispatch_handler(update, context, myplan_handler)
        elif data in ("menu_mytuition", "cb_mytuition", "cb_tuition"):
            await _dispatch_handler(update, context, mytuition_handler)
        elif data in ("menu_attendance", "cb_attendance"):
            await _dispatch_handler(update, context, myattendance_handler)
        elif data in ("menu_tournament", "cb_tournament"):
            await _dispatch_handler(update, context, tournament_handler)
        elif data in ("menu_parents", "cb_parents"):
            await _dispatch_handler(update, context, parent_start_handler)
        elif data.startswith("cb_topic_select:"):
            topic_id = int(data.split(":")[1])
            await essay_topic_select_callback(update, context, topic_id)
        elif data.startswith("essay_topic:"):
            topic_id = int(data.split(":")[1])
            await essay_topic_select_callback(update, context, topic_id)
        elif data.startswith("essay_improve:"):
            sub_id = int(data.split(":")[1])
            await essay_improve_callback(update, context, sub_id)
        elif data.startswith("essay_review:"):
            sub_id = int(data.split(":")[1])
            await essay_review_callback(update, context, sub_id)
        elif data.startswith("essay_check:"):
            sub_id = int(data.split(":")[1])
            await essay_check_callback(update, context, sub_id)
        elif data.startswith("essay_pdf:"):
            sub_id = int(data.split(":")[1])
            await essay_pdf_download_callback(update, context, sub_id)
        elif data == "arena_invite":
            await arena_invite_callback(update, context)
        elif data.startswith("cert_dl:"):
            cert_id = int(data.split(":")[1])
            await certificate_download_callback(update, context, cert_id)
        elif data == "menu_results":
            await _dispatch_handler(update, context, results_handler)
        elif data == "menu_profile":
            await _dispatch_handler(update, context, profile_handler)
        elif data == "menu_essays":
            await _dispatch_handler(update, context, essays_handler)
        elif data == "menu_leaderboard":
            await _dispatch_handler(update, context, leaderboard_handler)
        elif data == "menu_streak":
            await _dispatch_handler(update, context, streak_handler)
        elif data == "menu_daily":
            await _dispatch_handler(update, context, daily_handler)
        elif data == "menu_arena":
            await _dispatch_handler(update, context, arena_handler)
        elif data == "menu_premium":
            await _dispatch_handler(update, context, premium_handler)
        elif data == "cb_plans":
            await _dispatch_handler(update, context, plans_and_payment_handler)
        elif data in (
            "cb_plan_starter",
            "cb_plan_pro",
            "pay_plan_starter",
            "pay_plan_pro",
            "pay_plan_premium",
        ):
            if data in ("cb_plan_starter", "pay_plan_starter"):
                selected_slug = "starter"
                plan_name = "Starter"
            elif data == "pay_plan_pro":
                selected_slug = "pro"
                plan_name = "Pro"
            else:
                selected_slug = "premium"
                plan_name = "Premium"

            context.user_data["selected_plan_slug"] = selected_slug
            context.user_data["payment_state"] = "awaiting_screenshot"
            from django.conf import settings as _settings

            from apps.payments.card import UNAVAILABLE_MESSAGE, get_payment_card, notify_admin_card_missing

            card = get_payment_card()
            if card is None:
                await _run_db(notify_admin_card_missing)
                await query.edit_message_text(UNAVAILABLE_MESSAGE)
                return
            card_number, card_holder = card.number, card.holder
            defaults = {"starter": 7000, "pro": 15000, "premium": 27000}
            price = (
                getattr(_settings, f"PLAN_{selected_slug.upper()}_PRICE", 0)
                or defaults[selected_slug]
            )
            text = (
                f"💳 To'lov uchun karta: `{card_number}`\n"
                f"👤 Egasi: {card_holder}\n"
                f"💎 Tarif: {plan_name}\n"
                f"💰 To'lov summasi: {price:,} so'm\n\n"
                f"To'lovni amalga oshirgach, chek skrinshotini ushbu chatga rasm qilib yuboring."
            )
            buttons = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "🔙 Boshqa tarif tanlash", callback_data="cb_plans"
                        )
                    ]
                ]
            )
            await query.edit_message_text(
                text, parse_mode="Markdown", reply_markup=buttons
            )
        elif data == "cb_limits":
            await _dispatch_handler(update, context, limits_handler)
        elif data == "cb_essay_text":
            await _handle_essay_text_choice(update, context)
        elif data == "cb_essay_image":
            await _handle_essay_image_choice(update, context)
        elif data == "cb_pages_more":
            await _handle_pages_more(update, context)
        elif data == "cb_pages_done":
            await _handle_pages_done(update, context)
        elif data == "cb_pages_cancel":
            await _handle_pages_cancel(update, context)
        elif data == "cb_ocr_confirm":
            await _handle_ocr_confirm(update, context)
        elif data == "cb_ocr_edit":
            await _handle_ocr_edit(update, context)
        elif data == "cb_ocr_retry":
            await _handle_ocr_retry(update, context)
        elif data.startswith("tg_buy_"):
            plan_id = _safe_callback_int(data, prefix="tg_buy_")
            if plan_id is not None:
                await _tg_buy_callback(update, context, plan_id)
        elif data.startswith("buy_plan_"):
            plan_id = _safe_callback_int(data, prefix="buy_plan_")
            if plan_id is not None:
                await buy_plan_callback(update, context, plan_id)
        elif data.startswith("approve_payment_"):
            payment_id = _safe_callback_int(data, prefix="approve_payment_")
            if payment_id is not None:
                await approve_payment_callback(update, context, payment_id)
        elif data.startswith("reject_payment_"):
            payment_id = _safe_callback_int(data, prefix="reject_payment_")
            if payment_id is not None:
                await reject_payment_callback(update, context, payment_id)
        elif data.startswith("adm_rec_appr_") or data.startswith("approve_receipt_"):
            prefix = "approve_receipt_" if data.startswith("approve_receipt_") else "adm_rec_appr_"
            receipt_id = _safe_callback_int(data, prefix=prefix)
            if receipt_id is not None:
                await approve_receipt_callback(update, context, receipt_id)
        elif data.startswith("adm_rec_rej_") or data.startswith("reject_receipt_"):
            prefix = "reject_receipt_" if data.startswith("reject_receipt_") else "adm_rec_rej_"
            receipt_id = _safe_callback_int(data, prefix=prefix)
            if receipt_id is not None:
                await reject_receipt_callback(update, context, receipt_id)
        elif data.startswith("student_result_"):
            student_id = _safe_callback_int(data, prefix="student_result_")
            if student_id is not None:
                await _dispatch_handler(
                    update, context, lambda u, c: _show_student_detail(u, c, student_id)
                )
        # -- Module 3: Teacher CRM (Davomat, Tolovlar, Cheklarni tasdiqlash) ---
        elif data.startswith(("dav_", "crm_remind_", "rcpt_appr_", "rcpt_rej_")):
            from apps.bot.crm import handle_crm_callback

            await handle_crm_callback(update, context, data)
        # -- Teacher groups, attendance and group reports ------------------------
        elif data == "tgrplist":
            await _dispatch_handler(update, context, groups_handler)
        elif data == "tassign_quick":
            actor = await _assignment_actor(update)
            if not actor:
                return
            from apps.attendance.services import teacher_groups
            groups = await _run_db(lambda: list(teacher_groups(actor)))
            if not groups:
                await edit_or_reply(
                    update,
                    "Sizda faol guruhlar mavjud emas.",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")]
                    ]),
                )
                return
            rows = [
                [InlineKeyboardButton(f"👥 {g.name}", callback_data=f"taslist_{g.id}")]
                for g in groups[:10]
            ]
            rows.append([InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")])
            await edit_or_reply(
                update,
                "📤 <b>Vazifa biriktirish</b>\n\nQaysi guruhga test vazifasini yubormoqchisiz?",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(rows),
            )
        elif data.startswith("tgrp_"):
            group_id = _safe_callback_int(data, prefix="tgrp_")
            if group_id is not None:
                await _group_card_callback(update, context, group_id)
        elif data.startswith("taslist_"):
            group_id = _safe_callback_int(data, prefix="taslist_")
            if group_id is not None:
                await _assignment_list(update, context, group_id)
        elif data.startswith("taspage_"):
            parts = data.removeprefix("taspage_").split("_")
            if len(parts) == 2 and all(part.isdigit() for part in parts):
                await _assignment_list(update, context, int(parts[0]), int(parts[1]))
            else:
                await edit_or_reply(update, "Havola eskirgan. Guruhdan qayta boshlang.")
        elif data.startswith(("tasreview_", "tasconfirm_")):
            action, _, payload = data.partition("_")
            parts = payload.split("_")
            if len(parts) == 2 and all(part.isdigit() for part in parts):
                await _assignment_action(update, context, int(parts[0]), int(parts[1]), action == "tasconfirm")
            else:
                await edit_or_reply(update, "Havola eskirgan. Guruhlar ro'yxatidan qayta boshlang.")
        elif data.startswith("tpage_"):
            parts = data.removeprefix("tpage_").split("_")
            if len(parts) == 2 and all(part.isdigit() for part in parts):
                await _attendance_page_callback(update, context, int(parts[0]), int(parts[1]))
        elif data.startswith("tconfirm_"):
            session_id = _safe_callback_int(data, prefix="tconfirm_")
            if session_id is not None:
                await _attendance_review_callback(update, context, session_id)
        elif data.startswith("tatt_"):
            group_id = _safe_callback_int(data, prefix="tatt_")
            if group_id is not None:
                await _attendance_callback(update, context, group_id)
        elif data.startswith("tmk_"):
            parsed = _parse_mark_callback(data)
            if parsed:
                await _mark_callback(update, context, *parsed)
        elif data.startswith("tall_"):
            session_id = _safe_callback_int(data, prefix="tall_")
            if session_id is not None:
                await _all_present_callback(update, context, session_id)
        elif data.startswith("tfinabs_"):
            session_id = _safe_callback_int(data, prefix="tfinabs_")
            if session_id is not None:
                await _finalize_callback(update, context, session_id, True)
        elif data.startswith("tfin_"):
            session_id = _safe_callback_int(data, prefix="tfin_")
            if session_id is not None:
                await _finalize_callback(update, context, session_id, False)
        elif data.startswith("trptw_"):
            group_id = _safe_callback_int(data, prefix="trptw_")
            if group_id is not None:
                await _attendance_report_callback(update, context, group_id, 7)
        elif data.startswith("trptm_"):
            group_id = _safe_callback_int(data, prefix="trptm_")
            if group_id is not None:
                await _attendance_report_callback(update, context, group_id, 30)
        elif data.startswith("trpt_"):
            group_id = _safe_callback_int(data, prefix="trpt_")
            if group_id is not None:
                await _attendance_report_callback(update, context, group_id)
        elif data.startswith("tstu_"):
            group_id = _safe_callback_int(data, prefix="tstu_")
            if group_id is not None:
                await _students_callback(update, context, group_id)
        elif data.startswith("terspend_"):
            group_id = _safe_callback_int(data, prefix="terspend_")
            if group_id is not None:
                await _essay_results_callback(
                    update, context, group_id, state="pending"
                )
        elif data.startswith("tersp_"):
            parts = data[len("tersp_") :].split("_")
            try:
                group_id, offset = int(parts[0]), int(parts[1])
            except (IndexError, TypeError, ValueError):
                logger.warning("Malformed essay page callback: %r", data)
            else:
                await _essay_results_callback(
                    update,
                    context,
                    group_id,
                    offset=max(0, offset),
                )
        elif data.startswith("ters_"):
            group_id = _safe_callback_int(data, prefix="ters_")
            if group_id is not None:
                await _essay_results_callback(update, context, group_id)
        elif data.startswith("tgreport_"):
            group_id = _safe_callback_int(data, prefix="tgreport_")
            if group_id is not None:
                await _group_report_callback(update, context, group_id)
        elif data == "tgrp_create_new":
            context.user_data["awaiting_create_group"] = True
            await edit_or_reply(
                update,
                "🏫 *Yangi guruh ochish*\n\n"
                "Iltimos, yangi guruhingiz nomini yozing:\n"
                "Masalan: `10-A Ona tili` yoki `Milliy Sertifikat Intensive`",
                parse_mode="Markdown",
            )
        elif data.startswith("ttuition_"):
            group_id = _safe_callback_int(data, prefix="ttuition_")
            if group_id is not None:
                await _tuition_group_callback(update, context, group_id)
        elif data.startswith("tuitpay_"):
            tuition_id = _safe_callback_int(data, prefix="tuitpay_")
            if tuition_id is not None:
                await _tuition_mark_paid_callback(update, context, tuition_id)
        elif data.startswith("thwadd_"):
            group_id = _safe_callback_int(data, prefix="thwadd_")
            await edit_or_reply(
                update,
                f"📚 *Uyga vazifa berish:*\n\n"
                f"Quyidagi buyruq orqali vazifa bering:\n"
                f"`/new_homework 44-rasmiy Mock test va Esse tahlili`",
                parse_mode="Markdown",
            )
        elif data.startswith("thw_"):
            group_id = _safe_callback_int(data, prefix="thw_")
            if group_id is not None:
                await _homework_group_callback(update, context, group_id)
        elif data == "tgrpleaderboard":
            await group_leaderboard_handler(update, context)
        elif data.startswith(("wr_att_", "wr_ess_", "wr_tst_", "wr_fin_", "wr_full_")):
            report_id = _safe_report_callback_id(data)
            if report_id is not None:
                section = next(
                    prefix
                    for prefix in (
                        "wr_att_",
                        "wr_ess_",
                        "wr_tst_",
                        "wr_fin_",
                        "wr_full_",
                    )
                    if data.startswith(prefix)
                )
                await _weekly_report_detail_callback(
                    update, context, report_id, section
                )
        else:
            # Unknown callback data — give user a main menu button
            buttons = InlineKeyboardMarkup(
                [[InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")]]
            )
            if query:
                try:
                    await query.edit_message_text(
                        "ℹ️ Bu amal muddati tugagan yoki mavjud emas.\n"
                        "Bosh menyuga qaytishingiz mumkin 👇",
                        reply_markup=buttons,
                    )
                except Exception:
                    await send_reply(update, "Bosh menyu 👇", reply_markup=buttons)

    except Exception as exc:
        logger.exception("Error in callback query (%s): %s", data, exc)
        buttons = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")]]
        )
        try:
            if query and query.message:
                await query.message.reply_text(
                    "Operatsiyani bajarishda kutilmagan xatolik yuz berdi.\n"
                    "Bosh menyuga qaytib, qayta urinib ko'rishingiz mumkin 👇",
                    reply_markup=buttons,
                )
            else:
                await send_reply(
                    update,
                    "Operatsiyani bajarishda xatolik yuz berdi.\nBosh menyuga qaytish 👇",
                    reply_markup=buttons,
                )
        except Exception:
            pass


# ---------------------------------------------------------------------------
# /leaderboard — ranking
# ---------------------------------------------------------------------------


async def leaderboard_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle /leaderboard command — top students by XP + test scores."""
    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi.")
        return

    def _get_leaderboard():
        from django.db.models import Avg, Sum, Count, Value
        from django.db.models.functions import Coalesce
        from apps.games.models import UserGameScore
        from apps.results.models import Result
        from apps.accounts.models import User

        # Aggregate all stats up-front (constant number of queries instead of
        # a per-student loop that previously issued 3+ queries per student).
        xp_rows = (
            UserGameScore.objects.filter(user__role="student")
            .values("user_id")
            .annotate(
                total_xp=Coalesce(Sum("total_xp"), Value(0)),
                total_coins=Coalesce(Sum("total_coins"), Value(0)),
            )
        )
        xp_stats = {r["user_id"]: r for r in xp_rows}

        result_rows = (
            Result.objects.filter(student__role="student")
            .values("student_id")
            .annotate(
                test_count=Count("id"),
                test_avg=Coalesce(Avg("percentage"), Value(0)),
            )
        )
        result_stats = {r["student_id"]: r for r in result_rows}

        leaderboard = []
        for student in User.objects.filter(role="student"):
            x = xp_stats.get(student.id, {})
            r = result_stats.get(student.id, {})
            total_xp = x.get("total_xp") or 0
            test_count = r.get("test_count", 0)
            test_avg = r.get("test_avg") or 0

            if total_xp > 0 or test_count > 0:
                leaderboard.append(
                    {
                        "name": student.get_full_name() or student.email,
                        "total_xp": total_xp,
                        "total_coins": x.get("total_coins") or 0,
                        "test_count": test_count,
                        "test_avg": round(float(test_avg), 1),
                    }
                )

        leaderboard.sort(key=lambda x: x["total_xp"], reverse=True)
        return leaderboard[:15]

    leaderboard = await _run_db(_get_leaderboard)

    if not leaderboard:
        await send_reply(
            update,
            "🏆 *Leaderboard*\n\n"
            "Hali reyting yo'q. Test topshiring yoki o'yin o'ynang!",
            parse_mode="Markdown",
        )
        return

    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 *LEADERBOARD*\n"]

    for i, s in enumerate(leaderboard):
        medal = medals[i] if i < 3 else f"{i + 1}."
        lines.append(
            f"{medal} *{s['name']}*\n"
            f"   ⚡ {s['total_xp']} XP · 🪙 {s['total_coins']} tanga\n"
            f"   📝 {s['test_count']} test (o'rt: {s['test_avg']}%)"
        )

    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:3950] + "\n\n..."

    await send_reply(update, text, parse_mode="Markdown")


# ---------------------------------------------------------------------------
# /streak — kunlik streak
# ---------------------------------------------------------------------------


async def streak_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /streak command — show daily streak info."""
    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi.")
        return

    def _get_streak_data():
        from apps.games.models import DailyStreak

        streak_obj, _ = DailyStreak.objects.get_or_create(user=user)
        result = streak_obj.update_streak()

        # Reward info
        rewards = []
        milestones = [
            (3, 30, streak_obj.reward_3claimed),
            (7, 75, streak_obj.reward_7claimed),
            (14, 150, streak_obj.reward_14claimed),
            (30, 500, streak_obj.reward_30claimed),
        ]
        for days, xp, claimed in milestones:
            status = "✅" if claimed else "⬜"
            rewards.append(f"  {status} {days} kun — +{xp} XP")

        return {
            "current_streak": streak_obj.current_streak,
            "best_streak": streak_obj.best_streak,
            "total_logins": streak_obj.total_logins,
            "rewards": rewards,
            "reward_claimed": result.get("reward_claimed"),
            "xp_earned": result.get("xp_earned", 0),
        }

    data = await _run_db(_get_streak_data)

    streak = data["current_streak"]
    fire = "🔥" * min(streak, 10) if streak > 0 else "❄️"

    lines = [
        f"🔥 *KUNLIK STREAK*\n",
        f"{fire}\n",
        f"📅 Joriy streak: *{streak} kun*",
        f"🏆 Eng uzun: *{data['best_streak']} kun*",
        f"📊 Jami kirishlar: *{data['total_logins']}*",
        "",
        "🎁 *Streak mukofotlari:*",
    ]
    lines.extend(data["rewards"])

    if data["reward_claimed"]:
        lines.append(f"\n🎉 *Tabriklaymiz!* +{data['xp_earned']} XP olindi!")

    text = "\n".join(lines)
    await send_reply(update, text, parse_mode="Markdown")


# ---------------------------------------------------------------------------
# /daily — kunlik vazifa
# ---------------------------------------------------------------------------


async def daily_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /daily command — daily tasks & rewards."""
    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Xatolik yuz berdi.")
        return

    def _get_daily_data():
        from django.utils import timezone
        from apps.results.models import Result
        from apps.essays.models import EssaySubmission
        from apps.games.models import UserGameScore

        today = timezone.now().date()
        today_start = timezone.make_aware(
            timezone.datetime.combine(today, timezone.datetime.min.time())
        )

        # Today's activity
        tests_today = Result.objects.filter(
            student=user, calculated_at__gte=today_start
        ).count()
        essays_today = EssaySubmission.objects.filter(
            student=user, submitted_at__gte=today_start
        ).count()
        games_today = UserGameScore.objects.filter(
            user=user, last_played_at__gte=today_start
        ).count()

        # Tasks
        tasks = []
        tasks.append(
            {
                "name": "1 ta test topshirish",
                "done": tests_today >= 1,
                "reward": "+10 XP",
            }
        )
        tasks.append(
            {"name": "1 ta esse yozish", "done": essays_today >= 1, "reward": "+15 XP"}
        )
        tasks.append(
            {"name": "1 ta o'yin o'ynash", "done": games_today >= 1, "reward": "+5 XP"}
        )
        tasks.append(
            {
                "name": "3 ta test topshirish",
                "done": tests_today >= 3,
                "reward": "+25 XP",
            }
        )

        completed = sum(1 for t in tasks if t["done"])
        total_xp = sum(gs.total_xp for gs in UserGameScore.objects.filter(user=user))

        return {
            "tasks": tasks,
            "completed": completed,
            "total_tasks": len(tasks),
            "total_xp": total_xp,
        }

    data = await _run_db(_get_daily_data)

    lines = ["📋 *KUNLIK VAZIFALAR*\n"]

    for task in data["tasks"]:
        icon = "✅" if task["done"] else "⬜"
        lines.append(f"{icon} {task['name']}  ({task['reward']})")

    lines.append(f"\n📊 Tugallangan: *{data['completed']}/{data['total_tasks']}*")
    lines.append(f"⚡ Jami XP: *{data['total_xp']}*")

    if data["completed"] == data["total_tasks"]:
        lines.append("\n🎉 *Barcha vazifalar bajarildi! Ajoyib!*")

    text = "\n".join(lines)
    await send_reply(update, text, parse_mode="Markdown")


# ---------------------------------------------------------------------------
# /premium — obuna olish
# ---------------------------------------------------------------------------


async def premium_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/premium — legacy alias for /plans (manual UZS card / voucher)."""
    await plans_handler(update, context)


# NOTE: the card-transfer helpers (buy_plan_callback,
# payment_screenshot_handler, approve/reject callbacks) are the live manual
# UZS path: /plans and /buy explain the transfer + cheque flow, and receipts
# uploaded in the bot are reviewed by an admin via the same atomic service
# the web panel uses.


# Payment card details — from settings (PAYMENT_CARD_*) with safe fallbacks
from django.conf import settings as _django_settings

PAYMENT_CARD = getattr(_django_settings, "PAYMENT_CARD_NUMBER", "")
PAYMENT_CARD_BANK = getattr(_django_settings, "PAYMENT_CARD_BANK", "")
PAYMENT_CARD_HOLDER = getattr(_django_settings, "PAYMENT_CARD_HOLDER", "")
PAYMENT_ADMIN_USERNAME = getattr(_django_settings, "PAYMENT_ADMIN_USERNAME", "")


async def buy_plan_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, plan_id: int
) -> None:
    """Handle buy_plan_<id> callback — show card number for payment."""
    query = update.callback_query
    # NOTE: query.answer() already called by callback_handler

    user = await _get_or_create_user_async(update)
    if not user:
        await query.edit_message_text("Xatolik yuz berdi.")
        return

    def _get_plan():
        from apps.payments.models import SubscriptionPlan

        return SubscriptionPlan.objects.filter(id=plan_id, is_active=True).first()

    plan = await _run_db(_get_plan)
    if not plan:
        await query.edit_message_text("Reja topilmadi.")
        return

    price = int(plan.price_monthly)
    if not PAYMENT_CARD or not PAYMENT_CARD_BANK or not PAYMENT_CARD_HOLDER:
        from apps.payments.card import BOT_UNAVAILABLE_MESSAGE

        await query.edit_message_text(BOT_UNAVAILABLE_MESSAGE)
        return

    # Store selected plan in context for screenshot verification
    context.user_data["selected_plan_id"] = plan_id
    context.user_data["payment_state"] = "awaiting_screenshot"

    text = (
        f"💳 *To'lov — {plan.name}*\n\n"
        f"💰 Narx: *{price:,} so'm/oy*\n\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"💳 *Karta raqami:*\n"
        f"`{PAYMENT_CARD}`\n\n"
        f"🏦 Bank: *{PAYMENT_CARD_BANK}*\n"
        f"👤 Egasi: *{PAYMENT_CARD_HOLDER}*\n\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"📲 *QADAMLAR:*\n"
        f"1. Shu kartaga *{price:,} so'm* o'tkazing\n"
        f"2. To'lov screenshot'ini menga yuboring\n"
        f"3. Admin tekshiradi va obunani yoqadi\n\n"
        f"⏰ Screenshot yuborish uchun 10 daqiqa vaqt bor."
    )

    await query.edit_message_text(text, parse_mode="Markdown")


OMR_SITE_URL = "https://grandec.uz/tests/scan-omr"


async def omr_scan_prompt_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Gate OMR / Titul behind EntitlementService (Admin-granted teachers/admins only)."""
    from apps.notifications.bot.entitlement_gate import bot_can_use_titul

    user = await _get_or_create_user_async(update)
    allowed, denied_msg = await sync_to_async(bot_can_use_titul)(user)
    if not allowed:
        await send_reply(update, denied_msg)
        return

    text = (
        "📷 <b>Javoblar varaqasini tekshirish</b>\n\n"
        "Varaq endi saytda tekshiriladi: test tanlanadi, rasm o'qiladi, "
        "so'ng aniqlangan javoblarni o'zingiz ko'rib tasdiqlaysiz va natija "
        "onlayn test bilan bir xil hisoblanadi.\n\n"
        f"🔗 {OMR_SITE_URL}"
    )
    await send_reply(update, text, parse_mode="HTML")


async def omr_photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Handle OMR / Titul sheet photos (single, album <=10, or PDF) sent to the bot.

    - Teachers with an active Titul test in ``context.user_data["titul_test_id"]``
      can send photos/albums/PDF directly for Zero-Disk batch scanning (stores
      ``telegram_file_id``, tracks live ``⏳ done/total`` progress, cleans temp files
      in ``finally``, recalculates 1PL Rasch, and sends 2-page PDF + 2-sheet Excel).
    - Students are directed to the interactive review page so unread marks are never guessed.
    """
    msg = update.message
    photo = getattr(msg, "photo", None) if msg else None
    doc = getattr(msg, "document", None) if msg else None
    if not msg or (not photo and not doc):
        return False

    is_pdf_doc = bool(
        doc
        and (
            (getattr(doc, "mime_type", None) or "").lower() == "application/pdf"
            or (getattr(doc, "file_name", None) or "").lower().endswith(".pdf")
        )
    )
    if doc and not is_pdf_doc:
        return False

    caption = (msg.caption or "").lower()
    titul_test_id = context.user_data.get("titul_test_id")
    is_omr = (
        context.user_data.get("omr_state") == "awaiting_photo"
        or bool(titul_test_id)
        or any(w in caption for w in ("titul", "omr", "varaq", "answer sheet"))
    )
    if not is_omr:
        return False

    user = await _get_or_create_user_async(update)
    from apps.notifications.bot.entitlement_gate import bot_can_use_titul

    titul_allowed, titul_denied_msg = await sync_to_async(bot_can_use_titul)(user)
    if not titul_allowed:
        await send_reply(update, titul_denied_msg)
        return True

    is_teacher = bool(
        user
        and (
            getattr(user, "is_superuser", False)
            or getattr(user, "role", "") in ("teacher", "admin", "center_admin", "superadmin")
        )
    )

    if is_teacher and titul_test_id:
        from apps.tests.models import Test
        from apps.tests.titul_omr import (
            ALBUM_MAX_PHOTOS,
            PDF_MAX_PAGES,
            cleanup_temp_paths,
            process_titul_batch,
            render_pdf_pages,
        )
        from apps.tests.titul_rasch import MODE_MILLIY_45
        from apps.tests.titul_reports import (
            generate_titul_excel_report,
            generate_titul_pdf_report,
        )
        from apps.tests.views_omr import _build_answer_key_from_test, _teacher_owns_test

        test = await _run_db(
            lambda: Test.objects.select_related("course").filter(pk=titul_test_id).first()
        )
        if not test or not _teacher_owns_test(user, test):
            from .bot_i18n import bt

            await msg.reply_text(bt("omr_test_forbidden"))
            return True

        # Album collection (up to ALBUM_MAX_PHOTOS = 10)
        media_group_id = getattr(msg, "media_group_id", None)
        if media_group_id and photo:
            albums = context.user_data.setdefault("titul_albums", {})
            bucket = albums.setdefault(str(media_group_id), [])
            if len(bucket) >= ALBUM_MAX_PHOTOS:
                from .bot_i18n import bt

                await msg.reply_text(bt("omr_album_limit", limit=ALBUM_MAX_PHOTOS))
                return True
            bucket.append(photo[-1].file_id)

        temp_paths: list[str] = []
        progress_msg = await msg.reply_text("⏳ 0/1 — Titul varaq tahlil qilinmoqda...")
        try:
            tg_file_id = doc.file_id if is_pdf_doc else photo[-1].file_id
            tg_file = await (doc.get_file() if is_pdf_doc else photo[-1].get_file())
            raw_bytes = bytes(await tg_file.download_as_bytearray())

            if is_pdf_doc:
                pdf_pngs = await _run_db(lambda: render_pdf_pages(raw_bytes, max_pages=PDF_MAX_PAGES))
                pages = [
                    {
                        "source_name": f"{doc.file_name or 'batch.pdf'}#p{i}",
                        "image_bytes": png_b,
                        "mime_type": "image/png",
                        "telegram_file_id": tg_file_id,
                    }
                    for i, png_b in enumerate(pdf_pngs, start=1)
                ]
            else:
                pages = [
                    {
                        "source_name": f"tg_{tg_file_id[:12]}.jpg",
                        "image_bytes": raw_bytes,
                        "mime_type": "image/jpeg",
                        "telegram_file_id": tg_file_id,
                    }
                ]

            total_pages = len(pages)
            await progress_msg.edit_text(f"⏳ 0/{total_pages} — 1PL Rasch skanerlash boshlandi...")

            answer_key = await _run_db(lambda: _build_answer_key_from_test(test))
            mode = str(context.user_data.get("titul_mode") or MODE_MILLIY_45)
            state = await _run_db(
                lambda: process_titul_batch(
                    exam_id=f"test:{test.id}",
                    owner_user_id=user.id,
                    pages=pages,
                    answer_key=answer_key,
                    mode=mode,
                    subject=getattr(test, "subject", "uzbek") or "uzbek",
                    temp_paths_to_clean=temp_paths,
                )
            )
            scored = state["scored"]
            await progress_msg.edit_text(
                f"✅ {total_pages}/{total_pages} yakunlandi! "
                f"O'quvchilar: {scored['cohort_size']} | "
                f"O'rtacha: {scored['summary']['average']:.1f}"
            )
            title = f"GRAND EDUCATION — {test.title}"
            subtitle = f"O'quvchilar: {scored['cohort_size']} | 1PL Rasch JMLE"
            pdf_bytes = await _run_db(
                lambda: generate_titul_pdf_report(
                    title=title,
                    subtitle=subtitle,
                    results=scored["results"],
                    item_stats=scored["item_stats"],
                )
            )
            xlsx_bytes = await _run_db(
                lambda: generate_titul_excel_report(
                    title=title,
                    subtitle=subtitle,
                    results=scored["results"],
                    item_stats=scored["item_stats"],
                )
            )
            import io

            chat_id = update.effective_chat.id if update.effective_chat else update.effective_user.id
            pdf_io = io.BytesIO(pdf_bytes)
            pdf_io.name = f"Titul_{test.id}_hisobot.pdf"
            await context.bot.send_document(
                chat_id=chat_id,
                document=pdf_io,
                filename=pdf_io.name,
                caption="📄 2 sahifali 1PL Rasch guruh hisoboti (PDF).",
            )
            xlsx_io = io.BytesIO(xlsx_bytes)
            xlsx_io.name = f"Titul_{test.id}_hisobot.xlsx"
            await context.bot.send_document(
                chat_id=chat_id,
                document=xlsx_io,
                filename=xlsx_io.name,
                caption="📊 2 varaqli Excel hisoboti (Natijalar + Savollar tahlili).",
            )
        except Exception as exc:
            logger.warning("Teacher bot titul scan failed: %s", exc)
            await progress_msg.edit_text(f"⚠️ Titul skanerlashda xatolik: {exc}")
        finally:
            cleanup_temp_paths(temp_paths)
        return True

    context.user_data.pop("omr_state", None)
    await msg.reply_text(
        "Javoblar varaqasi botda baholanmaydi: natijadan oldin aniqlangan "
        "javoblarni tasdiqlash kerak. Iltimos, saytda yuklang:\n"
        f"{OMR_SITE_URL}",
    )
    return True


async def payment_screenshot_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle photo messages — check if it's a payment screenshot and create PaymentReceipt."""
    # Check if this photo is an OMR answer sheet
    if await omr_photo_handler(update, context):
        return

    # Never intercept essay image submissions
    if context.user_data.get(
        "essay_state"
    ) == "awaiting_photo" or context.user_data.get("active_topic_id"):
        return

    payment_state = context.user_data.get("payment_state")
    selected_slug = context.user_data.get("selected_plan_slug")
    caption = (update.message.caption or "").lower() if update.message else ""

    # Check if this is a payment receipt
    is_payment = (
        payment_state == "awaiting_screenshot"
        or selected_slug is not None
        or any(
            w in caption
            for w in (
                "chek",
                "to'lov",
                "tolov",
                "starter",
                "premium",
                "kvitansiya",
                "obuna",
            )
        )
    )
    if not is_payment:
        return

    user = await _get_or_create_user_async(update)
    if not user:
        return

    if getattr(user, "is_banned", False):
        await update.message.reply_text(
            "🚫 <b>Hisobingiz bloklandi!</b> Siz tomonidan qalbaki to'lov kvitansiyasi aniqlandi. "
            "Tizimdan foydalanish huquqingiz cheklandi. Savollar bo'yicha: @grandec_admin",
            parse_mode="HTML",
        )
        return

    photo = update.message.photo[-1] if update.message.photo else None
    if not photo:
        await update.message.reply_text("Rasm topilmadi. Qaytadan yuboring.")
        return

    from django.conf import settings as _settings

    starter_price = getattr(_settings, "PLAN_STARTER_PRICE", 7000)
    pro_price = getattr(_settings, "PLAN_PRO_PRICE", 15000)
    premium_price = getattr(_settings, "PLAN_PREMIUM_PRICE", 27000)

    # Determine plan slug
    if not selected_slug:
        if "premium" in caption:
            selected_slug = "premium"
        elif "pro" in caption:
            selected_slug = "pro"
        else:
            selected_slug = "starter"

    price_map = {
        "starter": starter_price,
        "pro": pro_price,
        "premium": premium_price,
    }
    amount = Decimal(price_map.get(selected_slug, starter_price))

    # Download photo
    file_bytes = None
    try:
        file_obj = await photo.get_file()
        file_bytes = await file_obj.download_as_bytearray()
    except Exception as exc:
        logger.warning("Failed to download photo from telegram: %s", exc)

    if not file_bytes:
        await update.message.reply_text("Rasm yuklanmadi. Qaytadan yuboring.")
        return

    # -- Automated Vision AI OCR & Anti-Fraud Verification (Modules 2, 3, 4) --
    from apps.subscriptions.services.receipt_verifier import ReceiptVerifier

    verifier_res = await _run_db(
        ReceiptVerifier.verify_receipt,
        user,
        bytes(file_bytes),
        selected_slug or "starter",
    )

    context.user_data.pop("payment_state", None)
    context.user_data.pop("selected_plan_slug", None)

    if verifier_res.get("is_banned") or not verifier_res.get("success"):
        await update.message.reply_text(verifier_res["message"], parse_mode="HTML")
        return

    # Success: plan activated immediately!
    await update.message.reply_text(verifier_res["message"], parse_mode="HTML")
    return

    from apps.payments.services import (
        validate_and_hash_receipt_image,
        notify_admin_new_receipt,
    )

    try:
        image_hash, validated_bytes = await _run_db(
            validate_and_hash_receipt_image, bytes(file_bytes)
        )
    except ValueError as exc:
        await update.message.reply_text(str(exc))
        return

    def _create_receipt():
        from django.core.files.base import ContentFile
        from django.utils import timezone
        from apps.payments.models import PaymentReceipt

        filename = f"receipt_tg_{user.id}_{int(timezone.now().timestamp())}.jpg"
        content_file = ContentFile(validated_bytes, name=filename)

        receipt = PaymentReceipt.objects.create(
            user=user,
            plan=selected_slug,
            amount=amount,
            receipt_image=content_file,
            image_hash=image_hash,
            source=PaymentReceipt.Source.BOT,
            status=PaymentReceipt.Status.PENDING,
        )
        return receipt

    receipt = await _run_db(_create_receipt)

    # 4-MODUL & 3-MODUL: OCR tekshiruvi va guruh to'lovini avtomatik uzaytirish
    try:
        from apps.payments.receipt_scanner import scan_receipt_image
        from apps.courses.models import GroupEnrollment

        ocr_res = scan_receipt_image(bytes(file_bytes))
        if ocr_res.get("is_valid") and ocr_res.get("amount", 0) >= 10000:

            def _apply_tuition_payment():
                enrollment = GroupEnrollment.objects.filter(
                    student=user, is_active=True
                ).first()
                if enrollment:
                    enrollment.record_payment(amount=ocr_res["amount"])
                    return enrollment
                return None

            enrollment = await _run_db(_apply_tuition_payment)
            if enrollment:
                amt_str = f"{ocr_res['amount']:,.0f} so'm".replace(",", " ")
                due_str = enrollment.next_payment_due.strftime("%d.%m.%Y")
                await update.message.reply_text(
                    f"✅ <b>To'lov chekingiz avtomatik OCR orqali tasdiqlandi!</b>\n\n"
                    f"👥 Guruh: <b>{enrollment.group.name}</b>\n"
                    f"💰 Qabul qilingan summa: <b>{amt_str}</b>\n"
                    f"🔢 Trans ID: <b>{ocr_res.get('transaction_id', 'UNKNOWN')}</b>\n"
                    f"📅 Keyingi to'lov sanangiz: <b>{due_str}</b> gacha uzaytirildi!\n\n"
                    f"Rahmat, darslaringizda omad tilaymiz!",
                    parse_mode="HTML",
                )
                # Ustoziga interaktiv tasdiqlash xabarnomasi (Module 3)
                if (
                    enrollment.group.teacher
                    and enrollment.group.teacher.telegram_chat_id
                ):
                    from apps.bot.crm import build_receipt_approval_prompt

                    t_msg, t_kb = build_receipt_approval_prompt(
                        student_name=user.get_full_name() or user.email,
                        group_name=enrollment.group.name,
                        amount=ocr_res.get("amount", 0),
                        enrollment_id=enrollment.id,
                    )
                    try:
                        await context.bot.send_message(
                            chat_id=enrollment.group.teacher.telegram_chat_id,
                            text=t_msg,
                            parse_mode="HTML",
                            reply_markup=t_kb,
                        )
                    except Exception as te:
                        logger.warning(
                            "Teacher receipt prompt delivery warning: %s", te
                        )
    except Exception as e:
        logger.warning("OCR auto-apply tuition error: %s", e)

    try:
        await _run_db(notify_admin_new_receipt, receipt)
    except Exception as exc:
        logger.warning("Failed to notify admin of bot receipt #%s: %s", receipt.id, exc)

    # Clear state
    context.user_data.pop("payment_state", None)
    context.user_data.pop("selected_plan_slug", None)
    context.user_data.pop("selected_plan_id", None)

    plan_name = "Starter" if selected_slug == "starter" else "Premium"
    await update.message.reply_text(
        f"✅ Chekingiz qabul qilindi! Admin tasdiqlashi bilan obunangiz faollashadi.\n\n"
        f"📦 Tarif: *{plan_name}*\n"
        f"💰 Summa: *{int(amount):,} so'm*\n"
        f"📅 Sana: {receipt.created_at.strftime('%d.%m.%Y %H:%M')}",
        parse_mode="Markdown",
    )


async def _notify_admins_payment(
    update: Update, context: ContextTypes.DEFAULT_TYPE, payment_request
) -> None:
    """Notify platform administrators about a new payment request."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q
    from apps.payments.access import can_manage_payments

    def _get_admins():
        User = get_user_model()
        candidates = (
            User.objects.filter(
                Q(role="admin")
                | Q(is_superuser=True)
                | Q(user_permissions__codename="change_paymentrequest")
            )
            .filter(is_active=True)
            .exclude(telegram_chat_id__isnull=True)
            .exclude(telegram_identity_verified_at__isnull=True)
            .distinct()
        )
        return [user for user in candidates if can_manage_payments(user)]

    admins = await _run_db(_get_admins)

    if not admins:
        return

    user = payment_request.user
    price = int(payment_request.amount)

    text = (
        f"💰 *YANGI TO'LOV SO'ROVI*\n\n"
        f"👤 Foydalanuvchi: *{user.get_full_name()}*\n"
        f"📧 Email: `{user.email}`\n"
        f"📦 Reja: *{payment_request.plan.name}*\n"
        f"💰 Summa: *{price:,} so'm*\n"
        f"📅 Sana: {payment_request.created_at.strftime('%d.%m.%Y %H:%M')}\n\n"
        f"📸 Screenshot xabarida yuborildi.\n"
        f"Tekshirib, tasdiqlang yoki rad eting."
    )

    buttons = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "✅ Tasdiqlash",
                    callback_data=f"approve_payment_{payment_request.id}",
                ),
                InlineKeyboardButton(
                    "❌ Rad etish", callback_data=f"reject_payment_{payment_request.id}"
                ),
            ],
        ]
    )

    for admin in admins:
        try:
            await context.bot.send_message(
                chat_id=admin.telegram_chat_id,
                text=text,
                parse_mode="Markdown",
                reply_markup=buttons,
            )
        except Exception as e:
            logger.warning("Failed to notify admin %s: %s", admin.email, e)


async def approve_payment_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, payment_id: int
) -> None:
    """Handle approve_payment_<id> — admin approves payment."""
    query = update.callback_query
    # NOTE: query.answer() already called by callback_handler

    admin_user = await _get_or_create_user_async(update)
    from apps.payments.access import can_manage_payments

    if not can_manage_payments(admin_user):
        await query.edit_message_text("Sizda ruxsat yo'q.")
        return

    def _approve():

        from django.db import transaction
        from django.utils import timezone

        from apps.payments.models import (
            PaymentHistory,
            PaymentRequest,
            UserSubscription,
        )

        with transaction.atomic():
            # Row-lock the request so two admins approving the same payment
            # (or a concurrent reject) serialize; the status re-check inside
            # the lock makes the whole approve→subscribe→log flow atomic —
            # a crash mid-way can never leave a paid request un-activated.
            try:
                pr = PaymentRequest.objects.select_for_update().get(
                    id=payment_id, status="pending"
                )
            except PaymentRequest.DoesNotExist:
                return (
                    False,
                    "To'lov so'rovi topilmadi yoki allaqachon ko'rib chiqilgan.",
                )

            pr.status = "approved"
            pr.reviewed_by = admin_user
            pr.reviewed_at = timezone.now()
            pr.save(update_fields=["status", "reviewed_by", "reviewed_at"])

            # Activate / extend through the audited grant gate.
            from apps.payments.subscriptions import grant_subscription

            grant_subscription(
                pr.user,
                pr.plan,
                kind="approved_payment",
                source=UserSubscription.Source.TELEGRAM_BOT,
                payment_method="card",
                payment_reference=f"payment_request:{pr.id}",
                grant_source="bot_payment_request",
                days=30,
                actor=admin_user,
                reason=f"To'lov so'rovi #{pr.id} admin tomonidan tasdiqlandi",
            )

            # Log payment
            PaymentHistory.objects.create(
                user=pr.user,
                plan=pr.plan,
                amount=pr.amount,
                currency="UZS",
                payment_method="card",
                status="completed",
                description=f"Karta orqali to'lov (admin tasdiqladi: {admin_user.get_full_name()})",
                completed_at=timezone.now(),
            )

        return True, pr

    success, result = await _run_db(_approve)

    if success:
        # Update admin message
        await query.edit_message_text(
            f"✅ *To'lov tasdiqlandi!*\n\n"
            f"👤 Foydalanuvchi: *{result.user.get_full_name()}*\n"
            f"📦 Reja: *{result.plan.name}*\n"
            f"💰 Summa: *{int(result.amount):,} so'm*\n"
            f"👤 Tekshirgan: *{admin_user.get_full_name()}*",
            parse_mode="Markdown",
        )

        if not result.user.telegram_identity_verified_at:
            return
        # Notify user
        try:
            await context.bot.send_message(
                chat_id=result.user.telegram_chat_id,
                text=(
                    f"🎉 *To'lov tasdiqlandi!*\n\n"
                    f"📦 Reja: *{result.plan.name}*\n"
                    f"⏰ Muddat: *30 kun*\n\n"
                    f"Endi barcha premium imkoniyatlar ochiq!\n"
                    f"O'rganishni boshlang! 💪"
                ),
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.warning("Failed to notify user %s: %s", result.user.email, e)
    else:
        await query.edit_message_text(f"❌ {result}")


async def reject_payment_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, payment_id: int
) -> None:
    """Handle reject_payment_<id> — admin rejects payment."""
    query = update.callback_query
    # NOTE: query.answer() already called by callback_handler

    admin_user = await _get_or_create_user_async(update)
    from apps.payments.access import can_manage_payments

    if not can_manage_payments(admin_user):
        await query.edit_message_text("Sizda ruxsat yo'q.")
        return

    def _reject():
        from django.db import transaction
        from django.utils import timezone

        from apps.payments.models import PaymentRequest

        with transaction.atomic():
            # Same row-lock as approve: serializes against a concurrent
            # approve so the final status is the last writer, never both.
            try:
                pr = PaymentRequest.objects.select_for_update().get(
                    id=payment_id, status="pending"
                )
            except PaymentRequest.DoesNotExist:
                return False, "To'lov so'rovi topilmadi."

            pr.status = "rejected"
            pr.reviewed_by = admin_user
            pr.reviewed_at = timezone.now()
            pr.admin_note = "Admin tomonidan rad etildi"
            pr.save(
                update_fields=["status", "reviewed_by", "reviewed_at", "admin_note"]
            )

        return True, pr

    success, result = await _run_db(_reject)

    if success:
        await query.edit_message_text(
            f"❌ *To'lov rad etildi*\n\n"
            f"👤 Foydalanuvchi: *{result.user.get_full_name()}*\n"
            f"📦 Reja: *{result.plan.name}*\n"
            f"👤 Tekshirgan: *{admin_user.get_full_name()}*",
            parse_mode="Markdown",
        )

        if not result.user.telegram_identity_verified_at:
            return
        # Notify user
        try:
            await context.bot.send_message(
                chat_id=result.user.telegram_chat_id,
                text=(
                    f"❌ *To'lov rad etildi*\n\n"
                    f"📦 Reja: *{result.plan.name}*\n"
                    f"Summa: {int(result.amount):,} so'm\n\n"
                    f"Sabab: To'lov tasdiqlanmadi.\n"
                    f"Qaytadan urinib ko'ring yoki admin bilan bog'laning."
                ),
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.warning("Failed to notify user %s: %s", result.user.email, e)
    else:
        await query.edit_message_text(f"❌ {result}")


async def approve_receipt_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, receipt_id: int
) -> None:
    """Handle adm_rec_appr_<id> — admin approves payment receipt."""
    query = update.callback_query
    from django.conf import settings

    admin_user = await _get_or_create_user_async(update)

    from apps.payments.access import can_manage_payments

    is_authorized = (
        admin_user and admin_user.is_active and admin_user.telegram_identity_verified_at
        and (
            admin_user.is_superuser
            or getattr(admin_user, "role", "") == "admin"
            or can_manage_payments(admin_user)
        )
    )
    if not is_authorized:
        if query:
            try:
                await query.answer("Sizda ruxsat yo'q.", show_alert=True)
            except Exception:
                pass
        return

    def _approve():
        from apps.payments.manual import ManualReceiptProvider

        try:
            ManualReceiptProvider.approve(receipt_id, admin_user=admin_user)
        except PermissionError as exc:
            return False, str(exc)
        except ValueError as exc:
            return False, str(exc)
        from apps.payments.models import PaymentReceipt

        rec = PaymentReceipt.objects.filter(pk=receipt_id).first()
        return True, rec

    success, result = await _run_db(_approve)

    admin_name = ""
    if update.effective_user:
        admin_name = (
            update.effective_user.first_name
            or update.effective_user.username
            or "Admin"
        )
    elif admin_user:
        admin_name = admin_user.get_full_name() or admin_user.username or "Admin"
    else:
        admin_name = "Admin"

    if success:
        note_text = f"\n\n✅ <b>Tasdiqlandi (Admin: {admin_name})</b>"
        if query and query.message:
            try:
                if getattr(query.message, "photo", None):
                    orig = query.message.caption_html or query.message.caption or ""
                    await query.edit_message_caption(
                        caption=f"{orig}{note_text}",
                        parse_mode="HTML",
                        reply_markup=None,
                    )
                else:
                    orig = query.message.text_html or query.message.text or ""
                    await query.edit_message_text(
                        text=f"{orig}{note_text}", parse_mode="HTML", reply_markup=None
                    )
            except Exception as e:
                logger.warning("Failed to edit admin receipt message: %s", e)
        if query:
            try:
                await query.answer("Chek muvaffaqiyatli tasdiqlandi!")
            except Exception:
                pass
    else:
        if query:
            try:
                await query.answer(str(result), show_alert=True)
            except Exception:
                pass


async def reject_receipt_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, receipt_id: int
) -> None:
    """Handle adm_rec_rej_<id> — admin rejects payment receipt."""
    query = update.callback_query
    from django.conf import settings

    admin_user = await _get_or_create_user_async(update)

    from apps.payments.access import can_manage_payments

    is_authorized = (
        admin_user and admin_user.is_active and admin_user.telegram_identity_verified_at
        and (
            admin_user.is_superuser
            or getattr(admin_user, "role", "") == "admin"
            or can_manage_payments(admin_user)
        )
    )
    if not is_authorized:
        if query:
            try:
                await query.answer("Sizda ruxsat yo'q.", show_alert=True)
            except Exception:
                pass
        return

    def _reject():
        from apps.payments.manual import ManualReceiptProvider

        try:
            ManualReceiptProvider.reject(
                receipt_id, admin_user=admin_user, note="Admin tomonidan rad etildi"
            )
        except PermissionError as exc:
            return False, str(exc)
        except ValueError as exc:
            return False, str(exc)
        from apps.payments.models import PaymentReceipt

        rec = PaymentReceipt.objects.filter(pk=receipt_id).first()
        return True, rec

    success, result = await _run_db(_reject)

    admin_name = ""
    if update.effective_user:
        admin_name = (
            update.effective_user.first_name
            or update.effective_user.username
            or "Admin"
        )
    elif admin_user:
        admin_name = admin_user.get_full_name() or admin_user.username or "Admin"
    else:
        admin_name = "Admin"

    if success:
        note_text = f"\n\n❌ <b>Rad etildi (Admin: {admin_name})</b>"
        if query and query.message:
            try:
                if getattr(query.message, "photo", None):
                    orig = query.message.caption_html or query.message.caption or ""
                    await query.edit_message_caption(
                        caption=f"{orig}{note_text}",
                        parse_mode="HTML",
                        reply_markup=None,
                    )
                else:
                    orig = query.message.text_html or query.message.text or ""
                    await query.edit_message_text(
                        text=f"{orig}{note_text}", parse_mode="HTML", reply_markup=None
                    )
            except Exception as e:
                logger.warning("Failed to edit admin receipt message: %s", e)
        if query:
            try:
                await query.answer("Chek rad etildi.")
            except Exception:
                pass
    else:
        if query:
            try:
                await query.answer(str(result), show_alert=True)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# /arena — 1v1 Quiz Arena
# ---------------------------------------------------------------------------


def _arena_leaderboard_text(top: int = 5) -> str:
    """Top players by ELO rating (excluding bots)."""
    from apps.arena.models import ArenaProfile

    rows = list(
        ArenaProfile.objects.filter(user__is_bot=False)
        .select_related("user")
        .order_by("-rating")[:top]
    )
    if not rows:
        return "Hali reyting yo'q. Birinchi duelni boshlang!"

    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for i, r in enumerate(rows):
        medal = medals[i] if i < 3 else f"{i + 1}."
        lines.append(
            f"{medal} *{r.user.get_full_name() or r.user.email}* — {r.rating} ELO\n"
            f"   🏆 {r.wins} g'alaba · 🔥 {r.current_win_streak} streak"
        )
    return "\n".join(lines)


def _arena_keyboard() -> InlineKeyboardMarkup:
    """Arena action keyboard."""
    from django.conf import settings as _settings

    site_url = getattr(_settings, "SITE_URL", "https://grandec.uz").rstrip("/")
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "⚔️ Bot bilan duel (Telegram chatda)",
                    callback_data="arena_bot_start",
                )
            ],
            [
                InlineKeyboardButton(
                    "📲 Do'stni duelga chorlash (Xona yaratish)",
                    callback_data="arena_create",
                )
            ],
            [
                InlineKeyboardButton(
                    "🌐 Web Arenaga o'tish (Jonli 1v1)", url=f"{site_url}/arena/"
                )
            ],
            [
                InlineKeyboardButton("🏆 ELO Reyting", callback_data="arena_lb"),
                InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main"),
            ],
        ]
    )


async def arena_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /arena — show my ELO stats + top players + actions."""
    user = await _get_or_create_user_async(update)
    if not user:
        await send_friendly_error(
            update, "Foydalanuvchi ma'lumotlarini yuklashda xatolik yuz berdi."
        )
        return

    from apps.arena import services
    from apps.arena.models import ArenaProfile

    def _get_arena_data():
        profile = services.get_or_create_profile(user)
        rank = (
            ArenaProfile.objects.filter(
                user__is_bot=False, rating__gt=profile.rating
            ).count()
            + 1
        )
        return profile, rank

    profile, rank = await _run_db(_get_arena_data)

    text = (
        f"⚔️ *QUIZ ARENA*\n\n"
        f"📊 *Sizning statistikangiz:*\n"
        f"  🎯 ELO reyting: *{profile.rating}* (#{rank})\n"
        f"  🏆 G'alabalar: *{profile.wins}* ({profile.win_rate}%)\n"
        f"  🔥 Win streak: *{profile.current_win_streak}* (rekord: {profile.best_win_streak})\n"
        f"  ⚔️ Jami duellar: *{profile.duels_played}*\n"
        f"  🎯 Aniqlik: *{profile.accuracy}%*\n\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"🏆 *TOP 5:*\n"
        f"{await _run_db(_arena_leaderboard_text)}\n\n"
        f"Raqib topilmasa ~15 soniyadan keyin AI bot bilan o'ynaysiz 🤖"
    )

    await send_reply(
        update, text, parse_mode="Markdown", reply_markup=_arena_keyboard()
    )


async def arena_join_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle /arena_join <CODE> — join a custom room by invite code."""
    user = await _get_or_create_user_async(update)
    if not user:
        await send_friendly_error(
            update, "Foydalanuvchi ma'lumotlarini yuklashda xatolik yuz berdi."
        )
        return

    from django.conf import settings as _settings

    site_url = getattr(_settings, "SITE_URL", "https://grandec.uz").rstrip("/")

    args = context.args if context.args else []
    if not args:
        await send_reply(
            update,
            "🔗 *Xonaga qo'shilish*\n\n"
            "Do'stingiz bergan invite kodni quyidagicha kiriting:\n"
            "`/arena_join KOD123`\n\n"
            "Yoki quyidagi tugma orqali Web Arenaga o'ting 👇",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "🌐 Web Arenaga o'tish", url=f"{site_url}/arena/"
                        )
                    ],
                    [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
                ]
            ),
        )
        return

    code = args[0].strip().upper()

    from apps.arena import services

    def _join():
        room, error = services.join_custom_room(code, user)
        return room, error

    try:
        room, error = await _run_db(_join)
    except Exception as exc:
        logger.exception("Error in arena_join_handler: %s", exc)
        await send_friendly_error(
            update, "Xonaga qo'shilishda kutilmagan xatolik yuz berdi."
        )
        return

    if room is None:
        err_msg = error or "Kod xato yoki xona to'la."
        await send_reply(
            update,
            f"❌ *Xonaga qo'shib bo'lmadi*\n\n{err_msg}\n\n"
            f"To'g'ri kod bilan qayta urinib ko'ring: `/arena_join KOD`",
            parse_mode="Markdown",
            reply_markup=_error_keyboard(),
        )
        return

    await send_reply(
        update,
        f"✅ *Xonaga qo'shildingiz!*\n\n"
        f"🔑 Kod: `{room.room_code}`\n"
        f"⚔️ Duel boshlanmoqda — Web orqali kiring:\n"
        f"{site_url}/arena/{room.room_code}/",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "⚔️ Arenaga o'tish", url=f"{site_url}/arena/{room.room_code}/"
                    )
                ],
                [InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")],
            ]
        ),
    )


async def arena_callback_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle arena inline buttons (arena_create / arena_lb / arena_bot_start / ar_*)."""
    query = update.callback_query
    if query:
        try:
            await query.answer()
        except Exception:
            pass

    data = query.data if query else ""

    try:
        if data == "arena_bot_start":
            await arena_bot_start_callback(update, context)

        elif data.startswith("ar_ans:"):
            parts = data.split(":")
            room_code, idx, choice = parts[1], int(parts[2]), parts[3]
            await arena_answer_callback(update, context, room_code, idx, choice)

        elif data.startswith("ar_next:"):
            parts = data.split(":")
            room_code, next_idx = parts[1], int(parts[2])
            await arena_next_callback(update, context, room_code, next_idx)

        elif data.startswith("ar_finish:"):
            parts = data.split(":")
            room_code = parts[1]
            await arena_finish_callback(update, context, room_code)

        elif data in ("arena_create", "arena_invite"):
            await arena_invite_callback(update, context)

        elif data == "arena_lb":
            text = await _run_db(lambda: _arena_leaderboard_text(10))
            await query.edit_message_text(
                f"🏆 *ELO REYTING (TOP 10)*\n\n{text}",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("🔙 Orqaga", callback_data="menu_arena")]]
                ),
            )

        else:
            buttons = InlineKeyboardMarkup(
                [[InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")]]
            )
            await send_reply(update, "Arena amali yakunlangan.", reply_markup=buttons)

    except Exception as exc:
        logger.exception("Error in arena_callback_handler (%s): %s", data, exc)
        await send_friendly_error(update, "Arena duelida kutilmagan xatolik yuz berdi.")


# ---------------------------------------------------------------------------
# Teacher groups, attendance and group essay reports
# ---------------------------------------------------------------------------

#: Emoji used on the per-student marking buttons. The keyboard row order must
#: stay identical to the numbered roster in the message body, so the teacher
#: can read the list and tap the matching row.
_STATUS_EMOJI = {
    "present": "✅",
    "late": "⏰",
    "excused": "📄",
    "absent": "❌",
}
_STATUS_LEGEND = "✅ Keldi · ⏰ Kechikdi · 📄 Sababli · ❌ Kelmadi"

#: How many students a single marking keyboard shows per message.
_ATTENDANCE_PAGE_SIZE = 25
#: How many essay rows a single results message shows.
_ESSAY_PAGE_SIZE = 10


def _is_teacher_account(user, tg_id: int | None = None) -> bool:
    """Teachers and platform administrators with a verified Telegram link."""
    if not user or not user.is_active or not user.telegram_identity_verified_at:
        return False
    if tg_id is not None and user.telegram_chat_id != tg_id:
        return False
    return user.role == "teacher" or is_platform_admin(user)


async def _teacher_from_update(update: Update):
    """Resolve the linked teacher account, or reply and return ``None``.

    Authorization always goes through the canonical Grandec account linked to
    the Telegram identity — never through anything the sender typed.
    """
    user = await _get_or_create_user_async(update)
    if not user:
        await send_reply(update, "Hisobni aniqlab bo'lmadi. /start ni bosing.")
        return None
    tg_id = update.effective_user.id if update.effective_user else None
    if not await _run_db(_is_teacher_account, user, tg_id):
        await send_reply(
            update,
            "⛔️ Bu buyruq faqat o'qituvchilar uchun! "
            "Agar siz o'qituvchi bo'lsangiz, administrator bilan bog'laning.",
        )
        return None
    return user


async def _load_managed_group(user, group_id: int):
    """Fetch a group the user may manage, or ``None`` (never another teacher's)."""
    from apps.attendance.services import teacher_groups

    return await _run_db(lambda: teacher_groups(user).filter(pk=group_id).first())


def _group_list_keyboard(
    groups, callback_prefix: str = "tgrp_"
) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(f"🏫 {g.name}", callback_data=f"{callback_prefix}{g.id}")]
        for g in groups
    ]
    rows.append(
        [InlineKeyboardButton("➕ Yangi guruh ochish", callback_data="tgrp_create_new")]
    )
    rows.append([InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")])
    return InlineKeyboardMarkup(rows)


def _attendance_keyboard(session, rows, page=0) -> InlineKeyboardMarkup:
    """One status row per student, in the same order as the numbered roster."""
    keyboard = []
    for row in rows[page * _ATTENDANCE_PAGE_SIZE:(page + 1) * _ATTENDANCE_PAGE_SIZE]:
        student_id = row["student_id"]
        keyboard.append(
            [
                InlineKeyboardButton(
                    _STATUS_EMOJI[status],
                    callback_data=f"tmk_{session.id}_{student_id}_{status}",
                )
                for status in ("present", "late", "excused", "absent")
            ]
        )
    navigation = []
    if page > 0:
        navigation.append(InlineKeyboardButton("⬅️ Oldingi", callback_data=f"tpage_{session.id}_{page - 1}"))
    if (page + 1) * _ATTENDANCE_PAGE_SIZE < len(rows):
        navigation.append(InlineKeyboardButton("Keyingi ➡️", callback_data=f"tpage_{session.id}_{page + 1}"))
    if navigation:
        keyboard.append(navigation)
    keyboard.append(
        [
            InlineKeyboardButton(
                "✅ Hammasi keldi", callback_data=f"tall_{session.id}"
            ),
        ]
    )
    keyboard.append(
        [
            InlineKeyboardButton("🔍 Ko‘rib chiqish", callback_data=f"tconfirm_{session.id}"),
            InlineKeyboardButton("🏠 Guruh", callback_data=f"tgrp_{session.group_id}"),
        ]
    )
    return InlineKeyboardMarkup(keyboard)


def _attendance_text(session, rows, data, page=0) -> str:
    lines = [
        f"🗓 *{data['group_name']}* — {data['lesson_date']} {data['time_label']}",
        "",
        f"👥 {data['roster_size']} o'quvchi · ✅ {data['present']} · "
        f"⏰ {data['late']} · 📄 {data['excused']} · ❌ {data['absent']}",
    ]
    if data["unmarked"]:
        lines.append(f"⚠️ Belgilanmagan: {data['unmarked']}")
    lines.append("")
    start = page * _ATTENDANCE_PAGE_SIZE
    for index, row in enumerate(rows[start:start + _ATTENDANCE_PAGE_SIZE], start + 1):
        emoji = _STATUS_EMOJI.get(row["status"], "➖") if row["marked"] else "➖"
        lines.append(f"{index}. {row['name']} — {emoji} {row['status_label']}")
    if len(rows) > _ATTENDANCE_PAGE_SIZE:
        lines.append(f"Sahifa {page + 1} / {(len(rows) + _ATTENDANCE_PAGE_SIZE - 1) // _ATTENDANCE_PAGE_SIZE}")
    lines.append("")
    lines.append(_STATUS_LEGEND)
    return "\n".join(lines)


async def _render_attendance(update: Update, context, session) -> None:
    """Re-render the register with current statuses and live counts."""
    from apps.attendance.services import roster, summary

    rows = await _run_db(roster, session)
    data = await _run_db(summary, session)
    page_key = f"attendance_page_{session.id}"
    page = min(max(0, context.user_data.get(page_key, 0)), max(0, (len(rows) - 1) // _ATTENDANCE_PAGE_SIZE))
    context.user_data[page_key] = page
    await edit_or_reply(
        update,
        _attendance_text(session, rows, data, page),
        parse_mode="Markdown",
        reply_markup=_attendance_keyboard(session, rows, page),
    )


@require_role("TEACHER")
async def groups_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/groups — the teacher's assigned groups."""
    user = await _teacher_from_update(update)
    if not user:
        return
    from apps.attendance.services import teacher_groups

    groups = await _run_db(lambda: list(teacher_groups(user).order_by("name")))
    if not groups:
        await send_reply(
            update,
            "🏫 Sizga hali guruh biriktirilmagan. Administrator bilan bog'laning.",
            reply_markup=_persistent_menu_keyboard("teacher"),
        )
        return
    lines = ["🏫 *Guruhlaringiz*", ""]
    for index, group in enumerate(groups, 1):
        count = await _run_db(lambda g=group: g.students.filter(is_active=True).count())
        invite = getattr(group, "invite_code", "") or f"GR-{group.id}"
        lines.append(f"{index}. *{group.name}* (Kod: `#{invite}`) — {count} o'quvchi")
    lines.append("")
    lines.append("Guruhni tanlang 👇")
    await send_reply(
        update,
        "\n".join(lines),
        parse_mode="Markdown",
        reply_markup=_group_list_keyboard(groups),
    )


async def sinfxonalarim_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/sinfxonalarim or /ustozlarim — the student's enrolled groups and teachers."""
    user = await _run_db(lambda: _get_or_create_user(update))
    if not user:
        await send_reply(update, "Iltimos, avval /start buyrug'i orqali hisobingizni faollashtiring.")
        return

    from apps.courses.models import StudentGroup

    def _get_student_classrooms():
        grps = list(
            StudentGroup.objects.filter(
                students=user,
                status="active",
            ).select_related("teacher", "subject").order_by("name")
        )
        data = []
        for g in grps:
            t_name = g.teacher.get_full_name() or g.teacher.email
            data.append({
                "id": g.id,
                "name": g.name,
                "subject": getattr(g.subject, "name", "Fan") if g.subject else "Fan",
                "teacher": t_name,
            })
        return data

    classrooms = await _run_db(_get_student_classrooms)
    site_url = getattr(settings, "SITE_URL", "https://grandec.uz").rstrip("/")
    tma_url = f"{site_url}/tma/?tab=classroom"

    if not classrooms:
        msg = (
            "🏫 <b>Mening sinfxonalarim</b>\n\n"
            "Siz hozircha hech qaysi ustozingizning sinfxonasiga a'zo emassiz.\n\n"
            "ℹ️ <i>GRAND EDUCATION sinfxonalariga kirish faqat o'qituvchining taklif kodi "
            "(masalan: <code>GR-1234</code>) yoki shaxsiy taklif havolasi orqali amalga oshiriladi.</i>\n\n"
            "Agar ustozingizdan taklif kodi olgan bo'lsangiz, quyidagi tugma orqali kodni kiriting yoki Mini App'ga o'ting:"
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔑 Taklif kodini kiritish", callback_data="menu_join_group")],
            [InlineKeyboardButton("📱 Mini App (Sinfxonalar)", web_app=WebAppInfo(url=tma_url))],
        ])
        await send_reply(update, msg, parse_mode="HTML", reply_markup=kb)
        return

    lines = [f"🏫 <b>Mening sinfxonalarim ({len(classrooms)} ta)</b>\n"]
    for i, c in enumerate(classrooms, 1):
        lines.append(f"{i}. <b>{c['name']}</b> ({c['subject']})")
        lines.append(f"   👨‍🏫 Ustoz: <b>{c['teacher']}</b>\n")

    lines.append("<i>Ustozingiz bergan vazifalar va testlarni topshirish uchun Mini App'ni oching:</i>")
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📱 Sinfxona testlarini ochish", web_app=WebAppInfo(url=tma_url))],
        [InlineKeyboardButton("🔑 Yangi guruhga qo'shilish", callback_data="menu_join_group")],
    ])
    await send_reply(update, "\n".join(lines), parse_mode="HTML", reply_markup=kb)


async def _send_group_card(update: Update, context, user, group) -> None:
    """Group overview: roster, today's attendance, essay counts, invite code."""
    from apps.attendance.services import summary, today_session
    from apps.essays.group_reports import group_essay_summary

    count = await _run_db(lambda: group.students.filter(is_active=True).count())
    session = await _run_db(today_session, group)
    if session is not None:
        data = await _run_db(summary, session)
        attendance_line = (
            f"✅ {data['present']} · ⏰ {data['late']} · 📄 {data['excused']} · "
            f"❌ {data['absent']}"
            + (f" · ⚠️ belgilanmagan: {data['unmarked']}" if data["unmarked"] else "")
        )
    else:
        attendance_line = "Bugun davomat olinmagan."
    essays = await _run_db(group_essay_summary, group)
    def _assigned_tests():
        tests = group.assigned_tests.filter(is_active=True).order_by("title", "id")
        return tests.count(), list(tests.values_list("title", flat=True)[:5])

    assigned_count, assigned_titles = await _run_db(_assigned_tests)

    invite_code = getattr(group, "invite_code", "") or f"GR-{group.id}"
    text = (
        f"🏫 *{group.name}*\n\n"
        f"📌 Taklif kodi: `#{invite_code}`\n"
        f"_(O'quvchilar botga `#{invite_code}` deb yozsa, avtomatik guruhga qo'shiladi)_\n\n"
        f"👥 O'quvchilar soni: *{count} nafar*\n"
        f"📚 Biriktirilgan testlar: *{assigned_count} ta*\n"
        f"🗓 Bugungi davomat: {attendance_line}\n"
        f"📝 Esse — baholangan: *{essays['graded']}*, kutilmoqda: "
        f"*{essays['pending']}*, topshirilmagan: *{essays['not_submitted']}*"
    )
    if assigned_titles:
        from telegram.helpers import escape_markdown

        text += "\n\n📚 *Guruh testlari:*\n" + "\n".join(
            f"• {escape_markdown(title, version=1)}" for title in assigned_titles
        )
        if assigned_count > len(assigned_titles):
            text += f"\nYana {assigned_count - len(assigned_titles)} ta test."
    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📝 Test biriktirish", callback_data=f"taslist_{group.id}")],
            [
                InlineKeyboardButton(
                    "🗓 Davomat olish", callback_data=f"tatt_{group.id}"
                ),
                InlineKeyboardButton(
                    "💳 To'lov holati", callback_data=f"ttuition_{group.id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    "👥 O'quvchilar va BMB", callback_data=f"tstu_{group.id}"
                ),
                InlineKeyboardButton("📚 Uyga vazifa", callback_data=f"thw_{group.id}"),
            ],
            [
                InlineKeyboardButton(
                    "📊 Excel hisobot (.xlsx)", callback_data=f"texcel_{group.id}"
                ),
                InlineKeyboardButton(
                    "📄 PDF hisobot (2 sahifa)", callback_data=f"tpdf_{group.id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    "📝 Esse natijalari", callback_data=f"ters_{group.id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    "📈 Davomat hisoboti", callback_data=f"trpt_{group.id}"
                ),
                InlineKeyboardButton(
                    "🏆 Guruhlar reytingi", callback_data="tgrpleaderboard"
                ),
            ],
            [
                InlineKeyboardButton(
                    "📋 Taklif kodini ulashish",
                    url=f"https://t.me/share/url?url=%23{invite_code}&text={group.name}+guruhimizga+qo%27shiling!",
                ),
            ],
            [InlineKeyboardButton("🔙 Guruhlarim", callback_data="tgrplist")],
        ]
    )
    await edit_or_reply(update, text, parse_mode="Markdown", reply_markup=keyboard)


NEWMOCK_SUBJECT_ICONS = {
    "uzbek": "🇺🇿",
    "chemistry": "🧪",
    "biology": "🧬",
    "law": "⚖️",
    "english": "🇬🇧",
}


def _newmock_subject_keyboard() -> InlineKeyboardMarkup:
    """Subject chooser for the /newmock wizard — all 5 subjects are equal choices."""
    from apps.tests.mock_service import MOCK_SUBJECT_LABELS, MOCK_SUBJECTS

    buttons: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for subj in MOCK_SUBJECTS:
        icon = NEWMOCK_SUBJECT_ICONS.get(subj, "📘")
        row.append(
            InlineKeyboardButton(
                f"{icon} {MOCK_SUBJECT_LABELS[subj]}", callback_data=f"nm_subj_{subj}"
            )
        )
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")])
    return InlineKeyboardMarkup(buttons)


def _newmock_mode_keyboard(subject: str) -> InlineKeyboardMarkup:
    """RASH toggle step for the 4 RASH subjects (uzbek, chemistry, biology, law)."""
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "⚡ 1PL RASH (T = 50 + 10θ · A+…C)",
                    callback_data=f"nm_mode_{subject}_rash",
                )
            ],
            [
                InlineKeyboardButton(
                    "📝 Oddiy mock (xom foiz)",
                    callback_data=f"nm_mode_{subject}_plain",
                )
            ],
            [InlineKeyboardButton("🔙 Fan tanlash", callback_data="nm_subj_back")],
        ]
    )


def _newmock_mode_label(subject: str, enable_rash: bool) -> str:
    if subject == "english":
        return "IELTS / CEFR mock"
    if enable_rash:
        return "1PL RASH (T = 50 + 10θ · A+…C)"
    return "Oddiy mock (xom foiz)"


def _newmock_keys_prompt(subject: str, enable_rash: bool) -> str:
    from apps.tests.mock_service import mock_subject_label

    label = mock_subject_label(subject)
    return (
        f"✅ Fan: *{label}*\n"
        f"🎯 Rejim: *{_newmock_mode_label(subject, enable_rash)}*\n\n"
        "Endi javoblar kalitini yuboring:\n"
        "`1a2b3c4d5a...40b` yoki `1:A, 2:B, 3:C...` yoki `ABCDABCD...`\n\n"
        "Bekor qilish: /cancel"
    )


def _newmock_created_text(res: dict) -> str:
    from apps.tests.mock_service import mock_subject_label

    subject = res.get("subject", "uzbek")
    label = mock_subject_label(subject)
    enable_rash = bool(res.get("enable_rash"))
    code = res["mock_code"]
    return (
        f"✅ *Mock sessiya muvaffaqiyatli yaratildi!*\n\n"
        f"📚 Fan: *{label}*\n"
        f"🎯 Rejim: *{_newmock_mode_label(subject, enable_rash)}*\n"
        f"📌 Test kodi: `{code}`\n"
        f"🔢 Savollar: *{res['total_questions']} ta*\n"
        f"⏱ Vaqt: *{res['time_limit_minutes']} daqiqa*\n\n"
        f"O'quvchilaringizga ushbu kodni yuboring:\n"
        f"👉 O'quvchi botga `{code}` deb yozsa, darhol test boshlanadi!"
    )


async def new_test_smart_paste_prompt(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Prompt teacher to create tests via Smart Paste (WebApp) or /newmock (5 subjects + RASH)."""
    from django.conf import settings as _settings

    _site_url = getattr(_settings, "SITE_URL", "https://grandec.uz").rstrip("/")
    text = (
        "📝 *YANGI MOCK TEST — /newmock (5 FAN)*\n\n"
        "1️⃣ *Fanни tanlang* — quyidagi tugmalardan biri:\n"
        "• 🇺🇿 Ona tili, 🧪 Kimyo, 🧬 Biologiya, ⚖️ Huquq — *1PL RASH* yoki oddiy mock\n"
        "• 🇬🇧 Ingliz tili — IELTS / CEFR mock\n\n"
        "2️⃣ *Javoblar kalitini yuboring:*\n"
        "`/newmock 1a2b3c4d5a...40b` — Ona tili (odatiy)\n"
        "`/newmock kimyo 1a2b3c4d...` — Kimyo\n"
        "`/newmock kimyo rash 1a2b3c4d...` — Kimyo · 1PL RASH\n"
        "`/newmock english 1a2b3c4d...` — Ingliz tili\n\n"
        "Yoki Web-kabinetda Smart Paste orqali test yarating 👇"
    )
    buttons = InlineKeyboardMarkup(
        [
            *_newmock_subject_keyboard().inline_keyboard[:-1],
            [
                InlineKeyboardButton(
                    "⚡️ Web-kabinetda test yaratish (Smart Paste)",
                    url=f"{_site_url}/panel/tests/new",
                )
            ],
            [
                InlineKeyboardButton(
                    "🌐 Brauzerda ochish", url=f"{_site_url}/panel/tests/new"
                ),
                InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main"),
            ],
        ]
    )
    await send_reply(update, text, parse_mode="Markdown", reply_markup=buttons)


@require_role("TEACHER")
async def newmock_subject_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, subject: str = ""
) -> None:
    """Step 1 of /newmock: pick the subject (5 subjects); RASH subjects ask for the RASH toggle next."""
    from apps.tests.mock_service import (
        MOCK_SUBJECTS,
        RASH_SUBJECTS,
        mock_subject_label,
    )

    subject = (subject or "").strip().lower()
    if subject in ("", "back"):
        for key in ("awaiting_newmock_keys", "newmock_subject", "newmock_rash"):
            context.user_data.pop(key, None)
        await send_reply(
            update,
            "📝 *YANGI MOCK TEST — /newmock*\n\nQaysi fan uchun mock test yaratamiz?",
            parse_mode="Markdown",
            reply_markup=_newmock_subject_keyboard(),
        )
        return
    if subject not in MOCK_SUBJECTS:
        await send_reply(
            update,
            "⚠️ Noma'lum fan tanlandi. Qaytadan tanlang.",
            reply_markup=_newmock_subject_keyboard(),
        )
        return

    label = mock_subject_label(subject)
    if subject in RASH_SUBJECTS:
        # Step 2: choose between 1PL RASH (enable_rash=True) and a plain mock.
        context.user_data.pop("awaiting_newmock_keys", None)
        await send_reply(
            update,
            f"📚 Fan: *{label}*\n\nBaholash rejimini tanlang:",
            parse_mode="Markdown",
            reply_markup=_newmock_mode_keyboard(subject),
        )
        return

    # English: graded with IELTS/CEFR bands — no RASH toggle; ask for the key right away.
    context.user_data["awaiting_newmock_keys"] = True
    context.user_data["newmock_subject"] = subject
    context.user_data["newmock_rash"] = False
    await send_reply(
        update, _newmock_keys_prompt(subject, False), parse_mode="Markdown"
    )


@require_role("TEACHER")
async def newmock_mode_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    subject: str = "",
    mode: str = "plain",
) -> None:
    """Step 2 of /newmock: choose RASH (enable_rash=True) or plain mock, then wait for keys."""
    from apps.tests.mock_service import RASH_SUBJECTS, mock_subject_label

    subject = (subject or "").strip().lower()
    if subject not in RASH_SUBJECTS:
        await send_reply(
            update,
            "⚠️ RASH rejimi faqat Ona tili, Kimyo, Biologiya va Huquq fanlari uchun mavjud.",
            reply_markup=_newmock_subject_keyboard(),
        )
        return
    enable_rash = (mode or "").strip().lower() == "rash"
    context.user_data["awaiting_newmock_keys"] = True
    context.user_data["newmock_subject"] = subject
    context.user_data["newmock_rash"] = enable_rash
    await send_reply(
        update,
        f"📚 Fan: *{mock_subject_label(subject)}*\n\n"
        + _newmock_keys_prompt(subject, enable_rash),
        parse_mode="Markdown",
    )


async def web_cabinet_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Direct link and WebApp for teacher web cabinet."""
    from django.conf import settings as _settings

    _site_url = getattr(_settings, "SITE_URL", "https://grandec.uz").rstrip("/")
    text = (
        "🌐 *GRAND EDUCATION O'QITUVCHI KABINETI*\n\n"
        "Veb-kabinet orqali barcha imkoniyatlardan keng foydalaning:\n"
        "• 📝 Yangi testlar yaratish (Smart Paste)\n"
        "• 👥 Guruhlar, talabalar va davomat jurnali\n"
        "• 📊 Monitoring va Excel hisobotlar\n"
        "• 💳 O'quvchilar kurs to'lovlari hisobi\n\n"
        "Quyidagi tugmalar orqali kabinetga o'ting 👇"
    )
    buttons = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🌐 Veb-kabinetga kirish", url=f"{_site_url}/dashboard"
                ),
            ],
            [
                InlineKeyboardButton(
                    "📱 Mini App orqali ochish", web_app={"url": f"{_site_url}/tma/"}
                ),
                InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main"),
            ],
        ]
    )
    await send_reply(update, text, parse_mode="Markdown", reply_markup=buttons)


@require_role("TEACHER")
async def newmock_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Create a mock test from answer keys or open the 5-subject /newmock wizard.

    Command shapes:
      /newmock                          → interactive wizard (subject → RASH toggle → keys)
      /newmock 1a2b3c4d...              → Ona tili, plain mock (backward compatible)
      /newmock kimyo 1a2b3c4d...        → Kimyo, plain mock
      /newmock kimyo rash 1a2b3c4d...   → Kimyo, 1PL RASH (enable_rash=True)
      /newmock english 1a2b3c4d...      → Ingliz tili (IELTS/CEFR) mock
    """
    try:
        args = getattr(context, "args", None) or []
        if not args:
            # No keys yet → interactive wizard: subject → (RASH toggle) → keys.
            await new_test_smart_paste_prompt(update, context)
            return

        from apps.tests.mock_service import create_quick_mock, parse_newmock_args

        subject, enable_rash, key_str = parse_newmock_args(
            " ".join(str(a) for a in args)
        )
        if not key_str:
            await new_test_smart_paste_prompt(update, context)
            return

        user = await _get_or_create_user_async(update)
        res = await _run_db(
            create_quick_mock,
            user,
            key_str,
            subject=subject,
            enable_rash=enable_rash,
        )
        await send_reply(update, _newmock_created_text(res), parse_mode="Markdown")
    except Exception as e:
        logger.exception("Error in newmock_handler: %s", e)
        await send_reply(
            update,
            f"⚠️ Mock test yaratishda xatolik: {e}\n\n"
            "Format: `/newmock [fan] [rash] <kalitlar>`\n"
            "Masalan: `/newmock kimyo rash 1a2b3c4d...` yoki `/newmock 1a2b3c4d...`",
            parse_mode="Markdown",
        )


async def _send_group_excel_document(
    update: Update, context: ContextTypes.DEFAULT_TYPE, group
) -> None:
    """Generate and send an Excel document (.xlsx) for a student group."""
    try:
        from apps.courses.group_service import export_group_to_excel, report_filename
        import io

        excel_bytes = await _run_db(export_group_to_excel, group)
        f = io.BytesIO(excel_bytes)
        filename = report_filename(group, "xlsx")
        f.name = filename
        chat_id = (
            update.effective_chat.id if update.effective_chat else update.effective_user.id
        )
        await context.bot.send_document(
            chat_id=chat_id,
            document=f,
            filename=filename,
            caption=f"📊 *{group.name}* guruhi o'quvchilari natijalari va monitoring hisoboti (Excel .xlsx).",
            parse_mode="Markdown",
        )
    except Exception as exc:
        logger.exception("Error sending group excel: %s", exc)
        await send_reply(
            update,
            f"⚠️ *{group.name}* guruhi hisobotini tayyorlashda qisqa uzilish yuz berdi. "
            "Veb-kabinet orqali ham yuklab olishingiz mumkin:\nhttps://grandec.uz/groups",
            parse_mode="Markdown",
        )


@require_role("TEACHER")
async def teacher_excel_report_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Send student report in Excel format for teacher groups."""
    try:
        user = await _get_or_create_user_async(update)
        from apps.attendance.services import teacher_groups

        groups = await _run_db(lambda: list(teacher_groups(user).order_by("name")))
        if not groups:
            await send_reply(
                update,
                "🏫 Sizga hali guruh biriktirilmagan. Excel hisobot olish uchun avval veb-kabinetda guruh yarating yoki administratorga murojaat qiling.\n\n"
                "👉 Guruhlar kabineti: https://grandec.uz/groups",
                reply_markup=_persistent_menu_keyboard("teacher"),
            )
            return

        if len(groups) == 1:
            group = groups[0]
            await _send_group_excel_document(update, context, group)
            return

        buttons = [
            [InlineKeyboardButton(f"📊 {g.name} (Excel)", callback_data=f"texcel_{g.id}")]
            for g in groups
        ]
        buttons.append([InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")])
        await send_reply(
            update,
            "📊 Qaysi guruhingiz hisobotini Excel formatida yuklab olmoqchisiz?",
            reply_markup=InlineKeyboardMarkup(buttons),
        )
    except Exception as exc:
        logger.exception("Error in teacher_excel_report_handler: %s", exc)
        await send_reply(
            update,
            "📊 Excel hisobot tayyorlashda qisqa uzilish yuz berdi. "
            "Hisobotni veb-kabinet orqali yuklab olishingiz mumkin: https://grandec.uz/groups",
            reply_markup=_persistent_menu_keyboard("teacher"),
        )


@require_role("TEACHER")
async def teacher_group_excel_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, group_id: int
) -> None:
    """Handle texcel_<id> callback to export excel."""
    query = update.callback_query
    user = await _get_or_create_user_async(update)
    group = await _load_managed_group(user, group_id)
    if not group:
        if query:
            from .bot_i18n import bt

            await query.answer(bt("assignment_group_missing"), show_alert=True)
        return

    if query:
        await query.answer("Excel hisobot tayyorlanmoqda...")
    await _send_group_excel_document(update, context, group)


async def _send_group_pdf_document(
    update: Update, context: ContextTypes.DEFAULT_TYPE, group
) -> None:
    """Generate and send the 2-Page Uzbek PDF Group Report (Zero-Disk in-memory BytesIO)."""
    buf = None
    try:
        import io
        from apps.courses.group_service import export_group_to_pdf, report_filename

        pdf_bytes = await _run_db(export_group_to_pdf, group)
        buf = io.BytesIO(pdf_bytes)
        filename = report_filename(group, "pdf")
        buf.name = filename
        chat_id = (
            update.effective_chat.id if update.effective_chat else update.effective_user.id
        )
        await context.bot.send_document(
            chat_id=chat_id,
            document=buf,
            filename=filename,
            caption=f"📄 *{group.name}* guruhi 2 sahifali tahliliy PDF hisoboti (KPI + savollar grafigi).",
            parse_mode="Markdown",
        )
    except Exception as exc:
        from .bot_i18n import bt

        logger.exception("Error sending group pdf: %s", exc)
        await send_reply(
            update,
            bt("group_pdf_error", group=group.name),
            parse_mode="Markdown",
        )
    finally:
        if buf is not None:
            buf.close()


@require_role("TEACHER")
async def teacher_group_pdf_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, group_id: int
) -> None:
    """Handle tpdf_<id> callback with strict teacher group ownership."""
    query = update.callback_query
    user = await _get_or_create_user_async(update)
    group = await _load_managed_group(user, group_id)
    if not group:
        if query:
            from .bot_i18n import bt

            await query.answer(bt("assignment_group_missing"), show_alert=True)
        return
    if query:
        await query.answer("2 sahifali PDF hisobot tayyorlanmoqda...")
    await _send_group_pdf_document(update, context, group)


@require_role("TEACHER")
async def create_group_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Create a new group via /create_group <name> or start interactive name input."""
    user = await _teacher_from_update(update)
    if not user:
        return
    args = context.args or []
    if args:
        name = " ".join(args).strip()
        from apps.courses.models import StudentGroup

        grp = await _run_db(
            lambda: StudentGroup.objects.create(teacher=user, name=name)
        )
        invite_code = grp.invite_code or f"GR-{grp.id}"
        await update.message.reply_text(
            f"✅ *Yangi guruh muvaffaqiyatli ochildi!*\n\n"
            f"🏫 Guruh nomi: *{grp.name}*\n"
            f"📌 Taklif kodi: `#{invite_code}`\n\n"
            f"O'quvchilaringizga ushbu kodni yuboring. O'quvchi botga `#{invite_code}` deb yozishi "
            f"bilanoq guruhga qo'shiladi va unga avtomatik PRO tarifi beriladi!",
            parse_mode="Markdown",
            reply_markup=_persistent_menu_keyboard("teacher"),
        )
        return

    context.user_data["awaiting_create_group"] = True
    await update.message.reply_text(
        "🏫 *Yangi guruh ochish*\n\n"
        "Iltimos, ochmoqchi bo'lgan guruhingiz nomini yozing:\n"
        "Masalan: `10-A Ona tili` yoki `Milliy Sertifikat Intensive`",
        parse_mode="Markdown",
    )


async def _tuition_group_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, group_id: int
) -> None:
    """Show tuition billing status for students in the group with one-click payment toggle."""
    user = await _teacher_from_update(update)
    if not user:
        return
    group = await _load_managed_group(user, group_id)
    if not group:
        await edit_or_reply(update, "🏫 Guruh topilmadi yoki sizga tegishli emas.")
        return

    from datetime import date
    from apps.tuition.models import StudentTuition

    def _sync_and_get_tuition(grp):
        students = list(
            grp.students.filter(is_active=True).order_by("first_name", "last_name")
        )
        today = date.today()
        due_date = date(today.year, today.month, 20)
        recs = []
        for s in students:
            rec, _ = StudentTuition.objects.get_or_create(
                student=s,
                group=grp,
                due_date=due_date,
                defaults={
                    "monthly_fee": 400000,
                    "status": StudentTuition.Status.PENDING,
                },
            )
            recs.append(rec)
        return recs

    records = await _run_db(_sync_and_get_tuition, group)
    lines = [
        f"💳 *{group.name} — Oylik to'lovlar holati*",
        f"Standart oylik to'lov: *400 000 so'm* · Muddati: *20-sana*\n",
    ]

    unpaid_buttons = []
    paid_count = 0
    pending_count = 0

    for idx, tuit in enumerate(records, 1):
        s_name = tuit.student.get_full_name() or tuit.student.email
        fee_str = f"{tuit.monthly_fee:,}".replace(",", " ")
        if tuit.status == StudentTuition.Status.PAID:
            paid_count += 1
            lines.append(f"{idx}. *{s_name}* — {fee_str} so'm ✅ *(To'langan)*")
        else:
            pending_count += 1
            lines.append(f"{idx}. *{s_name}* — {fee_str} so'm ❌ *(Qarzdor)*")
            unpaid_buttons.append(
                [
                    InlineKeyboardButton(
                        f"✅ To'landi: {s_name[:18]}",
                        callback_data=f"tuitpay_{tuit.id}",
                    )
                ]
            )

    lines.append(f"\n📊 *Jami:* {paid_count} to'langan, {pending_count} qarzdor.")
    if pending_count > 0:
        lines.append("Quyidagi tugma orqali to'lovni 1-bosishda tasdiqlang 👇")

    keyboard_rows = unpaid_buttons[:8]
    keyboard_rows.append(
        [
            InlineKeyboardButton("🔄 Yangilash", callback_data=f"ttuition_{group.id}"),
            InlineKeyboardButton("🏠 Guruh", callback_data=f"tgrp_{group.id}"),
        ]
    )
    await edit_or_reply(
        update,
        "\n".join(lines),
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
    )


async def _tuition_mark_paid_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, tuition_id: int
) -> None:
    """One-click payment confirmation by teacher with automatic student & parent notice."""
    query = update.callback_query
    from apps.tuition.models import StudentTuition
    from apps.accounts.models import ParentStudentRelation
    from apps.notifications.services.telegram_service import TelegramService

    def _mark_paid(t_id):
        tuit = (
            StudentTuition.objects.select_related("student", "group")
            .filter(id=t_id)
            .first()
        )
        if not tuit:
            return None
        tuit.mark_paid()
        return tuit

    tuit = await _run_db(_mark_paid, tuition_id)
    if not tuit:
        if query:
            await query.answer("To'lov yozuvi topilmadi.", show_alert=True)
        return

    student = tuit.student
    student_name = student.get_full_name() or student.email
    group_name = tuit.group.name
    fee_str = f"{tuit.monthly_fee:,}".replace(",", " ")

    if query:
        await query.answer(f"✅ {student_name} to'lovi tasdiqlandi!", show_alert=True)

    alert_text = (
        f"🎉 <b>To'lovingiz tasdiqlandi!</b>\n\n"
        f"Hurmatli <b>{student_name}</b>, ustozingiz <b>{group_name}</b> kursi uchun "
        f"oylik to'lovingizni (<b>{fee_str} so'm</b>) qabul qildi va tasdiqladi. Rahmat!\n\n"
        f"<i>GRAND EDUCATION</i>"
    )
    student_tg = getattr(student, "telegram_chat_id", None) or getattr(
        student, "telegram_id", None
    )
    if student_tg:
        try:
            TelegramService.send_message(
                chat_id=student_tg, text=alert_text, parse_mode="HTML"
            )
        except Exception:
            pass

    parent_rels = await _run_db(
        lambda: list(
            ParentStudentRelation.objects.filter(
                student=student, is_verified=True, parent_telegram_id__isnull=False
            )
        )
    )
    parent_alert_text = (
        f"🎉 <b>Hurmatli ota-ona!</b>\n\n"
        f"Farzandingiz <b>{student_name}</b>ning <b>{group_name}</b> kursi uchun oylik to'lovi (<b>{fee_str} so'm</b>) "
        f"ustoz tomonidan qabul qilindi va tasdiqlandi.\n\n"
        f"<i>GRAND EDUCATION Smart Monitoring</i>"
    )
    for rel in parent_rels:
        try:
            TelegramService.send_message(
                chat_id=rel.parent_telegram_id,
                text=parent_alert_text,
                parse_mode="HTML",
            )
        except Exception:
            pass

    await _tuition_group_callback(update, context, tuit.group_id)


async def group_leaderboard_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Show learning center groups leaderboard based on average test scores."""
    from apps.courses.models import StudentGroup
    from apps.results.models import Result
    from django.db.models import Avg

    def _calc_leaderboard():
        groups = StudentGroup.objects.all().prefetch_related("students")
        board = []
        for g in groups:
            st_ids = list(
                g.students.filter(is_active=True).values_list("id", flat=True)
            )
            if not st_ids:
                continue
            avg_res = Result.objects.filter(student_id__in=st_ids).aggregate(
                avg=Avg("percentage")
            )["avg"]
            avg_pct = round(float(avg_res), 1) if avg_res else 0.0
            board.append(
                {
                    "group_name": g.name,
                    "teacher_name": g.teacher.get_full_name() or g.teacher.email,
                    "students_count": len(st_ids),
                    "avg_pct": avg_pct,
                }
            )
        board.sort(key=lambda x: x["avg_pct"], reverse=True)
        return board[:10]

    board = await _run_db(_calc_leaderboard)
    lines = [
        "🏆 *GRAND EDUCATION — GURUHLAR REYTINGI*",
        "Markazning eng yuqori o'zlashtirishga ega TOP-10 guruhlari:\n",
    ]
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    for i, item in enumerate(board):
        m = medals[i] if i < len(medals) else f"{i + 1}."
        from apps.tests.bmb_grading import calculate_bmb_grade

        grade = calculate_bmb_grade(item["avg_pct"])["grade"]
        lines.append(
            f"{m} *{item['group_name']}* — *{item['avg_pct']}%* (BMB: {grade})\n"
            f"   👨‍🏫 Ustoz: {item['teacher_name']} · {item['students_count']} o'quvchi\n"
        )
    if not board:
        lines.append("Hozircha guruhlar statistikasi shakllanmagan.")

    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("🔙 Guruhlarim", callback_data="tgrplist")]]
    )
    await edit_or_reply(
        update, "\n".join(lines), parse_mode="Markdown", reply_markup=keyboard
    )


@require_role("TEACHER")
async def export_group_report_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Export group report to Excel immediately via /export_group_report."""
    user = await _teacher_from_update(update)
    if not user:
        return
    from apps.attendance.services import teacher_groups

    groups = await _run_db(lambda: list(teacher_groups(user).order_by("name")))
    if not groups:
        await update.message.reply_text("Sizga tegishli guruh topilmadi.")
        return

    args = context.args or []
    target_group = None
    if args:
        try:
            raw_id = args[0].replace("#", "").replace("GR-", "").strip()
            gid = int(raw_id)
            target_group = next((g for g in groups if g.id == gid), None)
        except ValueError:
            pass
    if not target_group and len(groups) == 1:
        target_group = groups[0]

    if target_group:
        await update.message.reply_text(
            f"📊 *{target_group.name}* guruhi bo'yicha Excel hisobot tayyorlanmoqda...",
            parse_mode="Markdown",
        )
        await _send_group_excel_document(update, context, target_group)
    else:
        buttons = [
            [
                InlineKeyboardButton(
                    f"📊 {g.name} (Excel)", callback_data=f"texcel_{g.id}"
                )
            ]
            for g in groups
        ]
        await update.message.reply_text(
            "📊 *Qaysi guruhingiz hisobotini Excelda yuklamoqchisiz?*",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(buttons),
        )


async def _homework_group_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, group_id: int
) -> None:
    """Show homework assignments for the group."""
    user = await _teacher_from_update(update)
    if not user:
        return
    group = await _load_managed_group(user, group_id)
    if not group:
        await edit_or_reply(update, "🏫 Guruh topilmadi yoki sizga tegishli emas.")
        return

    from apps.courses.models import Homework

    def _get_hws():
        return list(Homework.objects.filter(group=group).order_by("-created_at")[:5])

    hws = await _run_db(_get_hws)
    lines = [f"📚 *{group.name} — Uyga vazifalar*", ""]
    if not hws:
        lines.append("Ushbu guruhga hali uyga vazifa berilmagan.\n")
        lines.append("Yangi vazifa berish uchun: `/new_homework <vazifa matni>`")
    else:
        for idx, hw in enumerate(hws, 1):
            due_str = hw.due_date.strftime("%d.%m.%Y %H:%M")
            lines.append(f"{idx}. *{hw.title}*\n   ⏰ Muddat: *{due_str}*\n")

    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "➕ Yangi vazifa berish", callback_data=f"thwadd_{group.id}"
                )
            ],
            [InlineKeyboardButton("🏠 Guruh", callback_data=f"tgrp_{group.id}")],
        ]
    )
    await edit_or_reply(
        update, "\n".join(lines), parse_mode="Markdown", reply_markup=keyboard
    )


@require_role("TEACHER")
async def new_homework_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Create a homework assignment for the group: /new_homework <vazifa nomi>."""
    user = await _teacher_from_update(update)
    if not user:
        return
    from apps.attendance.services import teacher_groups

    groups = await _run_db(lambda: list(teacher_groups(user).order_by("name")))
    if not groups:
        await update.message.reply_text("Sizga tegishli guruh topilmadi.")
        return

    args = context.args or []
    if not args:
        await update.message.reply_text(
            "📚 *Uyga vazifa berish:*\n\n"
            "Quyidagi formatda yozing:\n"
            "`/new_homework 44-rasmiy Mock test va Esse tahlili`\n\n"
            "Muddat avtomatik ravishda 3 kun qilib belgilanadi va guruhdagi barcha o'quvchilarga Telegram orqali xabar boradi.",
            parse_mode="Markdown",
        )
        return

    hw_title = " ".join(args).strip()
    target_group = groups[0]  # Birinchi guruh

    from apps.courses.models import Homework
    from django.utils import timezone
    from datetime import timedelta
    from apps.notifications.services.telegram_service import TelegramService

    def _create_hw():
        due_date = timezone.now() + timedelta(days=3)
        hw = Homework.objects.create(
            group=target_group,
            title=hw_title,
            due_date=due_date,
            created_by=user,
        )
        students = list(target_group.students.filter(is_active=True))
        return hw, students

    hw, students = await _run_db(_create_hw)
    due_str = hw.due_date.strftime("%d.%m.%Y %H:%M")

    # O'quvchilarga xabar tarqatish
    notify_text = (
        f"📚 <b>Yangi uyga vazifa berildi!</b>\n\n"
        f"🏫 Guruh: <b>{target_group.name}</b>\n"
        f"📌 Vazifa: <b>{hw.title}</b>\n"
        f"⏰ Topshirish muddati (Deadline): <b>{due_str}</b>\n\n"
        f"<i>Vazifani o'z vaqtida bajarishingizni so'raymiz!</i>"
    )
    for s in students:
        s_tg = getattr(s, "telegram_chat_id", None) or getattr(s, "telegram_id", None)
        if s_tg:
            try:
                TelegramService.send_message(
                    chat_id=s_tg, text=notify_text, parse_mode="HTML"
                )
            except Exception:
                pass

    await update.message.reply_text(
        f"✅ *Uyga vazifa muvaffaqiyatli berildi!*\n\n"
        f"🏫 Guruh: *{target_group.name}*\n"
        f"📌 Vazifa: *{hw.title}*\n"
        f"⏰ Topshirish muddati: *{due_str}*\n"
        f"👥 *{len(students)} nafar* o'quvchiga eslatma yuborildi.",
        parse_mode="Markdown",
        reply_markup=_persistent_menu_keyboard("teacher"),
    )


@require_role("TEACHER")
async def teacher_test_bank_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Show test bank for teachers."""
    from django.conf import settings as _settings

    site_url = getattr(_settings, "SITE_URL", "https://grandec.uz").rstrip("/")
    from apps.tests.models import Test

    test_count = await _run_db(lambda: Test.objects.filter(is_active=True).count())
    text = (
        f"📚 *TESTLAR BAZASI (GRAND EDUCATION)*\n\n"
        f"Tizimda jami faol testlar: *{test_count} ta*\n\n"
        f"Siz Fast CBT Mini App orqali barcha testlar savollarini ko'rishingiz "
        f"yoki yangi testlar tuzishingiz mumkin 👇"
    )
    buttons = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "📱 Fast CBT Testlar", web_app={"url": f"{site_url}/tma/?tab=tests"}
                )
            ],
            [
                InlineKeyboardButton(
                    "🌐 Web Testlar Banki", url=f"{site_url}/dashboard/"
                )
            ],
            [InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")],
        ]
    )
    await send_reply(update, text, parse_mode="Markdown", reply_markup=buttons)


@require_role("TEACHER")
async def teacher_profile_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Show teacher profile and statistics."""
    user = await _get_or_create_user_async(update)
    from apps.attendance.services import teacher_groups

    groups = await _run_db(lambda: list(teacher_groups(user)))
    group_count = len(groups)
    total_students = await _run_db(
        lambda: sum(g.students.filter(is_active=True).count() for g in groups)
    )
    from apps.tests.models import Test

    my_tests = await _run_db(lambda: Test.objects.filter(course__teacher=user).count())

    name = user.get_full_name() or user.first_name or "Ustoz"
    text = (
        f"👨‍🏫 *O'QITUVCHI SHAXSIY KABINETI*\n\n"
        f"👤 Ustoz: *{name}*\n"
        f"🎭 Rol: *O'qituvchi (TEACHER)*\n"
        f"🆔 Telegram ID: `{user.telegram_chat_id}`\n\n"
        f"📊 *Faoliyat statistikasi:*\n"
        f"• 🏫 Biriktirilgan guruhlar: *{group_count} ta*\n"
        f"• 👥 Jami o'quvchilar: *{total_students} nafar*\n"
        f"• 📝 Mualliflik testlari: *{my_tests} ta*\n"
    )
    buttons = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("👥 Guruhlarim", callback_data="tgrplist")],
            [
                InlineKeyboardButton(
                    "📝 Yangi Mock yaratish", callback_data="menu_teacher_newmock"
                )
            ],
            [InlineKeyboardButton("🔙 Bosh menyu", callback_data="menu_main")],
        ]
    )
    await send_reply(update, text, parse_mode="Markdown", reply_markup=buttons)


# ---------------------------------------------------------------------------
# First-Time Onboarding & Role Selection Callbacks
# ---------------------------------------------------------------------------


async def role_select_student_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Callback when a new user selects '🎓 Men o'quvchiman'."""
    query = update.callback_query
    if query:
        try:
            await query.answer()
        except Exception:
            pass

    user = await _get_or_create_user_async(update)
    if not user:
        return

    def _set_student():
        from apps.accounts.models import User as UserModel

        user.role = UserModel.Role.STUDENT
        user.save(update_fields=["role"])

    await _run_db(_set_student)

    welcome = (
        f"Salom, *{user.first_name}*! 👋\n\n"
        f"🎓 *Ona Tili & Adabiyot* — Ta'lim platformasining rasmiy boti.\n\n"
        f"Siz muvaffaqiyatli *O'quvchi* sifatida ro'yxatdan o'tdingiz!\n\n"
        f"Bu yerda:\n"
        f"• ✍️ *Esse yozish* (AI baholaydi, takomillashtiradi)\n"
        f"• 🧠 *Telegram Quiz* va testlar topshirish\n"
        f"• ⚔️ *Arena 1v1* duellarida bellashish\n"
        f"• 📜 *Sertifikatlarni* to'g'ridan-to'g'ri PDF yuklab olish\n"
        f"• 📊 To'lov va davomat monitoringi\n\n"
        f"Quyidagi menyudan kerakli bo'limni tanlang 👇"
    )
    if query:
        try:
            await query.edit_message_text(
                welcome,
                parse_mode="Markdown",
                reply_markup=_student_main_menu_keyboard(),
            )
        except Exception:
            pass
        if query.message:
            await query.message.reply_text(
                "Quyidagi menyu tugmalaridan foydalanishingiz mumkin 👇",
                reply_markup=_persistent_menu_keyboard("student"),
            )


async def role_select_teacher_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Callback when a user selects '👨‍🏫 Men o'qituvchiman'."""
    query = update.callback_query
    if query:
        try:
            await query.answer()
        except Exception:
            pass

    await _get_or_create_user_async(update)
    tg_user = update.effective_user

    from django.conf import settings as _settings

    admin_id = int(getattr(_settings, "ADMIN_TELEGRAM_ID", 0))
    # Notify admin
    try:
        tg_uname = tg_user.username or "yo'q"
        await context.bot.send_message(
            chat_id=admin_id,
            text=(
                f"👨‍🏫 <b>Yangi o'qituvchi arizasi!</b>\n\n"
                f"👤 Ism: <b>{tg_user.first_name} {tg_user.last_name or ''}</b>\n"
                f"🆔 Telegram ID: <code>{tg_user.id}</code>\n"
                f"📱 Username: @{tg_uname}\n\n"
                f"Ushbu foydalanuvchini o'qituvchi sifatida tasdiqlaysizmi?"
            ),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "✅ Tasdiqlash", callback_data=f"adm_appr_tchr_{tg_user.id}"
                        ),
                        InlineKeyboardButton(
                            "❌ Rad etish", callback_data=f"adm_rej_tchr_{tg_user.id}"
                        ),
                    ]
                ]
            ),
        )
    except Exception as e:
        logger.warning("Failed to notify admin of teacher request: %s", e)

    msg = (
        "👨‍🏫 *O'qituvchilik arizangiz qabul qilindi!*\n\n"
        "Arizangiz administratorga ko'rib chiqish uchun yuborildi. "
        "Administrator tasdiqlagach, barcha o'qituvchi imkoniyatlari ochiladi.\n\n"
        "Agar siz platformada allaqachon o'qituvchi bo'lsangiz, "
        "telefon raqamingizni yuborib tezkor tekshirishdan o'tishingiz mumkin 👇"
    )
    if query:
        try:
            await query.edit_message_text(msg, parse_mode="Markdown")
        except Exception:
            pass
        if query.message:
            context.user_data["awaiting_teacher_contact"] = True
            contact_kb = ReplyKeyboardMarkup(
                [[KeyboardButton("📞 Telefon raqamni yuborish", request_contact=True)]],
                resize_keyboard=True,
                one_time_keyboard=True,
            )
            await query.message.reply_text(
                "Telefon raqamingizni ulashing:", reply_markup=contact_kb
            )


async def admin_approve_teacher_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, target_tg_id: int
) -> None:
    """Admin approves a teacher application."""
    query = update.callback_query
    actor = await _get_or_create_user_async(update)
    if not actor or _get_user_role(actor, update.effective_user.id if update.effective_user else None) != "admin":
        if query:
            await query.answer("Sizda ruxsat yo'q.", show_alert=True)
        return

    def _do_approve():
        from apps.accounts.models import User as UserModel

        u = UserModel.objects.filter(telegram_chat_id=target_tg_id).first()
        if u:
            u.role = UserModel.Role.TEACHER
            u.save(update_fields=["role"])
            return u
        return None

    await _run_db(_do_approve)
    if query:
        await query.answer("O'qituvchi tasdiqlandi!")
        try:
            await query.edit_message_text(
                f"✅ O'qituvchi muvaffaqiyatli tasdiqlandi (TG ID: {target_tg_id})"
            )
        except Exception:
            pass

    try:
        await context.bot.send_message(
            chat_id=target_tg_id,
            text=(
                "🎉 *Tabriklaymiz! O'qituvchi arizangiz tasdiqlandi!*\n\n"
                "Endi siz guruhlar yaratishingiz, /newmock orqali test tuzishingiz "
                "va o'quvchilar hisobotini Excel formatida olishingiz mumkin.\n\n"
                "Boshlash uchun /start buyrug'ini bosing!"
            ),
            parse_mode="Markdown",
            reply_markup=_persistent_menu_keyboard("teacher"),
        )
    except Exception as e:
        logger.warning("Could not notify teacher %d: %s", target_tg_id, e)


async def admin_reject_teacher_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, target_tg_id: int
) -> None:
    """Admin rejects a teacher application."""
    query = update.callback_query
    actor = await _get_or_create_user_async(update)
    if not actor or _get_user_role(actor, update.effective_user.id if update.effective_user else None) != "admin":
        if query:
            await query.answer("Sizda ruxsat yo'q.", show_alert=True)
        return

    if query:
        await query.answer("Ariza rad etildi.")
        try:
            await query.edit_message_text(
                f"❌ O'qituvchi arizasi rad etildi (TG ID: {target_tg_id})"
            )
        except Exception:
            pass

    try:
        await context.bot.send_message(
            chat_id=target_tg_id,
            text="❌ O'qituvchilik arizangiz rad etildi.",
            reply_markup=_persistent_menu_keyboard("student"),
        )
    except Exception as e:
        logger.warning("Could not notify user %d: %s", target_tg_id, e)


async def admin_publish_feedback_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, feedback_id: int
) -> None:
    """Admin approves and publishes a user feedback on the landing page."""
    query = update.callback_query
    tg_user = update.effective_user
    actor = await _get_or_create_user_async(update)
    if not actor or _get_user_role(actor, tg_user.id if tg_user else None) != "admin":
        if query:
            await query.answer("⛔️ Sizda ushbu amalni bajarish huquqi yo'q.", show_alert=True)
        return

    def _do_publish():
        from apps.notifications.models import UserFeedback

        fb = UserFeedback.objects.filter(id=feedback_id).first()
        if fb and fb.consent_public:
            fb.is_published = True
            fb.save(update_fields=["is_published"])
            return fb
        return None  # missing, or the author did not agree to a public display

    feedback = await _run_db(_do_publish)
    if not feedback:
        if query:
            await query.answer("Sharh topilmadi yoki muallif ommaviy ko'rsatishga rozilik bermagan.", show_alert=True)
        return

    if query:
        await query.answer("✅ Sharh saytda e'lon qilindi!", show_alert=False)
        old_text = query.message.text_html if query.message else ""
        new_text = (
            f"{old_text}\n\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"✅ <b>Ushbu sharh tasdiqlandi va saytda (grandec.uz) chiqarildi!</b>"
        )
        try:
            await query.edit_message_text(new_text, parse_mode="HTML")
        except Exception:
            pass


async def admin_reject_feedback_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, feedback_id: int
) -> None:
    """Admin rejects a user feedback (will not appear on the landing page)."""
    query = update.callback_query
    tg_user = update.effective_user
    actor = await _get_or_create_user_async(update)
    if not actor or _get_user_role(actor, tg_user.id if tg_user else None) != "admin":
        if query:
            await query.answer("⛔️ Sizda ushbu amalni bajarish huquqi yo'q.", show_alert=True)
        return

    def _do_reject():
        from apps.notifications.models import UserFeedback

        fb = UserFeedback.objects.filter(id=feedback_id).first()
        if fb:
            fb.is_published = False
            fb.save(update_fields=["is_published"])
            return fb
        return None

    feedback = await _run_db(_do_reject)
    if not feedback:
        if query:
            await query.answer("Sharh topilmadi.", show_alert=True)
        return

    if query:
        await query.answer("❌ Sharh rad etildi.", show_alert=False)
        old_text = query.message.text_html if query.message else ""
        new_text = (
            f"{old_text}\n\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"❌ <b>Ushbu sharh rad etildi (saytda ko'rinmaydi).</b>"
        )
        try:
            await query.edit_message_text(new_text, parse_mode="HTML")
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Superadmin Handlers
# ---------------------------------------------------------------------------


@require_role("ADMIN")
async def admin_panel_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Admin command: /admin"""
    await send_reply(
        update,
        "👑 *GRAND EDUCATION — SUPERADMIN BOSHQARUV PANELI*\n\n"
        "Quyidagi bo'limlardan birini tanlang 👇",
        parse_mode="Markdown",
        reply_markup=_admin_main_menu_keyboard(),
    )


@require_role("ADMIN")
async def admin_pending_receipts_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """List pending payment receipts for admin verification."""
    from apps.payments.models import PaymentReceipt

    receipts = await _run_db(
        lambda: list(
            PaymentReceipt.objects.filter(status=PaymentReceipt.Status.PENDING)
            .select_related("user")
            .order_by("-id")[:5]
        )
    )
    if not receipts:
        await send_reply(
            update,
            "✅ *Kutilayotgan yangi to'lov cheklari mavjud emas!*",
            parse_mode="Markdown",
            reply_markup=_admin_main_menu_keyboard(),
        )
        return

    text_lines = [f"📥 *KUTILAYOTGAN TO'LOV CHEKLARI ({len(receipts)} ta)*\n"]
    buttons = []
    for r in receipts:
        user_name = r.user.get_full_name() or r.user.email
        text_lines.append(
            f"• ID #{r.id} | {user_name} | Tarif: *{r.plan}* | {r.amount} so'm"
        )
        buttons.append(
            [
                InlineKeyboardButton(
                    f"✅ #{r.id} Tasdiqlash", callback_data=f"adm_rec_appr_{r.id}"
                ),
                InlineKeyboardButton(
                    f"❌ #{r.id} Rad etish", callback_data=f"adm_rec_rej_{r.id}"
                ),
            ]
        )
    buttons.append([InlineKeyboardButton("🔙 Admin Panel", callback_data="menu_admin")])
    await send_reply(
        update,
        "\n".join(text_lines),
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


@require_role("ADMIN")
async def admin_stats_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Display overall system statistics for superadmin."""
    from apps.accounts.models import User as UserModel
    from apps.results.models import Result
    from apps.essays.models import EssaySubmission
    from apps.payments.models import PaymentReceipt
    from apps.courses.models import StudentGroup

    total_users = await _run_db(UserModel.objects.count)
    students = await _run_db(lambda: UserModel.objects.filter(role="student").count())
    teachers = await _run_db(lambda: UserModel.objects.filter(role="teacher").count())
    groups = await _run_db(StudentGroup.objects.count)
    results = await _run_db(Result.objects.count)
    essays = await _run_db(EssaySubmission.objects.count)
    pending_receipts = await _run_db(
        lambda: PaymentReceipt.objects.filter(status="pending").count()
    )

    stats_msg = (
        "📈 *GRAND EDUCATION — UMUMIY STATISTIKA*\n\n"
        f"👥 Jami foydalanuvchilar: *{total_users:,}*\n"
        f"🎓 O'quvchilar: *{students:,}*\n"
        f"👨‍🏫 O'qituvchilar: *{teachers:,}*\n"
        f"🏫 Guruhlar: *{groups:,}*\n\n"
        f"📝 Yozilgan esselar: *{essays:,}*\n"
        f"📚 Topshirilgan testlar: *{results:,}*\n"
        f"💳 Kutilayotgan to'lov cheklari: *{pending_receipts} ta*\n\n"
        f"⚡️ Server holati: *Online (200 OK)*"
    )
    buttons = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔄 Yangilash", callback_data="adm_stats")],
            [InlineKeyboardButton("🔙 Admin Panel", callback_data="menu_admin")],
        ]
    )
    await send_reply(update, stats_msg, parse_mode="Markdown", reply_markup=buttons)


@require_role("ADMIN")
async def admin_pending_teachers_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Display teacher approval management."""
    text = (
        "👨‍🏫 *O'QITUVCHILARNI TASDIQLASH VA TAYINLASH*\n\n"
        "O'qituvchi bo'lishni xohlagan foydalanuvchi /start orqali 'Men o'qituvchiman' ni tanlaganda, "
        "adminga tasdiqlash so'rovi yuboriladi.\n\n"
        "Istalgan foydalanuvchini darhol o'qituvchiga aylantirish uchun quyidagi buyruqdan foydalaning:\n"
        "`/promote_teacher <telegram_id yoki email>`"
    )
    buttons = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔙 Admin Panel", callback_data="menu_admin")],
        ]
    )
    await send_reply(update, text, parse_mode="Markdown", reply_markup=buttons)


@require_role("ADMIN")
async def admin_settings_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Display system settings."""
    text = (
        "⚙️ *TIZIM SOZLAMALARI (GRAND EDUCATION)*\n\n"
        "• Bot: `@uz_essaygrader_bot`\n"
        "• Platforma: `grandec.uz`\n"
        "• Administrator huquqlari LMS hisobida belgilanadi\n"
        "• RBAC Holati: *Faol (Strict Mode)*\n"
        "• Ma'lumotlar bazasi: PostgreSQL (Healthy)\n"
        "• Kesh & Navbat: Redis + Celery (Healthy)\n"
    )
    buttons = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔙 Admin Panel", callback_data="menu_admin")],
        ]
    )
    await send_reply(update, text, parse_mode="Markdown", reply_markup=buttons)


@require_role("ADMIN")
async def promote_teacher_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Admin command: /promote_teacher <telegram_id or email>"""
    args = context.args or []
    if not args:
        await update.message.reply_text(
            "Format: `/promote_teacher <telegram_id yoki email>`", parse_mode="Markdown"
        )
        return
    query_str = args[0].strip()

    def _promote_by_query():
        from apps.accounts.models import User as UserModel

        if query_str.isdigit():
            u = UserModel.objects.filter(telegram_chat_id=int(query_str)).first()
        else:
            u = UserModel.objects.filter(email__iexact=query_str).first()
        if not u:
            return None
        u.role = UserModel.Role.TEACHER
        u.save(update_fields=["role"])
        return u

    u = await _run_db(_promote_by_query)
    if u:
        await update.message.reply_text(
            f"✅ Foydalanuvchi *{u.get_full_name() or u.email}* muvaffaqiyatli O'QITUVCHI roliga o'tkazildi!",
            parse_mode="Markdown",
        )
        if u.telegram_chat_id:
            try:
                await context.bot.send_message(
                    chat_id=u.telegram_chat_id,
                    text="🎉 Administrator sizga O'QITUVCHI rolini berdi! /start ni bosing.",
                    reply_markup=_persistent_menu_keyboard("teacher"),
                )
            except Exception:
                pass
    else:
        await update.message.reply_text(f"❌ Foydalanuvchi '{query_str}' topilmadi.")


@require_role("TEACHER")
async def attendance_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """/attendance — choose a group, then take the register."""
    user = await _attendance_actor(update)
    if not user:
        return
    from apps.attendance.services import teacher_groups

    groups = await _run_db(lambda: list(teacher_groups(user).order_by("name")))
    if not groups:
        await send_reply(update, "🏫 Sizga guruh biriktirilmagan.")
        return

    await send_reply(
        update,
        "🗓 *Qaysi guruh uchun davomat olasiz?*",
        parse_mode="Markdown",
        reply_markup=_group_list_keyboard(groups, callback_prefix="tatt_"),
    )


async def _start_attendance(update: Update, context, user, group) -> None:
    """Create (idempotently) today's register and render the marking keyboard."""
    from apps.attendance.services import AttendanceError, create_session

    # A redelivered callback must not open a second register for the same
    # group/day: the key is derived from the update identity.
    update_id = getattr(update, "update_id", None) or getattr(
        getattr(update, "callback_query", None),
        "id",
        None,
    )
    key = (
        f"tatt:{getattr(update.effective_user, 'id', 0)}:{update_id}"
        if update_id
        else None
    )
    try:
        session, _created = await _run_db(
            lambda: create_session(
                group=group,
                teacher=user,
                actor=user,
                idempotency_key=key,
            )
        )
    except AttendanceError as exc:
        await send_reply(update, exc.messages[0] if exc.messages else "Xatolik.")
        return
    except PermissionDenied:
        await send_reply(update, "Bu guruh sizga tegishli emas.")
        return

    from apps.attendance.models import AttendanceSession

    if session.status == AttendanceSession.Status.FINALIZED:
        await edit_or_reply(
            update,
            f"ℹ️ *{group.name}* uchun bugungi davomat allaqachon yakunlangan.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "📊 Hisobot", callback_data=f"trpt_{group.id}"
                        ),
                    ],
                    [
                        InlineKeyboardButton(
                            "🏠 Guruh", callback_data=f"tgrp_{group.id}"
                        ),
                    ],
                ]
            ),
        )
        return

    await _render_attendance(update, context, session)


async def _mark_student(
    update: Update, context, user, session_id: int, student_id: int, status: str
) -> None:
    """Apply one status tap and re-render the register."""
    from apps.attendance.models import AttendanceRecord
    from apps.attendance.services import (
        AttendanceError,
        get_session_for_user,
        mark_from_bot,
    )

    if status not in dict(AttendanceRecord.Status.choices):
        await send_reply(update, "Noma'lum davomat holati.")
        return
    try:
        session = await _run_db(get_session_for_user, user, session_id)
        await _run_db(mark_from_bot, session.id, student_id, status, actor=user)
    except AttendanceError as exc:
        await send_reply(update, exc.messages[0] if exc.messages else "Xatolik.")
        return
    except (PermissionDenied, ObjectDoesNotExist):
        await send_reply(update, "Bu davomat darsi sizga tegishli emas.")
        return
    await _render_attendance(update, context, session)


async def _mark_all_present(update: Update, context, user, session_id: int) -> None:
    from apps.attendance.services import AttendanceError, get_session_for_user, mark_all_present_from_bot

    try:
        session = await _run_db(get_session_for_user, user, session_id)
        await _run_db(mark_all_present_from_bot, session.id, actor=user)
    except AttendanceError as exc:
        await send_reply(update, exc.messages[0] if exc.messages else "Xatolik.")
        return
    except (PermissionDenied, ObjectDoesNotExist):
        await send_reply(update, "Bu davomat darsi sizga tegishli emas.")
        return
    await _render_attendance(update, context, session)


async def _finalize_attendance(
    update: Update, context, user, session_id: int, mark_unmarked_absent: bool = False
) -> None:
    """Finalize a register, refusing to invent absences without confirmation."""
    from apps.attendance.services import (
        AttendanceError,
        finalize_and_notify,
        get_session_for_user,
    )

    try:
        session = await _run_db(get_session_for_user, user, session_id)
        result = await _run_db(
            lambda: finalize_and_notify(
                session,
                actor=user,
                mark_unmarked_as_absent=mark_unmarked_absent,
                reason="Bot orqali yakunlandi",
            )
        )
    except AttendanceError as exc:
        await send_reply(update, exc.messages[0] if exc.messages else "Xatolik.")
        return
    except (PermissionDenied, ObjectDoesNotExist):
        await send_reply(update, "Bu davomat darsi sizga tegishli emas.")
        return

    if not result.get("ok"):
        # Never silently classify an unmarked student as absent.
        unmarked = result.get("unmarked", [])
        names = ", ".join(entry["name"] for entry in unmarked[:20])
        await edit_or_reply(
            update,
            "⚠️ *Davomat yakunlanmadi*\n\n"
            f"Belgilanmagan o'quvchilar ({len(unmarked)}):\n{names}\n\n"
            "Avval ularni belgilang yoki ularni kelmadi deb tasdiqlang.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "Belgilanmaganlarni kelmadi deb belgilash",
                            callback_data=f"tfinabs_{session.id}",
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            "Orqaga",
                            callback_data=f"tatt_{session.group_id}",
                        )
                    ],
                ]
            ),
        )
        return

    text = (
        f"✅ *{result['group_name']} — Davomat yakunlandi*\n\n"
        f"🗓 {result['lesson_date']} {result['time_label']}\n"
        f"👥 {result['roster_size']} o'quvchi:\n"
        f"• ✅ {result['present']} keldi\n"
        f"• ⏰ {result['late']} kechikdi\n"
        f"• 📄 {result['excused']} sababli\n"
        f"• ❌ {result['absent']} kelmadi"
    )

    # Preserve legacy guardian-relation alerts, but do not dispatch them again
    # when an already-finalized callback is replayed.
    if not result.get("already_finalized"):
        def _notify_legacy_absences():
            from apps.notifications.tasks_parent import send_parent_absence_alert_task

            for student_id in session.records.filter(status="absent").values_list("student_id", flat=True):
                try:
                    send_parent_absence_alert_task.delay(session.id, student_id)
                except Exception:
                    logger.exception("Legacy absence alert dispatch failed for session %s", session.id)

        await _run_db(_notify_legacy_absences)

    await edit_or_reply(
        update,
        text,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "📊 Hisobot", callback_data=f"trpt_{session.group_id}"
                    )
                ],
                [
                    InlineKeyboardButton(
                        "🏠 Guruh", callback_data=f"tgrp_{session.group_id}"
                    )
                ],
            ]
        ),
    )


@require_role("TEACHER")
async def attendance_report_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """/attendance_report — choose a group for attendance statistics."""
    user = await _teacher_from_update(update)
    if not user:
        return
    from apps.attendance.services import teacher_groups

    groups = await _run_db(lambda: list(teacher_groups(user).order_by("name")))
    if not groups:
        await send_reply(update, "🏫 Sizga guruh biriktirilmagan.")
        return
    await send_reply(
        update,
        "📊 *Qaysi guruh hisoboti kerak?*",
        parse_mode="Markdown",
        reply_markup=_group_list_keyboard(groups, callback_prefix="trpt_"),
    )


async def _send_attendance_report(
    update: Update, context, user, group, days: int | None
) -> None:
    from apps.attendance.services import group_attendance_report

    if days:
        from datetime import timedelta

        from django.utils import timezone

        end = timezone.localdate()
        start = end - timedelta(days=days)
        report = await _run_db(
            lambda: group_attendance_report(group, start=start, end=end)
        )
    else:
        report = await _run_db(group_attendance_report, group)

    percentage = (
        f"{report['attendance_percentage']}%"
        if report["attendance_percentage"] is not None
        else "—"
    )
    text = (
        f"📊 *{report['group_name']} — davomat hisoboti*\n"
        f"_{report['start']} — {report['end']}_\n\n"
        f"👥 O'quvchilar: *{report['roster_size']}*\n"
        f"🗓 Darslar: *{report['finalized_sessions']}* yakunlangan"
        + (
            f", {report['pending_sessions']} yakunlanmagan\n"
            if report["pending_sessions"]
            else "\n"
        )
        + f"📈 Davomat: *{percentage}*\n\n"
        f"✅ Keldi: *{report['present']}*\n"
        f"⏰ Kechikdi: *{report['late']}*\n"
        f"📄 Sababli: *{report['excused']}*\n"
        f"❌ Kelmadi (sababsiz): *{report['unexcused_absent']}*\n\n"
        "_Yakunlanmagan davomat darslari kelmaganlik deb hisoblanmaydi._"
    )
    await edit_or_reply(
        update,
        text,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("🗓 Haftalik", callback_data=f"trptw_{group.id}")],
                [InlineKeyboardButton("🗓 Oylik", callback_data=f"trptm_{group.id}")],
                [InlineKeyboardButton("🏠 Guruh", callback_data=f"tgrp_{group.id}")],
            ]
        ),
    )


@require_role("TEACHER")
async def students_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/students — choose a group to list its students."""
    user = await _teacher_from_update(update)
    if not user:
        return
    from apps.attendance.services import teacher_groups

    groups = await _run_db(lambda: list(teacher_groups(user).order_by("name")))
    if not groups:
        await send_reply(update, "🏫 Sizga guruh biriktirilmagan.")
        return
    await send_reply(
        update,
        "👥 *Qaysi guruh o'quvchilari?*",
        parse_mode="Markdown",
        reply_markup=_group_list_keyboard(groups, callback_prefix="tstu_"),
    )


async def _send_students(update: Update, context, user, group) -> None:
    from apps.courses.group_service import get_group_full_analytics

    analytics = await _run_db(get_group_full_analytics, group)
    roster = analytics.get("students") or analytics.get("roster") or []
    invite_code = getattr(group, "invite_code", "") or f"GR-{group.id}"
    if not roster:
        await edit_or_reply(
            update,
            f"🏫 *{group.name}* guruhida hozircha o'quvchilar yo'q.\n\n"
            f"Taklif kodi: `#{invite_code}`\n"
            f"O'quvchilar ushbu kodni botga yozishi bilan bu yerda paydo bo'ladi.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "🏠 Guruh", callback_data=f"tgrp_{group.id}"
                        ),
                    ]
                ]
            ),
        )
        return

    group_avg = analytics.get("group_avg_percentage", analytics.get("group_avg_pct", 0))
    lines = [
        f"👥 *{group.name} — O'quvchilar va BMB Monitoringi*",
        f"Jami a'zolar: *{len(roster)} nafar* · Guruh o'rtacha: *{group_avg}%*\n",
    ]
    for index, s in enumerate(roster, 1):
        name = (
            s.get("student_name") or s.get("full_name") or s.get("name") or "O'quvchi"
        )
        tests_count = s.get("tests_count", s.get("tests_taken", 0))
        avg_test_pct = s.get("avg_test_percentage", s.get("avg_test_pct", 0.0))
        bmb_grade = s.get("latest_test_grade") or s.get("bmb_grade") or "—"
        essays_count = s.get("essays_count", s.get("essays_written", 0))
        latest_essay = s.get("latest_essay_score", s.get("avg_essay_score", "—"))
        attendance_str = s.get("attendance_pct") or s.get("attendance") or "100%"
        lines.append(
            f"*{index}. {name}* ({s.get('pro_status_label', s.get('plan_badge', 'PRO'))})\n"
            f"   📊 Testlar: *{tests_count} ta* (O'rtacha: *{avg_test_pct}%*) · BMB: *{bmb_grade}*\n"
            f"   📝 Esselar: *{essays_count} ta* (Oxirgi ball: *{latest_essay}*)\n"
            f"   🗓 davomat: *{attendance_str}*\n"
        )

    bmb_summary = analytics.get("bmb_counts", {})
    bmb_line = " · ".join(f"*{k}:* {v}" for k, v in bmb_summary.items() if v > 0)
    if bmb_line:
        lines.append(f"🏆 *BMB Taqsimoti:* {bmb_line}")

    await edit_or_reply(
        update,
        "\n".join(lines),
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "📊 Excel hisobot (.xlsx)", callback_data=f"texcel_{group.id}"
                    ),
                    InlineKeyboardButton(
                        "💳 To'lov holati", callback_data=f"ttuition_{group.id}"
                    ),
                ],
                [InlineKeyboardButton("🏠 Guruh", callback_data=f"tgrp_{group.id}")],
            ]
        ),
    )


@require_role("TEACHER")
async def essay_results_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """/essay_results — choose a group for its essay results."""
    user = await _teacher_from_update(update)
    if not user:
        return
    from apps.essays.group_reports import teacher_groups

    groups = await _run_db(lambda: list(teacher_groups(user).order_by("name")))
    if not groups:
        await send_reply(update, "🏫 Sizga guruh biriktirilmagan.")
        return
    await send_reply(
        update,
        "📝 *Qaysi guruh esse natijalari?*",
        parse_mode="Markdown",
        reply_markup=_group_list_keyboard(groups, callback_prefix="ters_"),
    )


async def _send_essay_results(
    update: Update, context, user, group, *, state: str | None = None, offset: int = 0
) -> None:
    """Page of essay result rows. Aggregate header, never a full essay dump."""
    from apps.essays.group_reports import group_essay_results, group_essay_summary

    summary = await _run_db(group_essay_summary, group)
    data = await _run_db(
        lambda: group_essay_results(
            group,
            state=state,
            limit=_ESSAY_PAGE_SIZE,
            offset=offset,
        )
    )

    header = (
        f"📝 *{group.name} — Esse natijalari*\n\n"
        f"✅ Baholangan: *{summary['graded']}*\n"
        f"⏳ Kutilmoqda: *{summary['pending']}*\n"
        f"📭 Topshirilmagan: *{summary['not_submitted']}*"
    )
    if summary.get("average_ai_score") is not None:
        header += f"\n📈 O'rtacha AI ball: *{summary['average_ai_score']}*"

    lines = [header, ""]
    if not data["results"]:
        lines.append("Bu filtr bo'yicha natija yo'q.")
    for row in data["results"]:
        score = (
            f"{row['effective_score']}/{row['max_score']}"
            if row["effective_score"] is not None
            else "—"
        )
        lines.append(
            f"• *{row['student_name']}* — {row['topic_title']}\n"
            f"  {row['source_label']} · {row['status_label']} · {score}"
        )
        if row["teacher_review_required"]:
            lines.append("  ⚠️ O'qituvchi tekshiruvi kerak")
    lines.append("")
    lines.append(f"_Ko'rsatilgan: {data['shown']} / {data['total']}_")

    keyboard_rows = [
        # Link to the authenticated panel (the same route the main menu uses)
        # rather than dumping essays and detailed feedback into the chat.
        [InlineKeyboardButton("📋 To'liq hisobot", url=f"{_site_url()}/dashboard/")],
        [
            InlineKeyboardButton(
                "⏳ Baholanmaganlar", callback_data=f"terspend_{group.id}"
            )
        ],
    ]
    nav = []
    if offset > 0:
        nav.append(
            InlineKeyboardButton(
                "⬅️ Oldingi",
                callback_data=f"tersp_{group.id}_{max(0, offset - _ESSAY_PAGE_SIZE)}",
            )
        )
    if offset + _ESSAY_PAGE_SIZE < data["total"]:
        nav.append(
            InlineKeyboardButton(
                "➡️ Keyingi",
                callback_data=f"tersp_{group.id}_{offset + _ESSAY_PAGE_SIZE}",
            )
        )
    if nav:
        keyboard_rows.append(nav)
    keyboard_rows.append(
        [InlineKeyboardButton("🏠 Guruh", callback_data=f"tgrp_{group.id}")]
    )
    await edit_or_reply(
        update,
        "\n".join(lines),
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard_rows),
    )


@require_role("TEACHER")
async def group_report_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """/group_report — choose a group for a combined performance report."""
    user = await _teacher_from_update(update)
    if not user:
        return
    from apps.essays.group_reports import teacher_groups

    groups = await _run_db(lambda: list(teacher_groups(user).order_by("name")))
    if not groups:
        await send_reply(update, "🏫 Sizga guruh biriktirilmagan.")
        return
    await send_reply(
        update,
        "📈 *Qaysi guruh hisoboti?*",
        parse_mode="Markdown",
        reply_markup=_group_list_keyboard(groups, callback_prefix="tgreport_"),
    )


async def _send_group_report(update: Update, context, user, group) -> None:
    from apps.attendance.services import group_attendance_report
    from apps.essays.group_reports import group_essay_summary, overdue_assignments

    attendance = await _run_db(group_attendance_report, group)
    essays = await _run_db(group_essay_summary, group)
    overdue = await _run_db(overdue_assignments, user)
    overdue = [row for row in overdue if row["group_name"] == group.name]
    percentage = (
        f"{attendance['attendance_percentage']}%"
        if attendance["attendance_percentage"] is not None
        else "—"
    )
    text = (
        f"📈 *{group.name} — guruh hisoboti*\n"
        f"_{attendance['start']} — {attendance['end']}_\n\n"
        f"👥 O'quvchilar: *{attendance['roster_size']}*\n"
        f"📊 Davomat: *{percentage}* ({attendance['finalized_sessions']} dars)"
        + (
            f" · yakunlanmagan: {attendance['pending_sessions']}"
            if attendance["pending_sessions"]
            else ""
        )
        + "\n\n"
        f"📝 *Esse*\n"
        f"✅ Baholangan: *{essays['graded']}*\n"
        f"⏳ Kutilmoqda: *{essays['pending']}*\n"
        f"⚠️ Xatolik: *{essays['failed']}*\n"
        f"📭 Topshirilmagan: *{essays['not_submitted']}*"
    )
    if essays.get("average_ai_score") is not None:
        text += f"\n📈 O'rtacha AI ball: *{essays['average_ai_score']}*"
    if overdue:
        text += "\n\n⏰ *Muddati o'tgan topshiriqlar*\n"
        for row in overdue[:5]:
            text += f"• {row['topic_title']} — {row['not_submitted']} topshirilmagan\n"
    await edit_or_reply(
        update,
        text,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "📊 Davomat hisoboti", callback_data=f"trpt_{group.id}"
                    )
                ],
                [
                    InlineKeyboardButton(
                        "📝 Esse natijalari", callback_data=f"ters_{group.id}"
                    )
                ],
                [InlineKeyboardButton("🏠 Guruh", callback_data=f"tgrp_{group.id}")],
            ]
        ),
    )


def _parse_mark_callback(data: str) -> tuple[int, int, str] | None:
    """Parse ``tmk_<session_id>_<student_id>_<status>``.

    The status is a word, not an integer, so the generic integer parser cannot
    be reused. A malformed payload returns ``None`` instead of raising.
    """
    from apps.attendance.models import AttendanceRecord

    parts = data[len("tmk_") :].split("_")
    if len(parts) != 3:
        logger.warning("Malformed attendance callback: %r", data)
        return None
    session_raw, student_raw, status = parts
    try:
        session_id, student_id = int(session_raw), int(student_raw)
    except (TypeError, ValueError):
        logger.warning("Malformed attendance callback: %r", data)
        return None
    if status not in dict(AttendanceRecord.Status.choices):
        logger.warning("Unknown attendance status in callback: %r", data)
        return None
    return session_id, student_id, status


async def _group_card_callback(update: Update, context, group_id: int) -> None:
    user = await _teacher_from_update(update)
    if not user:
        return
    group = await _load_managed_group(user, group_id)
    if group is None:
        await edit_or_reply(update, "🏫 Guruh topilmadi yoki sizga tegishli emas.")
        return
    await _send_group_card(update, context, user, group)


async def _assignment_actor(update):
    from .bot_i18n import bt
    chat = update.effective_chat
    if not chat or chat.type != "private":
        await send_reply(update, bt("assignment_private"))
        return None
    return await _teacher_from_update(update)


async def _assignment_list(update, context, group_id, page=0):
    from .bot_i18n import bt
    from apps.notifications.bot.teacher_assignments import available_tests

    actor = await _assignment_actor(update)
    if not actor:
        return
    group = await _load_managed_group(actor, group_id)
    if not group:
        await edit_or_reply(update, bt("assignment_group_missing"))
        return
    page_size = 8
    page = min(max(page, 0), 10000)
    tests = await _run_db(lambda: list(available_tests(actor, group)[page * page_size:page * page_size + page_size + 1]))
    has_next = len(tests) > page_size
    tests = tests[:page_size]
    rows = [[InlineKeyboardButton(test.title[:45], callback_data=f"tasreview_{group_id}_{test.id}")] for test in tests]
    navigation = []
    if page:
        navigation.append(InlineKeyboardButton(bt("assignment_previous"), callback_data=f"taspage_{group_id}_{page - 1}"))
    if has_next:
        navigation.append(InlineKeyboardButton(bt("assignment_next"), callback_data=f"taspage_{group_id}_{page + 1}"))
    if navigation:
        rows.append(navigation)
    rows.append([InlineKeyboardButton(bt("assignment_group"), callback_data=f"tgrp_{group_id}")])
    text = bt("assignment_choose") if tests else bt("assignment_empty")
    await edit_or_reply(update, text, reply_markup=InlineKeyboardMarkup(rows))


async def _assignment_action(update, context, group_id, test_id, confirm):
    from .bot_i18n import bt
    from html import escape
    from apps.notifications.bot.teacher_assignments import AssignmentError, assign_test, available_tests

    actor = await _assignment_actor(update)
    if not actor:
        return
    group = await _load_managed_group(actor, group_id)
    if not group:
        await edit_or_reply(update, bt("assignment_group_missing"))
        return
    if confirm:
        try:
            test, created = await _run_db(assign_test, actor, group_id, test_id)
        except AssignmentError as exc:
            await edit_or_reply(update, bt(exc.code), reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(bt("assignment_back"), callback_data=f"taslist_{group_id}")],
            ]))
            return
        from django.conf import settings
        url = f"{getattr(settings, 'SITE_URL', 'https://grandec.uz').rstrip('/')}/tests/{test.id}"
        text = bt("assignment_created") if created else bt("assignment_existing")
        await edit_or_reply(update, f"{text}\n\n{escape(test.title)} — {escape(group.name)}",
                            parse_mode="HTML", reply_markup=InlineKeyboardMarkup([
                                [InlineKeyboardButton(bt("assignment_open"), url=url)],
                                [InlineKeyboardButton(bt("assignment_group"), callback_data=f"tgrp_{group_id}")],
                            ]))
        return
    test = await _run_db(lambda: available_tests(actor, group).filter(pk=test_id).first())
    if not test:
        await edit_or_reply(update, bt("assignment_test_missing"), reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(bt("assignment_back"), callback_data=f"taslist_{group_id}")],
        ]))
        return
    await edit_or_reply(update, f"📝 <b>{escape(test.title)}</b>\n👥 {escape(group.name)}\n\n{bt('assignment_confirm')}",
                        parse_mode="HTML", reply_markup=InlineKeyboardMarkup([
                            [InlineKeyboardButton(bt("assignment_confirm_button"), callback_data=f"tasconfirm_{group_id}_{test_id}")],
                            [InlineKeyboardButton(bt("assignment_back"), callback_data=f"taslist_{group_id}")],
                        ]))


async def _attendance_callback(update: Update, context, group_id: int) -> None:
    user = await _attendance_actor(update)
    if not user:
        return
    group = await _load_managed_group(user, group_id)
    if group is None:
        await edit_or_reply(update, "🏫 Guruh topilmadi yoki sizga tegishli emas.")
        return
    await _start_attendance(update, context, user, group)


async def _mark_callback(
    update: Update, context, session_id: int, student_id: int, status: str
) -> None:
    user = await _attendance_actor(update)
    if not user:
        return
    await _mark_student(update, context, user, session_id, student_id, status)


async def _attendance_actor(update):
    if not update.effective_chat or update.effective_chat.type != "private":
        await send_reply(update, "Davomat uchun bot bilan shaxsiy chatni oching.")
        return None
    return await _teacher_from_update(update)


async def _attendance_page_callback(update, context, session_id, page):
    from apps.attendance.services import get_session_for_user

    user = await _attendance_actor(update)
    if not user:
        return
    try:
        session = await _run_db(get_session_for_user, user, session_id)
    except (PermissionDenied, ObjectDoesNotExist):
        await send_reply(update, "Bu davomat sizga tegishli emas.")
        return
    context.user_data[f"attendance_page_{session.id}"] = min(page, 10000)
    await _render_attendance(update, context, session)


async def _attendance_review_callback(update, context, session_id):
    from apps.attendance.services import get_session_for_user, summary

    user = await _attendance_actor(update)
    if not user:
        return
    try:
        session = await _run_db(get_session_for_user, user, session_id)
    except (PermissionDenied, ObjectDoesNotExist):
        await send_reply(update, "Bu davomat sizga tegishli emas.")
        return
    data = await _run_db(summary, session)
    text = (f"🔍 Davomatni tekshiring\n\n👥 Jami: {data['roster_size']}\n"
            f"✅ Keldi: {data['present']} · ⏰ Kech: {data['late']}\n"
            f"📄 Sababli: {data['excused']} · ❌ Kelmadi: {data['absent']}\n"
            f"⚠️ Belgilanmagan: {data['unmarked']}\n\nYakunlashni tasdiqlaysizmi?")
    await edit_or_reply(update, text, reply_markup=InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Yakunlash", callback_data=f"tfin_{session.id}")],
        [InlineKeyboardButton("🔙 Davomatga qaytish", callback_data=f"tpage_{session.id}_0")],
    ]))


async def _all_present_callback(update: Update, context, session_id: int) -> None:
    user = await _attendance_actor(update)
    if not user:
        return
    await _mark_all_present(update, context, user, session_id)


async def _finalize_callback(
    update: Update, context, session_id: int, mark_unmarked_absent: bool = False
) -> None:
    user = await _attendance_actor(update)
    if not user:
        return
    await _finalize_attendance(
        update,
        context,
        user,
        session_id,
        mark_unmarked_absent=mark_unmarked_absent,
    )


async def _attendance_report_callback(
    update: Update, context, group_id: int, days: int | None = None
) -> None:
    user = await _teacher_from_update(update)
    if not user:
        return
    group = await _load_managed_group(user, group_id)
    if group is None:
        await edit_or_reply(update, "🏫 Guruh topilmadi yoki sizga tegishli emas.")
        return
    await _send_attendance_report(update, context, user, group, days)


async def _students_callback(update: Update, context, group_id: int) -> None:
    user = await _teacher_from_update(update)
    if not user:
        return
    group = await _load_managed_group(user, group_id)
    if group is None:
        await edit_or_reply(update, "🏫 Guruh topilmadi yoki sizga tegishli emas.")
        return
    await _send_students(update, context, user, group)


async def _essay_results_callback(
    update: Update, context, group_id: int, *, state: str | None = None, offset: int = 0
) -> None:
    user = await _teacher_from_update(update)
    if not user:
        return
    group = await _load_managed_group(user, group_id)
    if group is None:
        await edit_or_reply(update, "🏫 Guruh topilmadi yoki sizga tegishli emas.")
        return
    await _send_essay_results(update, context, user, group, state=state, offset=offset)


async def _group_report_callback(update: Update, context, group_id: int) -> None:
    user = await _teacher_from_update(update)
    if not user:
        return
    group = await _load_managed_group(user, group_id)
    if group is None:
        await edit_or_reply(update, "🏫 Guruh topilmadi yoki sizga tegishli emas.")
        return
    await _send_group_report(update, context, user, group)


async def _weekly_report_detail_callback(
    update: Update, context, report_id: int, section: str
) -> None:
    """Show a private section of a stored weekly report to its authorized teacher."""
    from apps.accounts.access import is_platform_admin
    from apps.weekly_reports import delivery as report_delivery
    from apps.weekly_reports.models import WeeklyGroupReport

    user = await _get_or_create_user_async(update)
    if not user or not await _run_db(_is_teacher_account, user):
        await edit_or_reply(update, "Bu hisobotni ko'rish huquqingiz yo'q.")
        return

    report = await _run_db(
        lambda: (
            WeeklyGroupReport.objects.filter(pk=report_id)
            .select_related("group")
            .first()
        ),
    )
    if report is None or not await _run_db(
        lambda: is_platform_admin(user) or report.group.teacher_id == user.pk,
    ):
        await edit_or_reply(update, "Hisobot topilmadi yoki sizga tegishli emas.")
        return

    summary = report.summary or {}
    include_finance = await _run_db(report_delivery._may_see_finance, user)
    if section == "wr_fin_":
        if not include_finance:
            await edit_or_reply(update, "Kurs to'lovlarini ko'rish huquqingiz yo'q.")
            return
        visible = {"finance": summary.get("finance")}
        title = "💳 Kurs to'lovlari"
        labels = {
            "policy_configured": "Siyosat sozlangan",
            "period_invoices": "Hisob-fakturalar",
            "paid_count": "To'langan o'quvchilar",
            "partial_count": "Qisman to'langan o'quvchilar",
            "unpaid_count": "To'lanmagan o'quvchilar",
            "overdue_count": "Muddati o'tgan o'quvchilar",
            "billed_uzs": "Hisoblangan summa (so'm)",
            "confirmed_paid_uzs": "Tasdiqlangan to'lovlar (so'm)",
            "outstanding_uzs": "Qoldiq (so'm)",
        }
        block = visible.get("finance") or {}
        lines = [
            title,
            "",
            f"Guruh: {report.group.name}",
            f"Davr: {report.period_label}",
        ]
        lines.extend(f"{label}: {block.get(key, '—')}" for key, label in labels.items())
    else:
        title_map = {
            "wr_att_": ("📋 Davomat tafsilotlari", "attendance"),
            "wr_ess_": ("📝 Esse natijalari", "essays"),
            "wr_tst_": ("🧪 Test natijalari", "tests"),
        }
        if section == "wr_full_":
            title = "📄 Haftalik to'liq hisobot"
            block_keys = ("attendance", "essays", "tests")
            if include_finance and summary.get("finance") is not None:
                block_keys += ("finance",)
        elif section in title_map:
            title, block = title_map[section]
            block_keys = (block,)
        else:
            await edit_or_reply(update, "Hisobot bo'limi topilmadi.")
            return
        lines = [
            title,
            "",
            f"Guruh: {report.group.name}",
            f"Davr: {report.period_label}",
        ]
        for key in block_keys:
            block = summary.get(key)
            if block is not None:
                lines.extend(["", _weekly_section_text(key, block)])
    await edit_or_reply(
        update,
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "🔙 Asosiy hisobot", callback_data=f"wr_full_{report.pk}"
                    ),
                    InlineKeyboardButton(
                        "🏠 Guruh", callback_data=f"tgrp_{report.group_id}"
                    ),
                ]
            ]
        ),
    )


def _weekly_section_text(section: str, values: dict) -> str:
    """Render persisted aggregate values without any student identifiers."""
    titles = {
        "attendance": "📋 Davomat",
        "essays": "📝 Esse natijalari",
        "tests": "🧪 Test natijalari",
        "finance": "💳 Kurs to'lovlari",
    }
    lines = [titles.get(section, section)]
    labels = {
        "attendance": {
            "active_students": "Faol o'quvchilar",
            "finalized_lessons": "Yakunlangan darslar",
            "unfinished_lessons": "Yakunlanmagan darslar",
            "present": "Keldi",
            "late": "Kechikdi",
            "excused_absences": "Sababli yo'qlik",
            "unexcused_absences": "Sababsiz yo'qlik",
            "attendance_percentage": "Davomat foizi",
            "follow_up_count": "Davomat bo'yicha kuzatuv",
        },
        "essays": {
            "assigned_essays": "Biriktirilgan esselar",
            "expected_submissions": "Kutilayotgan topshiriqlar",
            "submitted_students": "Topshirgan o'quvchilar",
            "missing_submissions": "Topshirilmagan",
            "graded": "Baholangan",
            "pending_ai": "AI baholash kutilmoqda",
            "teacher_reviewed": "O'qituvchi tekshirgan",
            "grading_failed": "Baholash xatosi",
            "average_raw_score": "O'rtacha xom ball",
            "score_distribution": "Ball taqsimoti",
        },
        "tests": {
            "assigned_tests": "Biriktirilgan testlar",
            "completed_attempts": "Yakunlangan urinishlar",
            "incomplete_attempts": "Yakunlanmagan urinishlar",
            "pending_grading": "Baholash kutilmoqda",
            "average_practice_percentage": "O'rtacha mashq foizi",
            "needs_support_count": "Qo'shimcha yordam kerak",
        },
        "finance": {
            "policy_configured": "Siyosat sozlangan",
            "paid_count": "To'langan o'quvchilar",
            "partial_count": "Qisman to'langan o'quvchilar",
            "unpaid_count": "To'lanmagan o'quvchilar",
            "overdue_count": "Muddati o'tgan o'quvchilar",
            "billed_uzs": "Hisoblangan so'm",
            "confirmed_paid_uzs": "Tasdiqlangan so'm",
            "outstanding_uzs": "Qoldiq so'm",
        },
    }
    for key, label in labels.get(section, {}).items():
        value = values.get(key)
        if value is not None:
            lines.append(f"{label}: {value}")
    return "\n".join(lines)


def _safe_report_callback_id(data: str) -> int | None:
    for prefix in ("wr_att_", "wr_ess_", "wr_tst_", "wr_fin_", "wr_full_"):
        if data.startswith(prefix):
            raw = data[len(prefix) :]
            if raw.isdecimal():
                return int(raw)
            logger.warning("Malformed weekly report callback: %r", data)
            return None
    return None


# ---------------------------------------------------------------------------
# Safe parsing of callback payloads
# ---------------------------------------------------------------------------


def _safe_callback_int(data: str, prefix: str) -> int | None:
    """Parse an integer from a callback string, tolerating malformed payloads."""
    raw = data[len(prefix) :] if data.startswith(prefix) else data
    try:
        return int(raw)
    except (ValueError, TypeError):
        logger.warning("Malformed callback payload: %r", data)
        return None


# ---------------------------------------------------------------------------
# 👨‍👩‍👧 Ota-onalar nazorati & 🏆 Turnir Handlers
# ---------------------------------------------------------------------------


async def parent_start_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle /parent_start or /parent — Parent registration and smart alerts linking."""
    tg_user = update.effective_user
    if not tg_user:
        return

    args = context.args if context.args else []
    code = args[0].strip() if args else ""
    if code.startswith("parent_"):
        code = code.removeprefix("parent_")

    if code:
        await update.message.reply_text("O'quvchidan xavfsiz ota-ona ulanish havolasini oling.")
        return

    # Check if this telegram user already has linked students
    def _get_linked_students(chat_id: int):
        from apps.accounts.models import ParentStudentRelation

        rels = list(
            ParentStudentRelation.objects.filter(
                parent_telegram_id=chat_id, is_verified=True
            ).select_related("student")
        )
        return [r.student.get_full_name() or r.student.email for r in rels]

    linked = await _run_db(_get_linked_students, tg_user.id)
    if linked:
        names_str = "\n".join(f"• <b>{n}</b>" for n in linked)
        msg_text = (
            f"👨‍👩‍👧 <b>OTA-ONALAR NAZORATI TIZIMI</b>\n\n"
            f"Sizga quyidagi o'quvchilar biriktirilgan:\n{names_str}\n\n"
            f"🔔 Tezkor xabarnomalar va haftalik hisobotlar faol.\n"
            f"Yangi o'quvchini ulash uchun undan xavfsiz havola oling."
        )
        if update.callback_query:
            await update.callback_query.message.reply_text(msg_text, parse_mode="HTML")
        else:
            await update.message.reply_text(msg_text, parse_mode="HTML")
        return

    welcome_msg = (
        "👨‍👩‍👧 <b>OTA-ONALAR NAZORATI</b>\n\n"
        "Farzandingizdan botdagi /parent_link buyrug'i orqali olingan "
        "shaxsiy ulanish havolasini so'rang."
    )
    keyboard = _persistent_menu_keyboard()
    if update.callback_query:
        await update.callback_query.message.reply_text(
            welcome_msg, parse_mode="HTML", reply_markup=keyboard
        )
    else:
        await update.message.reply_text(
            welcome_msg, parse_mode="HTML", reply_markup=keyboard
        )


async def parent_link_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Send the student's parent invitation only in a private chat."""
    if not await _require_private_chat(update):
        return
    user = await _get_or_create_user_async(update)
    if not user or not user.is_active or user.role != "student":
        await update.message.reply_text("Tasdiqlangan o'quvchi hisobi talab qilinadi.")
        return
    from apps.accounts.services.parent_link import get_parent_deep_link
    link = await _run_db(get_parent_deep_link, user.pk)
    await update.message.reply_text(
        f"Ota-onangizga ushbu shaxsiy havolani yuboring: {link}"
    )


async def tournament_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle /tournament — Sunday Live League info and quick entry."""
    from django.conf import settings as _settings

    site_url = getattr(_settings, "SITE_URL", "https://grandec.uz").rstrip("/")

    def _get_tournaments():
        from apps.arena.models import Tournament

        t = (
            Tournament.objects.filter(status__in=["upcoming", "live"])
            .order_by("scheduled_at")
            .first()
        )
        if not t:
            t = Tournament.objects.order_by("-scheduled_at").first()
        if not t:
            return None
        return {
            "id": t.id,
            "title": t.title,
            "scheduled_at": t.scheduled_at.strftime("%d.%m.%Y soat %H:%M"),
            "duration": t.duration_minutes,
            "status": t.status,
            "prizes": t.prize_fund_description,
            "participants": t.participants.count(),
        }

    t_data = await _run_db(_get_tournaments)
    if not t_data:
        msg_none = "Hozircha faol turnirlar mavjud emas. Tez kunda yangi Yakshanba turniri e'lon qilinadi!"
        if update.callback_query:
            await update.callback_query.message.reply_text(msg_none)
        else:
            await update.message.reply_text(msg_none)
        return

    status_badge = (
        "🔴 HOZIR JONLI!" if t_data["status"] == "live" else "⏳ YAQINLASHMOQDA"
    )

    msg = (
        f"🏆 <b>JONLI YAKSHANBA TURNIRI (SUNDAY LIVE LEAGUE)</b>\n\n"
        f"📌 <b>Turnir:</b> {t_data['title']}\n"
        f"📊 <b>Holati:</b> {status_badge}\n"
        f"📅 <b>Boshlanish vaqti:</b> {t_data['scheduled_at']}\n"
        f"⏱ <b>Davomiyligi:</b> {t_data['duration']} daqiqa\n"
        f"👥 <b>Qatnashuvchilar:</b> {t_data['participants']} nafar\n\n"
        f"🎁 <b>MUKOFOTLAR:</b>\n"
        f"{t_data['prizes']}\n\n"
        f"Turnirda barcha o'quvchilar bir vaqtda start oladi va jonli reyting animatsiya bilan har soniyada yangilanib turadi!"
    )

    t_url = f"{site_url}/tournaments/{t_data['id']}/live"
    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🚀 Turnirga kirish (Live)", url=t_url)],
            [InlineKeyboardButton("📊 ELO Reyting", callback_data="menu_leaderboard")],
        ]
    )

    if update.callback_query:
        await update.callback_query.message.reply_text(
            msg, parse_mode="HTML", reply_markup=keyboard
        )
    else:
        await update.message.reply_text(msg, parse_mode="HTML", reply_markup=keyboard)


# ---------------------------------------------------------------------------
# Bot setup
# ---------------------------------------------------------------------------


def setup_handlers(app) -> None:
    """Register all handlers with the Application."""
    from telegram.ext import (
        CallbackQueryHandler,
        ChatMemberHandler,
        CommandHandler,
        MessageHandler,
        filters,
    )
    from apps.notifications.bot.group_assistant import (
        on_chat_member,
        on_my_chat_member,
        on_new_chat_members,
        link_group_command,
        cmd_unlink_group,
        group_menu_command,
        group_davomat_yakun_command,
        group_yangi_test_command,
        group_vedomost_command,
        ustoz_menu_command,
        admin_bot_menu_command,
        group_assistant_callback_handler,
        unified_davomat_handler,
        unified_leaderboard_handler,
        unified_test_handler,
    )

    # Global error handler — a crash in one handler must never kill the bot
    app.add_error_handler(error_handler)

    # Group Assistant (Bot added to group or member status changed)
    app.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    # Classroom chat membership sync (join / leave / removal of other users).
    app.add_handler(ChatMemberHandler(on_chat_member, ChatMemberHandler.CHAT_MEMBER))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, on_new_chat_members))

    # Commands
    from telegram.ext import TypeHandler

    from .menu_i18n import remember_update_language

    app.add_handler(TypeHandler(Update, remember_update_language), group=-1)
    app.add_handler(CommandHandler("start", start_handler))
    app.add_handler(CommandHandler("help", help_handler))
    app.add_handler(CommandHandler("profile", profile_handler))
    app.add_handler(CommandHandler("tests", tests_handler))
    app.add_handler(CommandHandler("test", unified_test_handler))
    app.add_handler(CommandHandler("yangi_test", group_yangi_test_command))
    app.add_handler(CommandHandler("results", results_handler))
    from apps.notifications.bot.homework_commands import my_homework_handler

    app.add_handler(CommandHandler("vazifalarim", my_homework_handler))
    app.add_handler(CommandHandler("homework", my_homework_handler))
    app.add_handler(CommandHandler(["sinfxonalarim", "ustozlarim", "classrooms"], sinfxonalarim_handler))
    app.add_handler(CommandHandler("essays", essays_handler))
    app.add_handler(CommandHandler("essay_submit", essay_submit_handler))
    app.add_handler(CommandHandler("cancel_essay", cancel_essay_handler))
    app.add_handler(CommandHandler("leaderboard", unified_leaderboard_handler))
    app.add_handler(CommandHandler("reyting", unified_leaderboard_handler))
    app.add_handler(CommandHandler(["menu", "guruh", "boshqaruv"], group_menu_command))
    app.add_handler(CommandHandler(["ulash", "link", "link_group"], link_group_command))
    app.add_handler(CommandHandler(["uzish", "unlink_group"], cmd_unlink_group))
    app.add_handler(CommandHandler("davomat", unified_davomat_handler))
    app.add_handler(CommandHandler("davomat_yakun", group_davomat_yakun_command))
    app.add_handler(CommandHandler(["vedomost", "report"], group_vedomost_command))
    app.add_handler(CommandHandler("ustoz", ustoz_menu_command))
    app.add_handler(CommandHandler("streak", streak_handler))
    app.add_handler(CommandHandler("daily", daily_handler))
    app.add_handler(CommandHandler("premium", premium_handler))
    app.add_handler(CommandHandler(["parent_start", "otaona", "ota_ona"], parent_start_handler))
    app.add_handler(CommandHandler("parent_link", parent_link_handler))
    app.add_handler(CommandHandler("parent", parent_start_handler))
    app.add_handler(CommandHandler("tournament", tournament_handler))
    app.add_handler(CommandHandler("tournaments", tournament_handler))
    # Teacher group management, mock creation, attendance and group reports
    app.add_handler(CommandHandler("newmock", newmock_handler))
    app.add_handler(CommandHandler("admin", admin_panel_handler))
    app.add_handler(CommandHandler("groups", groups_handler))
    app.add_handler(CommandHandler("my_groups", groups_handler))
    app.add_handler(CommandHandler("create_group", create_group_handler))
    app.add_handler(CommandHandler("export_group_report", export_group_report_handler))
    app.add_handler(CommandHandler("group_leaderboard", group_leaderboard_handler))
    app.add_handler(CommandHandler("new_homework", new_homework_handler))
    app.add_handler(CommandHandler("attendance", attendance_handler))
    app.add_handler(CommandHandler("attendance_report", attendance_report_handler))
    app.add_handler(CommandHandler("students", students_handler))
    app.add_handler(CommandHandler("essay_results", essay_results_handler))
    app.add_handler(CommandHandler("group_report", group_report_handler))
    app.add_handler(CommandHandler("plans", plans_handler))
    app.add_handler(CommandHandler("buy", buy_handler))
    app.add_handler(CommandHandler("myplan", myplan_handler))
    app.add_handler(CommandHandler("mytuition", mytuition_handler))
    app.add_handler(CommandHandler("course_payment", course_payment_handler))
    app.add_handler(CommandHandler("payment_history", payment_history_handler))
    app.add_handler(CommandHandler("payment_proof", payment_proof_handler))
    app.add_handler(CommandHandler("weekly_report", weekly_report_handler))
    app.add_handler(CommandHandler("group_payments", group_payments_handler))
    app.add_handler(CommandHandler("limits", limits_handler))
    app.add_handler(CommandHandler("paysupport", paysupport_handler))
    app.add_handler(CommandHandler("cancel", cancel_handler))
    app.add_handler(CommandHandler("essay", essay_handler))
    app.add_handler(CommandHandler("arena", arena_handler))
    app.add_handler(CommandHandler("arena_join", arena_join_handler))
    app.add_handler(CommandHandler("certificates", certificates_handler))
    app.add_handler(CommandHandler("myattendance", myattendance_handler))

    # Telegram Stars checkout is disabled: pre-checkout is always rejected
    # and successful_payment updates never activate access (service layer
    # also refuses). Handlers stay registered only to fail closed instead
    # of falling through to generic routers.

    # Essay page images. A lower group keeps the payment-screenshot handler
    # working: each handler no-ops when its own flow is not active.
    app.add_handler(
        MessageHandler(
            filters.PHOTO | filters.Document.ALL,
            essay_image_message_handler,
        ),
        group=-1,
    )

    # Arena callbacks (must be before generic callback_handler)
    app.add_handler(
        CallbackQueryHandler(arena_callback_handler, pattern=r"^(arena_|ar_)")
    )

    # Quiz handler (must be before generic callback_handler)
    from apps.notifications.bot.quiz import quiz_handler, quiz_callback_handler

    app.add_handler(CommandHandler("quiz", quiz_handler))
    from apps.bot.crm import tolovlar_handler

    app.add_handler(CommandHandler("finance", finance_handler))
    app.add_handler(CommandHandler("tolovlar", tolovlar_handler))
    app.add_handler(CommandHandler("vocab", vocab_handler))
    from apps.notifications.bot.english_commands import english_bot_handler

    app.add_handler(CommandHandler("english", english_bot_handler))
    app.add_handler(CallbackQueryHandler(quiz_callback_handler, pattern=r"^quiz_"))
    from apps.notifications.bot.chat_test import chat_test_callback

    app.add_handler(CallbackQueryHandler(chat_test_callback, pattern=r"^ct:"))

    # Group Assistant & Workspace callbacks (must only intercept callbacks it implements;
    # adm_stats / adm_pending_* / adm_settings / adm_switch_* / adm_rec_* / adm_appr_* flow to callback_handler)
    app.add_handler(
        CallbackQueryHandler(
            group_assistant_callback_handler,
            pattern=r"^(grp_att_|grp_cmd_|grp_m_|ustoz_|tch_|adm_(?:main|centers|teachers|groups|tests|reports|broadcast|security)$)",
        )
    )

    # Auth conversation handler — catches text/contact during auth flow
    # Must be before generic callback_handler but after command handlers
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, auth_conversation_handler)
    )
    app.add_handler(MessageHandler(filters.CONTACT, auth_conversation_handler))

    # Photo handler — payment screenshots
    app.add_handler(MessageHandler(filters.PHOTO, payment_screenshot_handler))

    # Callback queries (inline keyboards) — generic
    app.add_handler(CallbackQueryHandler(callback_handler))

    logger.info("Bot handlers registered.")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Global error handler — never lets an exception crash the bot process.

    Telegram API errors that are EXPECTED under normal operation (rate
    limits 429, "bot was blocked", "chat not found") are logged at a lower
    level and skipped — they must not trigger the generic user-facing error.
    """
    error = getattr(context, "error", None)
    error_str = str(error).lower()

    # Expected API-level errors: rate limits / blocked users / deleted chats.
    # PTB's polling loop already handles 429/409 internally with retry-after;
    # these are outbound-send failures that we log and move on from.
    if isinstance(error, telegram.error.TelegramError) and any(
        marker in error_str
        for marker in (
            "429",
            "too many requests",
            "bot was blocked",
            "forbidden: bot was blocked",
            "chat not found",
            "user is deactivated",
        )
    ):
        logger.warning(
            "Bot API error (non-fatal): %s (update=%s)",
            error,
            getattr(update, "update_id", "?"),
        )
        return

    logger.exception(
        "Bot handler error while processing update: %s",
        error,
    )
    try:
        if isinstance(update, Update):
            await send_reply(
                update,
                "😕 Xatolik yuz berdi. Iltimos, qaytadan urinib ko'ring "
                "yoki /start ni bosing.",
            )
    except Exception:
        logger.exception("Error handler itself failed")


async def post_init(app) -> None:
    """Set bot commands menu after initialization."""
    await app.bot.set_my_commands(
        [
            BotCommand("start", "Botni ishga tushirish"),
            BotCommand("help", "Yordam"),
            BotCommand("quiz", "🧠 Telegram Quiz — test topshirish"),
            BotCommand("results", "Barcha natijalar"),
            BotCommand("vazifalarim", "📚 Mening vazifalarim"),
            BotCommand("sinfxonalarim", "🏫 Mening sinfxonalarim va ustozlarim"),
            BotCommand("profile", "Shaxsiy profil"),
            BotCommand("tests", "Mavjud testlar"),
            BotCommand("essays", "Esse mavzulari"),
            BotCommand("essay_submit", "Esseni botda topshirish"),
            BotCommand("cancel_essay", "Esse yuborishni bekor qilish"),
            BotCommand("leaderboard", "Reyting"),
            BotCommand("streak", "Kunlik streak"),
            BotCommand("daily", "Kunlik vazifalar"),
            BotCommand("essay", "Esse topshirish (matn/rasm)"),
            BotCommand("certificates", "📜 Mening sertifikatlarim"),
            BotCommand("plans", "Tariflar va narxlar"),
            BotCommand("buy", "Tarif sotib olish (karta / vaucher)"),
            BotCommand("myplan", "Mening platforma tarifim"),
            BotCommand("mytuition", "Kurs to'lovlari"),
            BotCommand("myattendance", "📅 Mening davomatim"),
            BotCommand("course_payment", "Mening to'lov holatim"),
            BotCommand("payment_history", "To'lovlar tarixi"),
            BotCommand("payment_proof", "To'lov dalilini yuborish"),
            BotCommand("weekly_report", "Haftalik guruh hisobotlari"),
            BotCommand("group_payments", "Guruh bo'yicha jami to'lovlar"),
            BotCommand("limits", "Qolgan limitingiz"),
            BotCommand("paysupport", "To'lov bo'yicha yordam"),
            BotCommand("cancel", "Joriy amalni bekor qilish"),
            BotCommand("premium", "Premium obuna"),
            BotCommand("groups", "🏫 Guruhlarim (o'qituvchi)"),
            BotCommand("attendance", "🗓 Davomat olish"),
            BotCommand("attendance_report", "📊 Davomat hisoboti"),
            BotCommand("students", "👥 Guruh o'quvchilari"),
            BotCommand("essay_results", "📝 Guruh esse natijalari"),
            BotCommand("group_report", "📈 Guruh hisoboti"),
            BotCommand("arena", "⚔️ 1v1 Arena — ELO reyting"),
            BotCommand("arena_join", "Invite kod bilan xonaga qo'shilish"),
        ]
    )
    logger.info("Bot commands menu set.")

    # Register persistent Telegram chat Menu Button opening the GRANDEC Mini App
    if hasattr(app.bot, "set_chat_menu_button"):
        try:
            from telegram import MenuButtonWebApp

            site_url = _site_url()
            await app.bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="GRANDEC",
                    web_app=WebAppInfo(url=site_url),
                )
            )
            logger.info("Bot chat menu button registered for %s", site_url)
        except Exception as exc:
            logger.warning("Could not set Telegram chat menu button: %s", exc)


# ===========================================================================
# 2 & 3-MODUL: Ustozlar Moliya CRM (/finance) va 4-MODUL: Lug'at (/vocab)
# ===========================================================================


async def finance_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Ustozlar uchun oylik moliyaviy hisobot va qarzdorlar boshqaruvi.
    /finance
    """
    if not update.effective_user or not update.message:
        return

    from apps.accounts.models import User
    from apps.courses.models import StudentGroup, GroupEnrollment
    from apps.webapi.views_crm import sync_group_students
    from asgiref.sync import sync_to_async

    user = await sync_to_async(
        lambda: User.objects.filter(
            telegram_chat_id=update.effective_user.id, is_active=True, telegram_identity_verified_at__isnull=False,
        ).first()
    )()

    if not user:
        await update.message.reply_text(
            "⚠️ Sizning Telegram hisobingiz platformaga ulanmagan.\n"
            "Avval saytga kirib yoki /start bosib profilingizni bog'lang."
        )
        return

    # Ustoz yoki admin bo'lishi kerak
    if user.role not in (User.Role.TEACHER, User.Role.ADMIN) and not user.is_superuser:
        await update.message.reply_text(
            "ℹ️ <b>/finance</b> buyrug'i faqat ustozlar va markaz ma'murlari uchun mo'ljallangan.\n\n"
            "O'quvchi sifatida to'lovingizni tekshirish uchun: <b>/mytuition</b> buyrug'idan foydalaning.",
            parse_mode="HTML",
        )
        return

    def get_finance_data():
        from django.utils import timezone

        groups = StudentGroup.objects.filter(teacher=user)
        total_students = 0
        total_collected = 0
        total_pending = 0
        debtors = []
        today = timezone.localdate()

        for g in groups:
            sync_group_students(g)
            enrollments = g.group_enrollments.filter(is_active=True).select_related(
                "student"
            )
            for e in enrollments:
                total_students += 1
                e.update_status(today)
                if e.payment_status == GroupEnrollment.PaymentStatus.PAID:
                    total_collected += float(e.monthly_fee)
                else:
                    total_pending += float(e.monthly_fee)
                    debtors.append(
                        {
                            "name": e.student.get_full_name(),
                            "group": g.name,
                            "due": e.next_payment_due.strftime("%d.%m.%Y")
                            if e.next_payment_due
                            else "Muddatsiz",
                            "fee": float(e.monthly_fee),
                            "status": "Muddati o'tgan"
                            if e.payment_status == GroupEnrollment.PaymentStatus.OVERDUE
                            else "To'lov yaqin",
                        }
                    )
        return {
            "groups_count": groups.count(),
            "total_students": total_students,
            "total_collected": total_collected,
            "total_pending": total_pending,
            "debtors": debtors,
        }

    data = await sync_to_async(get_finance_data)()

    groups_cnt = data["groups_count"]
    tot_st = data["total_students"]
    coll_str = f"{data['total_collected']:,.0f} so'm".replace(",", " ")
    pend_str = f"{data['total_pending']:,.0f} so'm".replace(",", " ")
    debtors_list = data["debtors"]

    lines = [
        f"📊 <b>USTOZ MOLIYAVIY XULOSASI (CRM)</b>",
        f"━━━━━━━━━━━━━━━━━━",
        f"👥 Guruhlar soni: <b>{groups_cnt} ta</b>",
        f"🎓 Umumiy o'quvchilar: <b>{tot_st} nafar</b>",
        f"🟢 Yig'ilgan tushum: <b>{coll_str}</b>",
        f"🔴 Kutilayotgan qarzdorlik: <b>{pend_str}</b>",
        f"━━━━━━━━━━━━━━━━━━",
    ]

    if debtors_list:
        lines.append(f"⚠️ <b>Qarzdor o'quvchilar ({len(debtors_list)} nafar):</b>")
        for idx, d in enumerate(debtors_list[:10], 1):
            fee_d = f"{d['fee']:,.0f} so'm".replace(",", " ")
            lines.append(
                f"{idx}. <b>{d['name']}</b> ({d['group']}) — {fee_d} [{d['status']}]"
            )
        if len(debtors_list) > 10:
            lines.append(f"<i>...va yana {len(debtors_list) - 10} nafar o'quvchi</i>")
    else:
        lines.append("🎉 Barcha o'quvchilar to'lovlarni o'z vaqtida amalga oshirgan!")

    keyboard = []
    if debtors_list:
        keyboard.append(
            [
                InlineKeyboardButton(
                    "📢 Barcha qarzdorlarga eslatma yuborish",
                    callback_data="crm_remind_all_debtors",
                )
            ]
        )

    reply_markup = InlineKeyboardMarkup(keyboard) if keyboard else None
    await update.message.reply_text(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=reply_markup,
    )


async def vocab_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    O'quvchilar uchun Ebbinghaus interval takrorlash viktorinasi (/vocab).
    Bugungi adashgan 5 ta eng qiyin so'z.
    """
    if not update.effective_user or not update.message:
        return

    from apps.accounts.models import User
    from apps.vocabulary.models import StudentWordMistake
    from asgiref.sync import sync_to_async
    import random

    user = await sync_to_async(
        lambda: User.objects.filter(
            telegram_chat_id=update.effective_user.id, is_active=True, telegram_identity_verified_at__isnull=False,
        ).first()
    )()

    if not user:
        await update.message.reply_text(
            "⚠️ So'zlar viktorinasini boshlash uchun Telegram hisobingizni saytga bog'lang (/start)."
        )
        return

    def get_vocab_word():
        mistakes = list(
            StudentWordMistake.objects.filter(student=user, is_mastered=False).order_by(
                "-mistake_count", "next_review_at"
            )[:10]
        )
        if mistakes:
            chosen = random.choice(mistakes)
            word = chosen.word
            meaning = chosen.translation_uz or chosen.definition or "To'g'ri tarjima"
            streak = chosen.consecutive_correct_streak
            mistake_id = chosen.id
        else:
            samples = [
                ("resilient", "bardoshli, chidamli"),
                ("persistent", "qat'iyatli, sobitqadam"),
                ("meticulous", "o'ta ehtiyotkor"),
                ("ubiquitous", "hamma joyda uchraydigan"),
                ("lucid", "aniq, tushunarli"),
            ]
            chosen_s = random.choice(samples)
            word = chosen_s[0]
            meaning = chosen_s[1]
            streak = 0
            mistake_id = 0

        distractors = [
            "tezkor qaror",
            "qoniqarsiz natija",
            "noma'lum xulosa",
            "qarama-qarshi holat",
        ]
        opts = [meaning] + random.sample(distractors, 3)
        random.shuffle(opts)
        return {
            "id": mistake_id,
            "word": word,
            "correct": meaning,
            "options": opts,
            "streak": streak,
        }

    vocab_data = await sync_to_async(get_vocab_word)()

    # Send as Telegram Poll (Quiz)
    correct_idx = vocab_data["options"].index(vocab_data["correct"])
    poll_question = f"🧠 '{vocab_data['word']}' so'zining to'g'ri tarjimasi qaysi? (Streak: {vocab_data['streak']}/3)"

    await context.bot.send_poll(
        chat_id=update.effective_chat.id,
        question=poll_question,
        options=vocab_data["options"],
        type="quiz",
        correct_option_id=correct_idx,
        is_anonymous=False,
        explanation=f"'{vocab_data['word']}' = {vocab_data['correct']}. Ketma-ket 3 marta to'g'ri topsangiz, to'liq yod olinadi!",
    )
