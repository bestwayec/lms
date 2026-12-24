"""Telegram chat test flow backed by the same server attempt services as web/TMA.

/start → Testlar → Fan → Test → Boshlash/Davom ettirish → savol (inline) →
Yakunlash → natija.

Everything that matters lives on the server, never in bot memory:
- the test list is ``visible_tests`` for the sender (group/PRO/audience policy);
- starting goes through ``StartAttemptService`` (one IN_PROGRESS attempt per test, so a test begun on
  the web continues here and vice versa);
- answers go through ``SaveAnswerService`` (deadline, ownership, upsert);
- finishing goes through ``SubmitAttemptService`` with a deterministic
  idempotency key, so a double tap or a late callback yields one result;
- question/choice order and saved answers come from ``AttemptDetailSerializer``,
  exactly what the web exam renders, and never include answer keys.

Callback data (``ct:`` prefix, < 64 bytes):
  ct:s:<subject>            list tests of a subject
  ct:t:<test_id>            test card
  ct:go:<test_id>           start or resume
  ct:q:<attempt>:<idx>      show question idx
  ct:a:<attempt>:<idx>:<choice_id>  answer
  ct:f:<attempt>            finish confirmation
  ct:fc:<attempt>           submit
"""

from __future__ import annotations

import html
import logging
from typing import Any

from asgiref.sync import sync_to_async
from django.conf import settings
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update, WebAppInfo
from telegram.error import BadRequest
from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)

PREFIX = "ct:"
SUBJECTS: list[tuple[str, str]] = [
    ("english", "🇬🇧 Ingliz tili"),
    ("chemistry", "🧪 Kimyo"),
    ("biology", "🧬 Biologiya"),
    ("law", "⚖️ Huquq"),
    ("uzbek", "🇺🇿 Ona tili"),
]
CHAT_QUESTION_TYPES = {"single", "SINGLE"}
PAGE_SIZE = 8


def _site() -> str:
    return getattr(settings, "SITE_URL", "https://grandec.uz").rstrip("/")


def _e(value: Any) -> str:
    return html.escape(str(value or ""))


# ---------------------------------------------------------------------------
# Server-side helpers (sync, run through sync_to_async)
# ---------------------------------------------------------------------------
def _user_for(telegram_id: int):
    """Only verified, active accounts may take tests in chat."""
    from apps.accounts.models import User

    return (
        User.objects.filter(
            telegram_chat_id=telegram_id,
            is_active=True,
            telegram_identity_verified_at__isnull=False,
        ).first()
    )


def _visible_qs(user):
    from django.db.models import Q

    from apps.tests.models import Test, TestAttempt
    from apps.tests.visibility import visible_tests

    catalogue = Test.objects.filter(is_active=True, status="published")
    owned_attempts = TestAttempt.objects.filter(
        student=user, status=TestAttempt.Status.IN_PROGRESS, trial_part__isnull=True,
    )
    return catalogue.filter(
        Q(pk__in=visible_tests(catalogue, user).values("pk"))
        | Q(pk__in=owned_attempts.values("test_id"))
    )


def _list_tests(user, subject: str, page: int) -> tuple[list[dict], bool]:
    from apps.tests.models import TestAttempt

    offset = page * PAGE_SIZE
    tests = list(
        _visible_qs(user).filter(subject=subject).order_by("-created_at", "-id")[offset:offset + PAGE_SIZE + 1]
    )
    has_next = len(tests) > PAGE_SIZE
    tests = tests[:PAGE_SIZE]
    open_ids = set(
        TestAttempt.objects.filter(
            student=user, status=TestAttempt.Status.IN_PROGRESS, test_id__in=[t.id for t in tests]
        ).values_list("test_id", flat=True)
    )
    return [{"id": t.id, "title": t.title, "resume": t.id in open_ids} for t in tests], has_next


def _is_chat_compatible(test) -> bool:
    return not (
        test.sections.exists()
        or test.passages.exists()
        or getattr(test, "audio_url", None)
        or test.questions.exclude(question_type__in=CHAT_QUESTION_TYPES).exists()
    )


def _test_card(user, test_id: int) -> dict | None:
    from apps.tests.models import TestAttempt

    test = _visible_qs(user).filter(id=test_id).first()
    if not test:
        return None
    return {
        "id": test.id,
        "title": test.title,
        "subject": test.get_subject_display(),
        "questions": test.questions.count(),
        "minutes": test.time_limit_minutes if test.has_time_limit else 0,
        "chat_ok": _is_chat_compatible(test),
        "resume": TestAttempt.objects.filter(
            student=user, test=test, status=TestAttempt.Status.IN_PROGRESS
        ).exists(),
    }


def _start(user, test_id: int) -> tuple[int | None, str]:
    """Start or resume through the web's quota + start services."""
    from django.db import transaction

    from apps.payments.entitlements import QuotaDenied
    from apps.tests.services import (
        StartAttemptService,
        TestAccessDeniedError,
        TestPinRequiredError,
    )

    test = _visible_qs(user).filter(id=test_id).first()
    if not test:
        return None, "Test topilmadi yoki sizga ochiq emas."
    if not _is_chat_compatible(test):
        return None, "Bu testni Mini App yoki saytda oching."
    try:
        with transaction.atomic():
            # Strict, exactly like the web join path: AttemptDetailSerializer ships
            # the authored explanation for every question of a practice attempt, so
            # a practice start would hand the answer key to the chat. Strict also
            # keeps the attempt eligible for official RASH calibration.
            attempt = StartAttemptService.execute(test_id=test_id, student=user, mode="strict")
    except TestPinRequiredError:
        return None, "Bu test PIN-kod bilan ochiladi. Uni Mini App yoki saytda boshlang."
    except TestAccessDeniedError as exc:
        return None, str(exc) or "Bu testga ruxsatingiz yo'q."
    except QuotaDenied as exc:
        return None, str(exc) or "Test limiti tugagan."
    except ValueError as exc:
        return None, str(exc)
    return attempt.id, ""


def _attempt_view(user, attempt_id: int) -> dict | None:
    """Questions exactly as the web exam receives them (order, saved answers, no keys)."""
    from apps.tests.models import TestAttempt
    from apps.tests.serializers import AttemptDetailSerializer

    attempt = TestAttempt.objects.select_related("test").filter(id=attempt_id, student=user).first()
    if not attempt:
        return None
    chat_ok = _is_chat_compatible(attempt.test)
    data = AttemptDetailSerializer(attempt).data if chat_ok else {}
    questions = [
        {
            "id": q["id"],
            "text": q.get("text", ""),
            "type": q.get("question_type", "single"),
            "choices": [{"id": c["id"], "text": c.get("text", "")} for c in q.get("choices", [])],
            "picked": list(q.get("selected_choice_ids") or []),
        }
        for q in data.get("questions", [])
    ]
    return {
        "id": attempt.id,
        "test_id": attempt.test_id,
        "title": attempt.test.title,
        "status": attempt.status,
        "chat_ok": chat_ok,
        "questions": questions,
    }


def _save(user, attempt_id: int, question_id: int, choice_id: int) -> str:
    from apps.tests.services import SaveAnswerService

    try:
        SaveAnswerService.execute(
            attempt_id=attempt_id, question_id=question_id, choice_ids=[choice_id], student=user
        )
    except ValueError as exc:
        return str(exc) or "Javob saqlanmadi."
    return ""


def _submit(user, attempt_id: int) -> dict:
    from apps.results.models import Result
    from apps.tests.models import TestAttempt
    from apps.tests.services import SubmitAttemptService

    attempt = TestAttempt.objects.filter(id=attempt_id, student=user).first()
    if not attempt:
        return {"error": "Urinish topilmadi."}
    if attempt.status == TestAttempt.Status.IN_PROGRESS:
        if not _is_chat_compatible(attempt.test):
            return {"continue_test_id": attempt.test_id}
        try:
            result = SubmitAttemptService.execute(
                attempt_id=attempt_id, student=user, idempotency_key=f"tg-chat-{attempt_id}"
            )
        except ValueError as exc:
            attempt.refresh_from_db()
            if attempt.status == TestAttempt.Status.IN_PROGRESS:
                return {"error": str(exc) or "Yakunlab bo'lmadi."}
        else:
            _award_xp(user, attempt_id, result)
    row = Result.objects.filter(attempt_id=attempt_id).first()
    if not row:
        return {"pending": True}
    return {
        "result_id": row.id,
        "score": row.score,
        "max_score": getattr(row, "max_score", None),
        "percentage": row.percentage,
        "correct": getattr(row, "correct_answers", None),
        "total": getattr(row, "total_questions", None),
        "passed": row.is_passed,
        "grade": getattr(row, "rasch_grade", "") or "",
        "reason": getattr(row, "rasch_explanation", "") or "",
    }


def _award_xp(user, attempt_id: int, result) -> None:
    """Same XP rule as the web submit view (idempotent per attempt)."""
    try:
        from apps.accounts.gamification import award_educational_xp
        from apps.tests.models import TestAttempt
        from apps.tests.xp_rules import award_test_xp

        row = TestAttempt.objects.filter(pk=attempt_id).first()
        if (
            row is not None
            and not row.is_preview
            and not getattr(row, "trial_part_id", None)
            and getattr(result, "grading_status", "graded") == "graded"
        ):
            xp = award_test_xp(user, result, row)
            if xp > 0:
                award_educational_xp(
                    user,
                    event_type="test_completed",
                    reference_id=f"attempt_{attempt_id}",
                    xp_amount=xp,
                    metadata={"test_id": row.test_id, "score": str(getattr(result, "score", 0))},
                )
    except Exception as exc:  # XP must never block a result
        logger.warning("chat test xp skipped: %s", exc)


_run = sync_to_async


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
async def _edit_or_send(update: Update, text: str, markup: InlineKeyboardMarkup | None) -> None:
    query = update.callback_query
    if query and query.message:
        try:
            await query.edit_message_text(text, parse_mode="HTML", reply_markup=markup)
            return
        except BadRequest as exc:  # "message is not modified" or too old to edit
            if "not modified" in str(exc).lower():
                return
    target = getattr(update, "effective_message", None) or getattr(update, "message", None)
    if target:
        await target.reply_text(text, parse_mode="HTML", reply_markup=markup)


def _back_row(callback: str = "ct:home") -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton("⬅️ Orqaga", callback_data=callback)]


async def show_subjects(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = [
        [InlineKeyboardButton(label, callback_data=f"ct:s:{code}")] for code, label in SUBJECTS
    ]
    rows.append([InlineKeyboardButton("📱 Fast CBT (Mini App)", web_app=WebAppInfo(url=f"{_site()}/tma/?tab=tests"))])
    rows.append([InlineKeyboardButton("📝 Mock Test (#kod orqali)", callback_data="menu_mock_join")])
    rows.append([InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu_main")])
    await _edit_or_send(
        update,
        "📝 <b>Testlar</b>\n\nFanni tanlang. Savollarga shu chatda javob berasiz; "
        "boshlangan testni saytda yoki Mini App’da davom ettirish mumkin.",
        InlineKeyboardMarkup(rows),
    )


async def _need_account(update: Update) -> None:
    await _edit_or_send(
        update,
        "🔐 Test ishlash uchun Telegram hisobingiz saytdagi profilingizga tasdiqlangan holda "
        "bog'langan bo'lishi kerak. /start ni yuboring.",
        InlineKeyboardMarkup([[InlineKeyboardButton("🔗 Profil", url=f"{_site()}/profile")]]),
    )


async def _continue_full_exam(update: Update, test_id: int) -> None:
    await _edit_or_send(
        update,
        "Bu test chatda ishlamaydi. Mavjud urinishni to'liq imtihon oynasida davom ettiring.",
        InlineKeyboardMarkup([
            [InlineKeyboardButton("📱 Mini App’da ochish", web_app=WebAppInfo(url=f"{_site()}/tma/?test={test_id}"))],
            [InlineKeyboardButton("🌐 Imtihon oynasi", url=f"{_site()}/tests/{test_id}")],
            _back_row(),
        ]),
    )


async def _show_question(update: Update, user, attempt_id: int, idx: int | None = None, note: str = "") -> None:
    view = await _run(_attempt_view)(user, attempt_id)
    if not view:
        await _edit_or_send(update, "Urinish topilmadi.", InlineKeyboardMarkup([_back_row()]))
        return
    if view["status"] != "in_progress":
        await _show_result(update, user, attempt_id)
        return
    if not view["chat_ok"]:
        await _continue_full_exam(update, view["test_id"])
        return
    qs = view["questions"]
    if not qs:
        await _edit_or_send(update, "Bu testda savollar yo'q.", InlineKeyboardMarkup([_back_row()]))
        return
    if idx is None:  # first unanswered, else the last question
        idx = next((i for i, q in enumerate(qs) if not q["picked"]), len(qs) - 1)
    idx = max(0, min(idx, len(qs) - 1))
    q = qs[idx]
    answered = sum(1 for item in qs if item["picked"])
    lines = [
        f"📝 <b>{_e(view['title'])}</b>",
        f"Savol {idx + 1}/{len(qs)} · javob berilgan: {answered}",
        "",
        f"<b>{_e(q['text'])}</b>",
        "",
    ]
    letters = "ABCDEFGHIJ"
    rows: list[list[InlineKeyboardButton]] = []
    for i, ch in enumerate(q["choices"][: len(letters)]):
        mark = "✅ " if ch["id"] in q["picked"] else ""
        lines.append(f"{letters[i]}) {_e(ch['text'])}")
        rows.append([InlineKeyboardButton(f"{mark}{letters[i]}", callback_data=f"ct:a:{attempt_id}:{idx}:{ch['id']}")])
    # Two answer buttons per row keeps long lists compact on phones.
    rows = [sum(rows[i:i + 2], []) for i in range(0, len(rows), 2)]
    nav = []
    if idx > 0:
        nav.append(InlineKeyboardButton("⬅️ Oldingi", callback_data=f"ct:q:{attempt_id}:{idx - 1}"))
    if idx < len(qs) - 1:
        nav.append(InlineKeyboardButton("Keyingi ➡️", callback_data=f"ct:q:{attempt_id}:{idx + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton("🏁 Yakunlash", callback_data=f"ct:f:{attempt_id}")])
    if note:
        lines += ["", f"⚠️ {_e(note)}"]
    await _edit_or_send(update, "\n".join(lines), InlineKeyboardMarkup(rows))


async def _show_result(update: Update, user, attempt_id: int) -> None:
    res = await _run(_submit)(user, attempt_id)
    if res.get("continue_test_id"):
        await _continue_full_exam(update, res["continue_test_id"])
        return
    if res.get("error"):
        await _edit_or_send(
            update,
            f"⚠️ {_e(res['error'])}",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Qayta urinish", callback_data=f"ct:fc:{attempt_id}")], _back_row()]),
        )
        return
    if res.get("pending"):
        text = "⏳ Javoblaringiz qabul qilindi. Natija tekshiruvdan so'ng chiqadi."
        url = f"{_site()}/results"
    else:
        from apps.notifications.bot.entitlement_gate import bot_format_exam_summary

        summary_text = await _run(bot_format_exam_summary)(
            user,
            raw_score=float(res["score"]),
            max_score=float(res["max_score"]) if res.get("max_score") is not None else float(res.get("total") or 0),
            percentage=float(res["percentage"]),
            grade=str(res.get("grade") or ""),
            reason=str(res.get("reason") or ""),
        )
        text = "🏁 <b>Test yakunlandi</b>\n\n" + _e(summary_text)
        url = f"{_site()}/results/{res['result_id']}"
    await _edit_or_send(
        update,
        text,
        InlineKeyboardMarkup([
            [InlineKeyboardButton("📊 Batafsil natija", url=url)],
            [InlineKeyboardButton("📝 Boshqa testlar", callback_data="ct:home")],
        ]),
    )


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------
async def chat_test_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, data: str | None = None
) -> bool:
    query = update.callback_query
    data = data or (query.data if query else "") or ""
    if not query or not data.startswith(PREFIX):
        return False
    try:
        await query.answer()
    except Exception:
        pass
    tg_user = update.effective_user
    user = await _run(_user_for)(tg_user.id) if tg_user else None
    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else "home"
    try:
        if action == "home":
            await show_subjects(update, context)
        elif not user:
            await _need_account(update)
        elif action == "s":
            subject = parts[2]
            page = max(0, min(1000, int(parts[3]))) if len(parts) > 3 else 0
            label = dict(SUBJECTS).get(subject)
            if not label:
                await show_subjects(update, context)
                return True
            tests, has_next = await _run(_list_tests)(user, subject, page)
            if not tests:
                await _edit_or_send(
                    update,
                    f"{_e(label)}: hozircha sizga ochiq test yo'q.",
                    InlineKeyboardMarkup([_back_row(f"ct:s:{subject}:{page - 1}" if page else "ct:home")]),
                )
                return True
            rows = [
                [InlineKeyboardButton(("▶️ " if t["resume"] else "") + t["title"][:48], callback_data=f"ct:t:{t['id']}")]
                for t in tests
            ]
            navigation = []
            if page:
                navigation.append(InlineKeyboardButton("⬅️ Oldingi", callback_data=f"ct:s:{subject}:{page - 1}"))
            if has_next:
                navigation.append(InlineKeyboardButton("Keyingi ➡️", callback_data=f"ct:s:{subject}:{page + 1}"))
            if navigation:
                rows.append(navigation)
            rows.append(_back_row())
            await _edit_or_send(update, f"<b>{_e(label)}</b> — testni tanlang:", InlineKeyboardMarkup(rows))
        elif action == "t":
            card = await _run(_test_card)(user, int(parts[2]))
            if not card:
                await _edit_or_send(update, "Test topilmadi yoki sizga ochiq emas.", InlineKeyboardMarkup([_back_row()]))
                return True
            text = (
                f"📝 <b>{_e(card['title'])}</b>\n\n"
                f"📚 Fan: {_e(card['subject'])}\n"
                f"❓ Savollar: {card['questions']} ta\n"
                f"⏱ Vaqt: {str(card['minutes']) + ' daqiqa' if card['minutes'] else 'cheklanmagan'}"
            )
            rows = []
            if card["chat_ok"]:
                rows.append([InlineKeyboardButton(
                    "▶️ Davom ettirish" if card["resume"] else "🚀 Boshlash", callback_data=f"ct:go:{card['id']}"
                )])
            else:
                text += "\n\nℹ️ Bu test matn/audio/bo'limli formatda — Mini App yoki saytda ishlang."
            rows.append([InlineKeyboardButton("📱 Mini App’da ochish", web_app=WebAppInfo(url=f"{_site()}/tma/?test={card['id']}"))])
            rows.append(_back_row())
            await _edit_or_send(update, text, InlineKeyboardMarkup(rows))
        elif action == "go":
            test_id = int(parts[2])
            card = await _run(_test_card)(user, test_id)
            if card and not card["chat_ok"]:
                await _continue_full_exam(update, test_id)
                return True
            attempt_id, error = await _run(_start)(user, test_id)
            if not attempt_id:
                await _edit_or_send(
                    update,
                    f"⚠️ {_e(error)}",
                    InlineKeyboardMarkup([[InlineKeyboardButton("💳 Tariflar", url=f"{_site()}/pricing")], _back_row()]),
                )
                return True
            await _show_question(update, user, attempt_id)
        elif action == "q":
            await _show_question(update, user, int(parts[2]), int(parts[3]))
        elif action == "a":
            attempt_id, idx, choice_id = int(parts[2]), int(parts[3]), int(parts[4])
            view = await _run(_attempt_view)(user, attempt_id)
            if not view or view["status"] != "in_progress" or not 0 <= idx < len(view["questions"]):
                await _show_question(update, user, attempt_id)  # late callback → current state/result
                return True
            question = view["questions"][idx]
            if choice_id not in {c["id"] for c in question["choices"]}:
                await _show_question(update, user, attempt_id, idx)
                return True
            error = await _run(_save)(user, attempt_id, question["id"], choice_id)
            if error:
                await _show_question(update, user, attempt_id, idx, note=error)
                return True
            nxt = idx + 1 if idx + 1 < len(view["questions"]) else idx
            await _show_question(update, user, attempt_id, nxt)
        elif action == "f":
            attempt_id = int(parts[2])
            view = await _run(_attempt_view)(user, attempt_id)
            if not view:
                await _edit_or_send(update, "Urinish topilmadi.", InlineKeyboardMarkup([_back_row()]))
                return True
            if view["status"] != "in_progress":
                await _show_result(update, user, attempt_id)
                return True
            if not view["chat_ok"]:
                await _continue_full_exam(update, view["test_id"])
                return True
            total = len(view["questions"])
            done = sum(1 for q in view["questions"] if q["picked"])
            await _edit_or_send(
                update,
                f"🏁 <b>Yakunlaysizmi?</b>\n\nJavob berilgan: {done}/{total}\nJavobsiz: {total - done}",
                InlineKeyboardMarkup([
                    [InlineKeyboardButton("✅ Ha, yakunlash", callback_data=f"ct:fc:{attempt_id}")],
                    [InlineKeyboardButton("↩️ Savollarga qaytish", callback_data=f"ct:q:{attempt_id}:0")],
                ]),
            )
        elif action == "fc":
            await _show_result(update, user, int(parts[2]))
        else:
            await show_subjects(update, context)
    except (ValueError, IndexError):
        await show_subjects(update, context)
    return True
