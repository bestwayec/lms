"""
Telegram Bot Service — send notifications via Telegram Bot API.

Uses httpx (async HTTP client) for non-blocking requests.
Logs every attempt to NotificationLog for audit trail.

Message types:
    1. Test result notification — score, percentage, pass/fail status.
    2. Certificate notification — certificate number + PDF document.
    3. General notification — arbitrary text message.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)


class TelegramService:
    """
    Telegram Bot API xizmati.

    Barcha xabarlar NotificationLog modelida qayd etiladi.
    Xatolik bo'lsa ham log yoziladi (audit trail).

    Message types:
        1. Test result notification — score, percentage, pass/fail status.
        2. Certificate notification — certificate number + PDF document.
        3. Essay graded notification — AI/teacher grading result.
        4. General notification — arbitrary text message.
        5. Inline keyboard — interactive buttons.
    """

    API_BASE = "https://api.telegram.org"

    @classmethod
    def _get_bot_token(cls) -> str:
        """Bot token olish."""
        token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")
        if not token:
            raise ValueError("TELEGRAM_BOT_TOKEN sozlanmagan.")
        return token

    @classmethod
    def _get_api_url(cls, method: str) -> str:
        """Full API URL generatsiya qilish."""
        return f"{cls.API_BASE}/bot{cls._get_bot_token()}/{method}"

    # -----------------------------------------------------------------------
    # Utility methods
    # -----------------------------------------------------------------------

    @classmethod
    def send_message_with_keyboard(
        cls,
        chat_id: int,
        text: str,
        buttons: list[list[dict]] | None = None,
        parse_mode: str = "Markdown",
        notification_type: str = "general",
        recipient: Any = None,
        title: str = "",
    ) -> dict[str, Any]:
        """
        Inline keyboard bilan xabar yuborish.

        buttons format: [[{"text": "Tugma", "url": "..."}, ...], ...]
        Yoki callback_data: [[{"text": "Tugma", "callback_data": "..."}, ...]]
        """
        from apps.notifications.models import NotificationLog

        log_entry = NotificationLog.objects.create(
            recipient=recipient,
            channel=NotificationLog.Channel.TELEGRAM,
            notification_type=notification_type,
            title=title,
            message=text,
            status=NotificationLog.Status.PENDING,
        )

        try:
            url = cls._get_api_url("sendMessage")
            payload: dict[str, Any] = {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": parse_mode,
            }

            if buttons:
                payload["reply_markup"] = {"inline_keyboard": buttons}

            with httpx.Client(timeout=10.0) as client:
                response = client.post(url, json=payload)
                data = response.json()

            if data.get("ok"):
                message_id = data["result"]["message_id"]
                log_entry.status = NotificationLog.Status.SENT
                log_entry.external_id = str(message_id)
                log_entry.sent_at = timezone.now()
                log_entry.save(update_fields=["status", "external_id", "sent_at"])
                return {"success": True, "message_id": message_id, "error": None}
            else:
                error_msg = data.get("description", "Unknown error")
                log_entry.status = NotificationLog.Status.FAILED
                log_entry.error_message = error_msg
                log_entry.save(update_fields=["status", "error_message"])
                return {"success": False, "message_id": None, "error": error_msg}

        except Exception as e:
            log_entry.status = NotificationLog.Status.FAILED
            log_entry.error_message = str(e)
            log_entry.save(update_fields=["status", "error_message"])
            return {"success": False, "message_id": None, "error": str(e)}

    @classmethod
    def answer_callback_query(
        cls,
        callback_query_id: str,
        text: str = "",
        show_alert: bool = False,
    ) -> dict[str, Any]:
        """Callback query ga javob berish (tugma bosilganda)."""
        try:
            url = cls._get_api_url("answerCallbackQuery")
            payload = {
                "callback_query_id": callback_query_id,
                "text": text,
                "show_alert": show_alert,
            }
            with httpx.Client(timeout=5.0) as client:
                response = client.post(url, json=payload)
                return response.json()
        except Exception as e:
            logger.error("answerCallbackQuery failed: %s", e)
            return {"ok": False, "error": str(e)}

    @classmethod
    def send_essay_graded(
        cls,
        chat_id: int,
        submission: Any,
        recipient: Any = None,
    ) -> dict[str, Any]:
        """
        AI baholagan esse natijasi haqida xabar yuborish va harakat tugmalarini ulash:
        [ 🪄 AI orqali qayta yozish ] va [ 👨‍🏫 O'qituvchiga tekshirtirish ].
        """
        topic_title = submission.topic.title if submission.topic else "Erkin mavzu"
        score = (
            str(submission.total_score) if submission.total_score is not None else "-"
        )
        max_score = str(submission.max_score) if submission.max_score else "20"
        is_passed = bool(submission.is_passed)
        converted = submission.converted_score
        status_line = (
            "✅ Tabriklaymiz — o'tdingiz!" if is_passed else "❌ Afsuski — o'tmadingiz."
        )

        text = (
            f"🤖 *Essingiz baholandi!*\n\n"
            f"📚 Mavzu: *{topic_title}*\n"
            f"📊 Ball: *{score}/{max_score}*"
        )
        if converted is not None:
            text += f"\n📈 Umumiy tizimda: *{converted}/75*"
        text += f"\n{status_line}\n\n"

        from apps.essays.models import EssayCriterionScore

        crit_maxes = EssayCriterionScore.CRITERION_MAX_SCORES

        criteria_lines = []
        try:
            if hasattr(submission, "criteria") and submission.criteria.exists():
                for c in submission.criteria.order_by("criterion_id"):
                    c_max = crit_maxes.get(c.criterion_id, 2.0)
                    criteria_lines.append(
                        f"  • {c.criterion_id}. {c.name}: *{c.score}/{c_max}*"
                    )
        except Exception:
            pass
        if criteria_lines:
            text += (
                "📋 *12 Mezon bo'yicha tahlil:*\n"
                + "\n".join(criteria_lines[:12])
                + "\n\n"
            )

        raw_res = getattr(submission, "raw_result", {}) or {}
        spelling_errors = raw_res.get("spelling_errors", [])
        if spelling_errors:
            text += f"✍️ *Topilgan imlo xatolari ({len(spelling_errors)} ta):*\n"
            for se in spelling_errors[:4]:
                text += f"  • _{se.get('word', '')}_ ➔ *{se.get('correction', '')}* ({se.get('explanation', '')})\n"
            text += "\n"

        if getattr(submission, "summary", ""):
            text += f"💬 *Xulosa:* _{submission.summary}_\n\n"
        text += "Quyidagi tugmalar orqali esseni AI bilan mukammallashtirishingiz, ustozga yuborishingiz yoki PDF sertifikatini yuklab olishingiz mumkin 👇"

        site_url = getattr(settings, "SITE_URL", "http://localhost:8000").rstrip("/")
        buttons = [
            [
                {
                    "text": "🪄 AI tahririni ko'rish",
                    "callback_data": f"essay_improve:{submission.id}",
                },
                {
                    "text": "👨‍🏫 O'qituvchiga tekshirtirish",
                    "callback_data": f"essay_review:{submission.id}",
                },
            ],
            [
                {
                    "text": "📄 Batafsil PDF xulosa",
                    "callback_data": f"essay_pdf:{submission.id}",
                },
            ],
            [
                {
                    "text": "🌐 Web'da ko'rish",
                    "url": f"{site_url}/essays/result/{submission.id}/",
                },
                {"text": "🏠 Bosh menyu", "callback_data": "menu_main"},
            ],
        ]

        return cls.send_message_with_keyboard(
            chat_id=chat_id,
            text=text,
            buttons=buttons,
            parse_mode="Markdown",
            notification_type="essay_graded",
            recipient=recipient or submission.student,
            title=f"Esse baholandi: {topic_title}",
        )

    @classmethod
    def send_essay_graded_by_teacher(
        cls,
        chat_id: int,
        student_name: str,
        topic_title: str,
        ai_score: str,
        teacher_score: str,
        max_score: str,
        converted_score: int | None,
        recipient: Any = None,
    ) -> dict[str, Any]:
        """
        O'qituvchi baholagan esse natijasi haqida o'quvchiga xabar.

        Args:
            chat_id: Telegram chat ID.
            student_name: O'quvchi ismi.
            topic_title: Esse mavzusi.
            ai_score: AI bergan ball (masalan "18").
            teacher_score: O'qituvchi bergan ball (masalan "20").
            max_score: Maksimal ball (masalan "24").
            converted_score: 75 balllik shkalada (masalan 62).
            recipient: User instance (NotificationLog uchun).
        """
        text = (
            f"📝 *Esse Baholandi!*\n\n"
            f"👤 O'quvchi: *{student_name}*\n"
            f"📚 Mavzu: *{topic_title}*\n\n"
            f"🤖 AI bahosi: *{ai_score}/{max_score}*\n"
            f"👨‍🏫 O'qituvchi bahosi: *{teacher_score}/{max_score}*\n"
        )
        if converted_score is not None:
            text += f"📊 Umumiy: *{converted_score}/75*\n"
        text += (
            f"\n✅ O'qituvchi sizning essingizni ko'rib chiqdi."
            f"\n🔗 Natijani ko'rish: /essays/result/"
        )

        return cls._send_message(
            chat_id=chat_id,
            text=text,
            parse_mode="Markdown",
            notification_type="essay_graded",
            recipient=recipient,
            title=f"Esse baholandi: {topic_title}",
        )

    @classmethod
    def send_message(
        cls,
        chat_id: int,
        text: str,
        parse_mode: str = "HTML",
        recipient: Any = None,
        title: str = "Xabar",
    ) -> dict[str, Any]:
        """Convenience method for sending arbitrary text messages."""
        return cls.send_general_notification(
            chat_id=chat_id,
            text=text,
            title=title,
            recipient=recipient,
            parse_mode=parse_mode,
        )

    @classmethod
    def send_general_notification(
        cls,
        chat_id: int,
        text: str,
        title: str = "Bildirishnoma",
        recipient: Any = None,
        parse_mode: str = "HTML",
    ) -> dict[str, Any]:
        """Send generic text notification to chat_id."""
        return cls._send_message(
            chat_id=chat_id,
            text=text,
            parse_mode=parse_mode,
            notification_type="general",
            recipient=recipient,
            title=title,
        )

    @classmethod
    def send_essay_review_requested(
        cls,
        chat_id: int,
        teacher_name: str,
        student_name: str,
        topic_title: str,
        reason: str,
        submission_id: int,
        recipient: Any = None,
    ) -> dict[str, Any]:
        """
        O'quvchi ustozdan tekshirish so'raganda o'qituvchiga xabar.

        Args:
            chat_id: Telegram chat ID (o'qituvchining).
            teacher_name: O'qituvchi ismi.
            student_name: O'quvchi ismi.
            topic_title: Esse mavzusi.
            reason: O'quvchi sababi.
            submission_id: Submission ID.
            recipient: User instance.
        """
        text = (
            f"🔔 *Esse Tekshirish So'rovi*\n\n"
            f"👤 *{student_name}* sizning bahosingizga e'tiroz bildirdi.\n"
            f"📚 Mavzu: *{topic_title}*\n"
        )
        if reason:
            text += f"💬 Sabab: _{reason}_\n"
        text += f"\n🔗 Tekshirish: /essays/teacher/{submission_id}/review/"

        return cls._send_message(
            chat_id=chat_id,
            text=text,
            parse_mode="Markdown",
            notification_type="essay_review_request",
            recipient=recipient,
            title=f"Esse tekshirish so'rovi: {student_name}",
        )

    @classmethod
    def send_test_result(
        cls,
        chat_id: int,
        student_name: str,
        test_title: str,
        percentage: float,
        is_passed: bool,
        score: str,
        max_score: str,
        recipient: Any = None,
        attempt: Any = None,
        subject: str | None = None,
        dedup_key: str = "",
        lang: str | None = None,
    ) -> dict[str, Any]:
        """
        Test natijasi haqida xabar yuborish (UZ/RU/EN, Rasch vs English skill-distinct).

        Preserves Phase 2C NotificationLog.dedup_key idempotency.
        """
        from apps.notifications.card_i18n import lang_of
        from apps.tests.rash_architecture import assessment_subject, is_english_assessment
        from apps.tests.rash_subjects import subject_telegram_header

        test_obj = getattr(attempt, "test", None)
        resolved_subject = subject or (assessment_subject(test_obj) if test_obj is not None else "")
        english = (
            is_english_assessment(test_obj)
            if test_obj is not None
            else (str(resolved_subject or "").strip().lower() == "english")
        )
        eff_lang = (lang or (lang_of(recipient) if recipient is not None else "uz") or "uz").lower()[:2]
        if eff_lang not in ("uz", "ru", "en"):
            eff_lang = "uz"

        labels = {
            "uz": {
                "pass": "O'tdi",
                "fail": "O'tmadi",
                "greet_pass": "Tabriklaymiz",
                "greet_fail": "Afsuski",
                "test": "Test",
                "score": "Ball",
                "pct": "Foiz",
                "status": "Status",
                "band": "IELTS Band",
                "cefr": "CEFR darajasi",
                "skills": "Ko'nikmalar",
                "cert": "🏆 Sertifikatingiz tayyorlanmoqda!",
                "retry": "📚 Keyingi safar yaxshiroq tayyorlang!",
            },
            "ru": {
                "pass": "Сдан",
                "fail": "Не сдан",
                "greet_pass": "Поздравляем",
                "greet_fail": "К сожалению",
                "test": "Тест",
                "score": "Баллы",
                "pct": "Процент",
                "status": "Статус",
                "band": "IELTS Band",
                "cefr": "Уровень CEFR",
                "skills": "Навыки",
                "cert": "🏆 Ваш сертификат готовится!",
                "retry": "📚 Попробуйте ещё раз после подготовки!",
            },
            "en": {
                "pass": "Passed",
                "fail": "Not passed",
                "greet_pass": "Congratulations",
                "greet_fail": "Keep practicing",
                "test": "Test",
                "score": "Score",
                "pct": "Percentage",
                "status": "Status",
                "band": "IELTS Band",
                "cefr": "CEFR Level",
                "skills": "Skills",
                "cert": "🏆 Your certificate is being prepared!",
                "retry": "📚 Review your mistakes and try again!",
            },
        }[eff_lang]

        status_emoji = "✅" if is_passed else "❌"
        status_text = labels["pass"] if is_passed else labels["fail"]
        greeting = labels["greet_pass"] if is_passed else labels["greet_fail"]

        header = (
            "🇬🇧 *English Assessment Result*"
            if (english and eff_lang == "en")
            else ("🇬🇧 *Результат теста по английскому*" if (english and eff_lang == "ru") else subject_telegram_header(resolved_subject))
        )

        lines = [
            header,
            "",
            f"{greeting}, *{student_name}*!",
            "",
            f"📝 {labels['test']}: *{test_title}*",
            f"📊 {labels['score']}: *{score}/{max_score}*",
            f"📈 {labels['pct']}: *{percentage:.1f}%*",
        ]
        if english and attempt is not None:
            if getattr(attempt, "band_score", None) is not None:
                lines.append(f"🎯 {labels['band']}: *{attempt.band_score}*")
            if getattr(attempt, "cefr_level", ""):
                lines.append(f"🏅 {labels['cefr']}: *{attempt.cefr_level}*")
            sec = getattr(attempt, "section_scores", None) or {}
            if isinstance(sec, dict) and sec:
                skill_parts = []
                for sk, sv in sorted(sec.items()):
                    val = sv.get("band") if isinstance(sv, dict) and sv.get("band") is not None else (
                        sv.get("percentage") if isinstance(sv, dict) else sv
                    )
                    if val is not None:
                        skill_parts.append(f"{sk}: {val}")
                if skill_parts:
                    lines.append(f"🧭 {labels['skills']}: " + ", ".join(skill_parts))
        lines.append(f"📋 {labels['status']}: {status_text} {status_emoji}")
        lines.append("")
        lines.append(labels["cert"] if is_passed else labels["retry"])
        text = "\n".join(lines)

        effective_dedup = (
            dedup_key
            or (
                f"tg:test_result:attempt:{attempt.pk}"
                if attempt is not None and getattr(attempt, "pk", None)
                else ""
            )
        )
        return cls._send_message(
            chat_id=chat_id,
            text=text,
            parse_mode="Markdown",
            notification_type="test_result",
            recipient=recipient,
            attempt=attempt,
            title=f"Test natijasi: {test_title}",
            dedup_key=effective_dedup,
        )

    @classmethod
    def send_certificate(
        cls,
        chat_id: int,
        student_name: str,
        certificate_number: str,
        course_title: str,
        pdf_file_path: str | None = None,
        recipient: Any = None,
        certificate: Any = None,
        dedup_key: str = "",
    ) -> dict[str, Any]:
        """
        Sertifikat haqida xabar + PDF fayl yuborish.

        Agar pdf_file_path bo'lsa, document sifatida yuboriladi.
        Aks holda, faqat matn xabar yuboriladi.

        Args:
            chat_id: Telegram chat ID.
            student_name: O'quvchi ismi.
            certificate_number: Sertifikat raqami.
            course_title: Kurs nomi.
            pdf_file_path: PDF fayl yo'li (None bo'lsa faqat matn).
            recipient: User instance.
            certificate: Certificate instance.

        Returns:
            {"success": bool, "message_id": int|None, "error": str|None}
        """
        text = (
            f"📜 *Sertifikat Tayyor!*\n\n"
            f"Tabriklaymiz, *{student_name}*!\n\n"
            f"📋 Sertifikat raqami: *{certificate_number}*\n"
            f"📚 Kurs: *{course_title}*\n\n"
            f"🔗 Tekshirish: /verify/{certificate_number}/\n\n"
            f"PDF fayl quyida yuborilmoqda..."
        )

        cert_id = getattr(certificate, "pk", None)
        msg_dedup = dedup_key or (f"tg:cert:msg:{cert_id}" if cert_id else "")
        doc_dedup = f"{dedup_key}:pdf" if dedup_key else (f"tg:cert:pdf:{cert_id}" if cert_id else "")

        # Matn xabarini yuborish
        result = cls._send_message(
            chat_id=chat_id,
            text=text,
            parse_mode="Markdown",
            notification_type="certificate",
            recipient=recipient,
            certificate=certificate,
            title=f"Sertifikat: {certificate_number}",
            dedup_key=msg_dedup,
        )

        # Agar PDF fayl bo'lsa, document sifatida yuborish
        if pdf_file_path and result.get("success"):
            cls._send_document(
                chat_id=chat_id,
                file_path=pdf_file_path,
                caption=f"Sertifikat: {certificate_number}",
                recipient=recipient,
                certificate=certificate,
                dedup_key=doc_dedup,
            )

        return result

    # -----------------------------------------------------------------------
    # Internal methods
    # -----------------------------------------------------------------------

    @classmethod
    def _claim_log_entry(
        cls,
        *,
        recipient: Any,
        channel: str,
        notification_type: str,
        title: str,
        message: str,
        attempt: Any = None,
        certificate: Any = None,
        dedup_key: str = "",
    ) -> tuple[Any, bool]:
        """Atomically claim or reuse a NotificationLog row.

        Returns (log_entry, should_send). When ``dedup_key`` already has a
        SENT or PENDING log entry, returns (existing, False) so retries never
        duplicate notifications.
        """
        from django.db import connection, transaction
        from django.utils import timezone
        from apps.notifications.models import NotificationLog

        if recipient is None:
            return None, True

        clean_key = (dedup_key or "").strip()[:120]
        safe_title = (title or "")[:255]
        if not clean_key:
            try:
                entry = NotificationLog.objects.create(
                    recipient=recipient,
                    channel=channel,
                    notification_type=notification_type,
                    title=safe_title,
                    message=message,
                    status=NotificationLog.Status.PENDING,
                    related_test_attempt=attempt,
                    related_certificate=certificate,
                )
                return entry, True
            except Exception as e:
                logger.warning("Could not create NotificationLog: %s", e)
                return None, True

        # Single-query atomic claim: INSERT ... ON CONFLICT DO NOTHING RETURNING id
        # never raises IntegrityError (no nested SAVEPOINT needed) and avoids a
        # pre-SELECT on the common first-send path while preserving full idempotency.
        try:
            now = timezone.now()
            db_now = NotificationLog._meta.get_field("created_at").get_db_prep_save(
                now, connection=connection
            )
            table = connection.ops.quote_name(NotificationLog._meta.db_table)
            with connection.cursor() as cursor:
                cursor.execute(
                    f"INSERT INTO {table} "
                    "(recipient_id, channel, notification_type, title, message, status, "
                    "external_id, error_message, related_test_attempt_id, related_certificate_id, "
                    "related_essay_submission_id, dedup_key, created_at, sent_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT DO NOTHING RETURNING id",
                    [
                        recipient.pk,
                        channel,
                        notification_type,
                        safe_title,
                        message,
                        NotificationLog.Status.PENDING,
                        "",
                        "",
                        getattr(attempt, "pk", None),
                        getattr(certificate, "pk", None),
                        None,
                        clean_key,
                        db_now,
                        None,
                    ],
                )
                row = cursor.fetchone()
            if row:
                entry = NotificationLog(
                    id=row[0],
                    recipient=recipient,
                    channel=channel,
                    notification_type=notification_type,
                    title=safe_title,
                    message=message,
                    status=NotificationLog.Status.PENDING,
                    related_test_attempt=attempt,
                    related_certificate=certificate,
                    dedup_key=clean_key,
                    created_at=now,
                )
                entry._state.adding = False
                entry._state.db = connection.alias
                return entry, True

            with transaction.atomic():
                existing = (
                    NotificationLog.objects.select_for_update()
                    .filter(dedup_key=clean_key)
                    .first()
                )
                if existing is not None:
                    if existing.status in (
                        NotificationLog.Status.SENT,
                        NotificationLog.Status.PENDING,
                    ):
                        return existing, False
                    existing.status = NotificationLog.Status.PENDING
                    existing.error_message = ""
                    existing.title = safe_title
                    existing.message = message
                    existing.save(update_fields=["status", "error_message", "title", "message"])
                    return existing, True
            return None, False
        except Exception as e:
            logger.warning("Could not claim NotificationLog (%s): %s", clean_key, e)
            return None, True

    @classmethod
    def _send_message(
        cls,
        chat_id: int,
        text: str,
        parse_mode: str = "Markdown",
        notification_type: str = "general",
        recipient: Any = None,
        attempt: Any = None,
        certificate: Any = None,
        title: str = "",
        dedup_key: str = "",
    ) -> dict[str, Any]:
        """
        Telegram API orqali matn xabar yuborish.

        Har bir yuborilgan/yuborilmagan xabar NotificationLog ga yoziladi.
        """
        from apps.notifications.models import NotificationLog

        if recipient is None:
            from django.contrib.auth import get_user_model

            User = get_user_model()
            recipient = User.objects.filter(telegram_chat_id=chat_id).first()

        log_entry, should_send = cls._claim_log_entry(
            recipient=recipient,
            channel=NotificationLog.Channel.TELEGRAM,
            notification_type=notification_type,
            title=title,
            message=text,
            attempt=attempt,
            certificate=certificate,
            dedup_key=dedup_key,
        )
        if not should_send:
            return {
                "success": True,
                "deduplicated": True,
                "message_id": getattr(log_entry, "external_id", None) or None,
                "error": None,
            }

        try:
            url = cls._get_api_url("sendMessage")
            payload = {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": parse_mode,
            }

            with httpx.Client(timeout=10.0) as client:
                response = client.post(url, json=payload)
                data = response.json()

            if data.get("ok"):
                message_id = data["result"]["message_id"]
                if log_entry:
                    log_entry.status = NotificationLog.Status.SENT
                    log_entry.external_id = str(message_id)
                    log_entry.sent_at = timezone.now()
                    log_entry.save(
                        update_fields=[
                            "status",
                            "external_id",
                            "sent_at",
                        ]
                    )

                logger.info(
                    "Telegram message sent: chat_id=%s, message_id=%s",
                    chat_id,
                    message_id,
                )
                return {"success": True, "message_id": message_id, "error": None}
            else:
                error_msg = data.get("description", "Unknown error")
                if log_entry:
                    log_entry.status = NotificationLog.Status.FAILED
                    log_entry.error_message = error_msg
                    log_entry.save(update_fields=["status", "error_message"])

                logger.error(
                    "Telegram API error: chat_id=%s, error=%s",
                    chat_id,
                    error_msg,
                )
                return {"success": False, "message_id": None, "error": error_msg}

        except Exception as e:
            if log_entry:
                log_entry.status = NotificationLog.Status.FAILED
                log_entry.error_message = str(e)
                log_entry.save(update_fields=["status", "error_message"])

            logger.exception("Telegram send failed: chat_id=%s", chat_id)
            return {"success": False, "message_id": None, "error": str(e)}

    @classmethod
    def _send_document(
        cls,
        chat_id: int,
        file_path: str,
        caption: str = "",
        recipient: Any = None,
        certificate: Any = None,
        parse_mode: str = "HTML",
        dedup_key: str = "",
        filename: str = "",
    ) -> dict[str, Any]:
        """
        Telegram API orqali fayl (document) yuborish (.pdf, .xlsx va b.).
        """
        from apps.notifications.management.commands.run_bot import sanitize_bot_error
        from apps.notifications.models import NotificationLog

        display_name = (filename or os.path.basename(file_path)).strip() or "report.pdf"
        lower_name = display_name.lower()
        if lower_name.endswith(".xlsx"):
            mime_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        elif lower_name.endswith(".pdf"):
            mime_type = "application/pdf"
        else:
            mime_type = "application/octet-stream"

        log_entry, should_send = cls._claim_log_entry(
            recipient=recipient,
            channel=NotificationLog.Channel.TELEGRAM,
            notification_type="certificate",
            title=f"Document: {caption[:100]}",
            message=f"Fayl yuborildi: {display_name}",
            certificate=certificate,
            dedup_key=dedup_key,
        )
        if not should_send:
            return {
                "success": True,
                "deduplicated": True,
                "message_id": getattr(log_entry, "external_id", None) or None,
                "error": None,
            }

        try:
            url = cls._get_api_url("sendDocument")

            with httpx.Client(timeout=30.0) as client:
                with open(file_path, "rb") as f:
                    files = {"document": (display_name, f, mime_type)}
                    data = {"chat_id": chat_id, "caption": caption}
                    if parse_mode:
                        data["parse_mode"] = parse_mode
                    response = client.post(url, data=data, files=files)
                    result = response.json()

            if result.get("ok"):
                message_id = result["result"]["message_id"]
                if log_entry:
                    log_entry.status = NotificationLog.Status.SENT
                    log_entry.external_id = str(message_id)
                    log_entry.sent_at = timezone.now()
                    log_entry.save(
                        update_fields=[
                            "status",
                            "external_id",
                            "sent_at",
                        ]
                    )
                return {"success": True, "message_id": message_id, "error": None}
            else:
                error_msg = sanitize_bot_error(str(result.get("description", "Unknown error")))
                if log_entry:
                    log_entry.status = NotificationLog.Status.FAILED
                    log_entry.error_message = error_msg
                    log_entry.save(update_fields=["status", "error_message"])
                return {"success": False, "message_id": None, "error": error_msg}

        except Exception as e:
            safe_err = sanitize_bot_error(e)
            if log_entry:
                log_entry.status = NotificationLog.Status.FAILED
                log_entry.error_message = safe_err
                log_entry.save(update_fields=["status", "error_message"])
            logger.error("Telegram document send failed: chat_id=%s err=%s", chat_id, safe_err)
            return {"success": False, "message_id": None, "error": safe_err}
