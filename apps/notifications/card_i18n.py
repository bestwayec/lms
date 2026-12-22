"""Uzbek, Russian and English text for private Telegram notification cards.

The recipient's account language (``User.language``) selects the text. Uzbek
is the canonical copy and the fallback for missing keys.
"""

from __future__ import annotations

SUPPORTED = ("uz", "ru", "en")

TEXT: dict[str, dict[str, str]] = {
    "open_site": {"uz": "🌐 Saytda ochish", "ru": "🌐 Открыть на сайте", "en": "🌐 Open on the website"},
    "appeal_head": {"uz": "⚖️ <b>Yangi esse apellatsiyasi</b>", "ru": "⚖️ <b>Новая апелляция по эссе</b>", "en": "⚖️ <b>New essay appeal</b>"},
    "rash_group_summary": {
        "uz": "Yakunlaganlar: {completed}/{total} · O‘rtacha xom ball: {average}",
        "ru": "Завершили: {completed}/{total} · Средний первичный балл: {average}",
        "en": "Completed: {completed}/{total} · Average raw score: {average}",
    },
    "english_group_summary": {
        "uz": "Yakunlaganlar: {completed}/{total} · O‘rtacha foiz: {average}%",
        "ru": "Завершили: {completed}/{total} · Средний процент: {average}%",
        "en": "Completed: {completed}/{total} · Average score: {average}%",
    },
    "english_group_avg_band": {
        "uz": "O‘rtacha IELTS/CEFR band: {band}",
        "ru": "Средний балл IELTS/CEFR: {band}",
        "en": "Average IELTS/CEFR band: {band}",
    },
    "group_privacy_footer": {
        "uz": "🔒 Shaxsiy baholar va xatolar faqat o‘quvchining shaxsiy kabinetida ko‘rsatiladi.",
        "ru": "🔒 Личные оценки и ошибки доступны только в личном кабинете ученика.",
        "en": "🔒 Individual grades and question mistakes remain private in each student's account.",
    },
    "rash_submitted": {"uz": "RASH sinovi topshirildi", "ru": "Пробный экзамен RASH завершён", "en": "RASH mock submitted"},
    "rash_review_required": {"uz": "RASH essesini tekshirish kerak", "ru": "Эссе RASH ожидает проверки", "en": "RASH essay review pending"},
    "rash_review_rejected": {"uz": "Tashqi esse bahosi tasdiqlanmadi", "ru": "Внешняя оценка эссе отклонена", "en": "External essay score rejected"},
    "rash_waiting_calibration": {"uz": "RASH natijasi kalibratsiyani kutmoqda", "ru": "Результат RASH ожидает калибровки", "en": "RASH result awaiting calibration"},
    "rash_graded": {"uz": "GRANDEC RASH sinov natijasi", "ru": "Результат пробного экзамена GRANDEC RASH", "en": "GRANDEC RASH mock result"},
    "rash_verified_essay": {"uz": "Tasdiqlangan esse bali", "ru": "Подтверждённый балл за эссе", "en": "Verified essay score"},
    "rash_essay_pending_line": {"uz": "Esse holati: tekshiruv kutilmoqda", "ru": "Статус эссе: ожидает проверки", "en": "Essay status: review pending"},
    "rash_cert_number_line": {"uz": "Mock sertifikat", "ru": "Mock-сертификат", "en": "Mock certificate"},
    "rash_pending_reviews": {"uz": "Tekshiruv kutayotganlar: {count}", "ru": "Ожидают проверки: {count}", "en": "Pending reviews: {count}"},
    "rash_missed_topics": {"uz": "Ko‘p xato qilingan mavzular: {topics}", "ru": "Часто ошибочные темы: {topics}", "en": "Commonly missed topics: {topics}"},
    "rash_certificate_ready": {"uz": "GRANDEC sinov sertifikati tayyor", "ru": "Сертификат пробного экзамена GRANDEC готов", "en": "GRANDEC mock certificate available"},
    "student_label": {"uz": "O'quvchi", "ru": "Ученик", "en": "Student"},
    "voided_head": {"uz": "⚠️ <b>Urinish bekor qilindi</b>", "ru": "⚠️ <b>Попытка аннулирована</b>", "en": "⚠️ <b>Attempt voided</b>"},
    "voided_body": {
        "uz": "Administrator bu urinishni bekor qildi. Natija reytinglarda hisobga olinmaydi.",
        "ru": "Администратор аннулировал эту попытку. Результат не учитывается в рейтингах.",
        "en": "An administrator voided this attempt. The result no longer counts in rankings.",
    },
    "regraded_head": {"uz": "🔁 <b>Natija qayta baholandi</b>", "ru": "🔁 <b>Результат пересчитан</b>", "en": "🔁 <b>Result regraded</b>"},
    "new_result": {"uz": "Yangi natija", "ru": "Новый результат", "en": "New result"},
    "essay_reviewed_head": {"uz": "✍️ <b>Ustoz essengizni tekshirdi</b>", "ru": "✍️ <b>Учитель проверил ваше эссе</b>", "en": "✍️ <b>Your teacher reviewed your essay</b>"},
    "final_score": {"uz": "Yakuniy ball", "ru": "Итоговый балл", "en": "Final score"},
    "comment": {"uz": "Izoh", "ru": "Комментарий", "en": "Comment"},
    "join_req_head": {"uz": "🔔 <b>Guruhga qo'shilish so'rovi</b>", "ru": "🔔 <b>Запрос на вступление в группу</b>", "en": "🔔 <b>Classroom join request</b>"},
    "group_label": {"uz": "Guruh", "ru": "Группа", "en": "Classroom"},
    "join_req_body": {
        "uz": "Iltimos, ustoz kabinetida a'zolikni tasdiqlang yoki rad eting.",
        "ru": "Подтвердите или отклоните участие в кабинете учителя.",
        "en": "Please approve or reject the membership in your teacher workspace.",
    },
    "join_ok_head": {"uz": "🎉 <b>Guruhga qabul qilindingiz!</b>", "ru": "🎉 <b>Вас приняли в группу!</b>", "en": "🎉 <b>You have joined the classroom!</b>"},
    "join_ok_body": {
        "uz": "Siz <b>{group}</b> guruhiga muvaffaqiyatli qabul qilindingiz. Ustozingiz bergan darslar va sinf testlari endi siz uchun ochiq.",
        "ru": "Вы приняты в группу <b>{group}</b>. Уроки и классные тесты учителя теперь доступны вам.",
        "en": "You were accepted into <b>{group}</b>. Your teacher's lessons and classroom tests are now open to you.",
    },
    "join_no_head": {"uz": "❌ <b>Guruh so'rovingiz rad etildi</b>", "ru": "❌ <b>Запрос в группу отклонён</b>", "en": "❌ <b>Your classroom request was rejected</b>"},
    "reason": {"uz": "Sabab", "ru": "Причина", "en": "Reason"},
    "rejected_default": {"uz": "Ustoz tomonidan rad etildi.", "ru": "Отклонено учителем.", "en": "Rejected by the teacher."},
    "welcome_head": {"uz": "👋 <b>Guruhga xush kelibsiz!</b>", "ru": "👋 <b>Добро пожаловать в группу!</b>", "en": "👋 <b>Welcome to the classroom!</b>"},
    "welcome_body": {
        "uz": "Siz <b>{group}</b> guruhiga a'zo bo'ldingiz. Ustozingiz bergan barcha dars testlarini bepul topshirishingiz mumkin.",
        "ru": "Вы стали участником группы <b>{group}</b>. Все тесты учителя для группы доступны бесплатно.",
        "en": "You joined <b>{group}</b>. You can take every classroom test your teacher assigns for free.",
    },
    "reminder_head": {"uz": "⏰ <b>Vazifa muddati yaqinlashmoqda</b>", "ru": "⏰ <b>Срок задания скоро истекает</b>", "en": "⏰ <b>Homework deadline is near</b>"},
    "new_homework_head": {"uz": "📚 <b>Yangi vazifa</b>", "ru": "📚 <b>Новое задание</b>", "en": "📚 <b>New homework</b>"},
    "deadline": {"uz": "Muddat", "ru": "Срок", "en": "Deadline"},
    "result_ready_head": {"uz": "✅ <b>Natija tayyor</b>", "ru": "✅ <b>Результат готов</b>", "en": "✅ <b>Result ready</b>"},
    "correct_answers": {"uz": "To'g'ri javoblar", "ru": "Правильные ответы", "en": "Correct answers"},
    "cefr_level": {"uz": "CEFR daraja", "ru": "Уровень CEFR", "en": "CEFR level"},
    "score": {"uz": "Ball", "ru": "Балл", "en": "Score"},
    "teacher_comment": {"uz": "Ustoz izohi", "ru": "Комментарий учителя", "en": "Teacher comment"},
    "awaiting_review_head": {"uz": "📝 <b>Tekshiruv kutilmoqda</b>", "ru": "📝 <b>Ожидает проверки</b>", "en": "📝 <b>Awaiting review</b>"},
    "grading_failed_head": {"uz": "⚠️ <b>Natija hisoblanmadi</b>", "ru": "⚠️ <b>Результат не рассчитан</b>", "en": "⚠️ <b>Result could not be calculated</b>"},
    "summary_head": {"uz": "📊 <b>Vazifa yakunlandi</b>", "ru": "📊 <b>Задание завершено</b>", "en": "📊 <b>Homework closed</b>"},
    "summary_body": {
        "uz": "O'quvchilar: {students}\nBaholandi: {graded}\nTekshiruv kutmoqda: {awaiting_review}\nJarayonda: {in_progress}\nBoshlamagan: {not_started}",
        "ru": "Учеников: {students}\nОценено: {graded}\nОжидает проверки: {awaiting_review}\nВ процессе: {in_progress}\nНе начали: {not_started}",
        "en": "Students: {students}\nGraded: {graded}\nAwaiting review: {awaiting_review}\nIn progress: {in_progress}\nNot started: {not_started}",
    },
    "average": {"uz": "O'rtacha ball", "ru": "Средний балл", "en": "Average score"},
}


def lang_of(user) -> str:
    lang = (getattr(user, "language", "") or "uz").lower()[:2]
    return lang if lang in SUPPORTED else "uz"


def tr(key: str, lang: str = "uz", **values) -> str:
    entry = TEXT[key]
    text = entry.get(lang) or entry["uz"]
    return text.format(**values) if values else text
