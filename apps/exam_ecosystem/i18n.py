"""3-language localization helper (uz | ru | en) for Exam Ecosystem 2.0.

Reuses ``apps.core.locale`` as the single locale resolver.
"""

from __future__ import annotations

from typing import Any

from apps.core.locale import DEFAULT_LANG, SUPPORTED_LANGS, resolve_lang

__all__ = [
    "DEFAULT_LANG",
    "SUPPORTED_LANGS",
    "resolve_lang",
    "eco_msg",
    "grade_explanation",
    "subject_badge_label",
]

MESSAGES: dict[str, dict[str, str]] = {
    "ACTIVE_ATTEMPT_IN_PROGRESS": {
        "uz": "Faol imtihon davom etmoqda. Avval joriy urinishni yakunlang, so'ng fanni o'zgartiring.",
        "ru": "У вас идёт активный экзамен. Сначала завершите текущую попытку, затем смените предмет.",
        "en": "An active exam attempt is in progress. Please finish your current attempt before switching subjects.",
    },
    "ESSAY_NOT_SUPPORTED_FOR_SUBJECT": {
        "uz": "Esse moduli faqat Ona tili va Ingliz tili fanlari uchun mavjud.",
        "ru": "Модуль эссе доступен только для предметов «Родной язык» и «Английский язык».",
        "en": "The Essay module is only available for Uzbek Language and English subjects.",
    },
    "SUBJECT_NOT_FOUND": {
        "uz": "Tanlangan fan topilmadi yoki faol emas.",
        "ru": "Выбранный предмет не найден или неактивен.",
        "en": "The selected subject was not found or is inactive.",
    },
    "INVALID_EXAM_TYPE": {
        "uz": "Tanlangan imtihon turi noto'g'ri.",
        "ru": "Указан неверный тип экзамена.",
        "en": "The selected exam type is invalid.",
    },
    "INVALID_TARGET_GRADE": {
        "uz": "Maqsad darajasi noto'g'ri.",
        "ru": "Указан неверный целевой уровень.",
        "en": "The selected target grade is invalid.",
    },
    "CENTER_ACCESS_DENIED": {
        "uz": "Boshqa o'quv markazi ma'lumotlariga kirish taqiqlangan.",
        "ru": "Доступ к данным другого учебного центра запрещён.",
        "en": "Access to another learning center's data is forbidden.",
    },
    "RESULT_ACCESS_DENIED": {
        "uz": "Bu natijani ko'rish uchun ruxsat yo'q.",
        "ru": "Нет доступа к просмотру этого результата.",
        "en": "You do not have permission to view this result.",
    },
    "INVALID_DURATION": {
        "uz": "Davomiylik 5 dan 360 daqiqagacha bo'lishi kerak.",
        "ru": "Длительность должна быть от 5 до 360 минут.",
        "en": "Duration must be between 5 and 360 minutes.",
    },
    "INVALID_PRESETS": {
        "uz": "Ruxsat etilgan vaqt presetlari 5..360 oralig'idagi butun sonlar ro'yxati bo'lishi kerak.",
        "ru": "Список допустимых пресетов должен содержать целые числа от 5 до 360.",
        "en": "Allowed duration presets must be a list of integers between 5 and 360.",
    },
    "SUBJECT_SWITCHED": {
        "uz": "Faol fan va imtihon yo'nalishi yangilandi.",
        "ru": "Активный предмет и направление экзамена обновлены.",
        "en": "Active subject and exam direction updated.",
    },
    "ADMIN_ONLY": {
        "uz": "Ushbu amal faqat administrator uchun ruxsat etilgan.",
        "ru": "Это действие доступно только администратору.",
        "en": "This action is restricted to administrators.",
    },
    "ATTEMPT_PAUSED": {
        "uz": "Imtihon vaqti vaqtincha to'xtatilgan. Davom etishini kuting.",
        "ru": "Время экзамена приостановлено. Дождитесь возобновления.",
        "en": "This exam attempt is paused. Please wait for it to resume.",
    },
    "ATTEMPT_EXPIRED": {
        "uz": "Imtihon vaqti tugagan. Javob o'zgartirib bo'lmaydi.",
        "ru": "Время экзамена истекло. Изменение ответов невозможно.",
        "en": "This exam attempt has expired. Answers can no longer be changed.",
    },
    "TIME_CONTROL_DENIED": {
        "uz": "Ushbu imtihon vaqtini boshqarish uchun ruxsat yo'q.",
        "ru": "Нет прав для управления временем этого экзамена.",
        "en": "You do not have permission to control timing for this exam.",
    },
    "INVALID_TIME_ACTION": {
        "uz": "Noto'g'ri vaqt boshqaruv amali.",
        "ru": "Неверное действие управления временем.",
        "en": "Invalid time control action.",
    },
    "INVALID_MINUTES": {
        "uz": "Daqiqa qiymati 1 dan 180 gacha bo'lishi kerak.",
        "ru": "Количество минут должно быть от 1 до 180.",
        "en": "Minutes must be between 1 and 180.",
    },
    "REGRADE_DENIED": {
        "uz": "Qayta hisoblash faqat egasi-ustoz yoki administrator uchun ruxsat etilgan.",
        "ru": "Пересчёт доступен только владельцу-преподавателю или администратору.",
        "en": "Regrading is restricted to the owning teacher or an administrator.",
    },
    "BROKEN_KEY_REASON": {
        "uz": "Kalit xatoligi gumon qilinmoqda (Outfit MNSQ > 1.5 va r_pb < 0 yoki Infit > 2.0).",
        "ru": "Подозрение на ошибку в ключе (Outfit MNSQ > 1.5 и r_pb < 0 или Infit > 2.0).",
        "en": "Suspected answer key error (Outfit MNSQ > 1.5 and r_pb < 0, or Infit > 2.0).",
    },
    "LIVE_PIN_NOT_FOUND": {
        "uz": "Bunday 6 xonali PIN sessiya topilmadi.",
        "ru": "Сессия с таким 6-значным PIN не найдена.",
        "en": "No live session found for that 6-digit PIN.",
    },
    "LIVE_PIN_LOCKED": {
        "uz": "Lobi yopilgan. Yangi ishtirokchilar qabul qilinmayapti.",
        "ru": "Лобби закрыто. Новые участники не принимаются.",
        "en": "The lobby is locked and no longer accepting new participants.",
    },
    "LIVE_PIN_ENDED": {
        "uz": "Bu jonli sessiya allaqachon yakunlangan.",
        "ru": "Эта онлайн-сессия уже завершена.",
        "en": "This live session has already ended.",
    },
    "LIVE_PIN_KICKED": {
        "uz": "Siz ushbu sessiyadan chiqarilgansiz.",
        "ru": "Вы были исключены из этой сессии.",
        "en": "You have been removed from this live session.",
    },
    "LIVE_PIN_RATE_LIMITED": {
        "uz": "Juda ko'p noto'g'ri PIN urinishlari. Biroz kutib qayta urinib ko'ring.",
        "ru": "Слишком много неверных попыток ввода PIN. Повторите позже.",
        "en": "Too many invalid PIN attempts. Please wait and try again.",
    },
    "LIVE_ACCESS_DENIED": {
        "uz": "Bu jonli sessiyani boshqarish uchun ruxsat yo'q.",
        "ru": "Нет доступа к управлению этой онлайн-сессией.",
        "en": "You do not have permission to manage this live session.",
    },
    "LIVE_INVALID_ACTION": {
        "uz": "Noto'g'ri jonli sessiya amali.",
        "ru": "Неверное действие для онлайн-сессии.",
        "en": "Invalid live session action.",
    },
}

EXAM_TYPE_LABELS: dict[str, dict[str, str]] = {
    "milliy_sertifikat": {
        "uz": "Milliy sertifikat",
        "ru": "Национальный сертификат",
        "en": "National Certificate",
    },
    "attestatsiya": {
        "uz": "Attestatsiya",
        "ru": "Аттестация",
        "en": "Attestation",
    },
    "bmb": {
        "uz": "BMB Rasch",
        "ru": "BMB Rasch",
        "en": "BMB Rasch",
    },
    "dtm": {
        "uz": "DTM",
        "ru": "ДТМ (ГЦТ)",
        "en": "DTM",
    },
    "ielts": {
        "uz": "IELTS",
        "ru": "IELTS",
        "en": "IELTS",
    },
    "multilevel": {
        "uz": "CEFR Multi-level",
        "ru": "CEFR Multi-level",
        "en": "CEFR Multi-level",
    },
}


def eco_msg(code: str, lang_or_req: Any = None, **kwargs: Any) -> str:
    lang = resolve_lang(lang_or_req) if not isinstance(lang_or_req, str) else resolve_lang(explicit=lang_or_req)
    entry = MESSAGES.get(code)
    if not entry:
        return code
    text = entry.get(lang) or entry[DEFAULT_LANG]
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text


def exam_type_label(exam_type: str, lang: str = DEFAULT_LANG) -> str:
    safe_lang = resolve_lang(explicit=lang)
    entry = EXAM_TYPE_LABELS.get(exam_type)
    if not entry:
        return exam_type
    return entry.get(safe_lang) or entry[DEFAULT_LANG]


def subject_badge_label(has_essay_module: bool, lang: str = DEFAULT_LANG) -> str:
    safe_lang = resolve_lang(explicit=lang)
    if has_essay_module:
        return {
            "uz": "Test + Esse",
            "ru": "Тест + Эссе",
            "en": "Test + Essay",
        }[safe_lang]
    return {
        "uz": "Yopiq + Ochiq Rasch test",
        "ru": "Закрытый + Открытый Rasch тест",
        "en": "Closed + Open Rasch test",
    }[safe_lang]


def grade_explanation(
    grade: str,
    t_score: float | None,
    score_pct: float,
    calibration_mode: str,
    lang: str = DEFAULT_LANG,
) -> str:
    safe_lang = resolve_lang(explicit=lang)
    mode_label = {
        "official": {"uz": "tasdiqlangan Rasch kalibratsiyasi", "ru": "официальная Rasch-калибровка", "en": "official Rasch calibration"},
        "practice": {"uz": "mashq rejimi", "ru": "режим практики", "en": "practice mode"},
        "uncalibrated": {"uz": "kalibratsiya kutilmoqda", "ru": "ожидается калибровка", "en": "pending calibration"},
    }.get(calibration_mode, {"uz": "mashq rejimi", "ru": "режим практики", "en": "practice mode"})[safe_lang]
    t_str = f"{t_score:.1f}" if t_score is not None else "—"
    if safe_lang == "ru":
        return f"Итоговый уровень {grade or '—'} (T-балл {t_str} / 75, результат {score_pct:.1f}%) — {mode_label}."
    if safe_lang == "en":
        return f"Final grade {grade or '—'} (T-score {t_str} / 75, score {score_pct:.1f}%) — {mode_label}."
    return f"Yakuniy daraja {grade or '—'} (T-ball {t_str} / 75, natija {score_pct:.1f}%) — {mode_label}."
