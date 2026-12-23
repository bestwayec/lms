"""Shared Uzbek / Russian / English text for interactive bot replies.

The language of the current update is resolved once by
``menu_i18n.remember_update_language`` (linked account language first, then
Telegram's ``language_code``) and read here through ``menu_lang()``, so menus,
replies and notification cards follow the same preference as the website.
Uzbek is canonical and the fallback. Values may contain Telegram HTML; dynamic
values must be escaped by the caller before formatting.
"""

from __future__ import annotations

from .menu_i18n import SUPPORTED, menu_lang, normalize_lang

T: dict[str, dict[str, str]] = {
    # ---- /help -------------------------------------------------------------
    "help_title": {"uz": "📋 <b>Bot buyruqlari:</b>", "ru": "📋 <b>Команды бота:</b>", "en": "📋 <b>Bot commands:</b>"},
    "help_student": {
        "uz": "/start — Botni qayta ishga tushirish\n/help — Yordam\n/quiz — 🧠 <b>Telegram Quiz</b> — test topshirish\n/arena — ⚔️ <b>1v1 Arena</b> — ELO reyting, duellar\n/arena_join KOD — 🔗 invite kod bilan xonaga qo'shilish\n/results — <b>Barcha natijalar</b> (test + esse + tahlil)\n/profile — Shaxsiy profilingiz\n/tests — Mavjud testlar\n/essays — Esse mavzulari\n/leaderboard — <b>Reyting</b> (eng yaxshilar)\n/streak — <b>Kunlik streak</b> (kirishlar)\n/daily — <b>Kunlik vazifalar</b>\n/mytuition — Kurs to'lovlari (o'quvchi / tasdiqlangan ota-ona)",
        "ru": "/start — Перезапустить бота\n/help — Помощь\n/quiz — 🧠 <b>Telegram Quiz</b> — пройти тест\n/arena — ⚔️ <b>1v1 Арена</b> — рейтинг ELO, дуэли\n/arena_join КОД — 🔗 войти в комнату по коду\n/results — <b>Все результаты</b> (тесты + эссе + анализ)\n/profile — Ваш профиль\n/tests — Доступные тесты\n/essays — Темы эссе\n/leaderboard — <b>Рейтинг</b> (лучшие)\n/streak — <b>Ежедневная серия</b>\n/daily — <b>Ежедневные задания</b>\n/mytuition — Оплата курсов (ученик / подтверждённый родитель)",
        "en": "/start — Restart the bot\n/help — Help\n/quiz — 🧠 <b>Telegram Quiz</b> — take a test\n/arena — ⚔️ <b>1v1 Arena</b> — ELO rating, duels\n/arena_join CODE — 🔗 join a room by invite code\n/results — <b>All results</b> (tests + essays + analysis)\n/profile — Your profile\n/tests — Available tests\n/essays — Essay topics\n/leaderboard — <b>Rankings</b> (top students)\n/streak — <b>Daily streak</b>\n/daily — <b>Daily tasks</b>\n/mytuition — Course payments (student / verified parent)",
    },
    "help_teacher": {
        "uz": "👨‍🏫 <b>O'qituvchi buyruqlari:</b>\n/ustoz — O'qituvchi menyusi\n/my_groups — Guruhlaringiz ro'yxati\n/newmock KOD — Yangi tezkor mock yaratish\n/davomat — Dars davomatini olish\n/attendance_report — Davomat hisoboti\n/students — Guruh o'quvchilari ro'yxati\n/essay_results — Esse tekshirish navbati\n/group_report — Guruh hisoboti",
        "ru": "👨‍🏫 <b>Команды преподавателя:</b>\n/ustoz — Меню преподавателя\n/my_groups — Ваши группы\n/newmock КОД — Быстро создать mock\n/davomat — Отметить посещаемость\n/attendance_report — Отчёт о посещаемости\n/students — Ученики группы\n/essay_results — Очередь проверки эссе\n/group_report — Отчёт по группе",
        "en": "👨‍🏫 <b>Teacher commands:</b>\n/ustoz — Teacher menu\n/my_groups — Your classrooms\n/newmock CODE — Create a quick mock\n/davomat — Take attendance\n/attendance_report — Attendance report\n/students — Classroom students\n/essay_results — Essay review queue\n/group_report — Classroom report",
    },
    "help_admin": {"uz": "👑 <b>Administrator:</b>\n/admin — Admin paneli", "ru": "👑 <b>Администратор:</b>\n/admin — Панель администратора", "en": "👑 <b>Administrator:</b>\n/admin — Admin panel"},
    "help_web": {
        "uz": "🌐 <b>Web platforma:</b>\nBarcha funksiyalar to'liq ishlashi uchun veb-saytda tizimga kiring.",
        "ru": "🌐 <b>Веб-платформа:</b>\nДля доступа ко всем функциям войдите на сайте.",
        "en": "🌐 <b>Web platform:</b>\nSign in on the website for every feature.",
    },
    # ---- classroom join via deep link --------------------------------------
    "join_header": {"uz": "🎓 <b>GRANDEC Klassrum</b>", "ru": "🎓 <b>GRANDEC Класс</b>", "en": "🎓 <b>GRANDEC Classroom</b>"},
    "join_button": {"uz": "📱 Guruh testlarini topshirish (Mini App)", "ru": "📱 Пройти тесты группы (Mini App)", "en": "📱 Take classroom tests (Mini App)"},
    "join_joined": {"uz": "«{group}» guruhiga muvaffaqiyatli qo'shildingiz!", "ru": "Вы вступили в группу «{group}»!", "en": "You joined «{group}»!"},
    "join_already": {"uz": "Siz allaqachon «{group}» guruhi a'zosisiz.", "ru": "Вы уже участник группы «{group}».", "en": "You are already a member of «{group}»."},
    "join_pending": {"uz": "So'rovingiz «{group}» ustoziga yuborildi. Tasdiqlangach xabar beramiz.", "ru": "Запрос отправлен учителю группы «{group}». Сообщим после подтверждения.", "en": "Your request was sent to the teacher of «{group}». We will tell you once it is approved."},
    "join_failed": {"uz": "Guruhga qo'shilib bo'lmadi: {reason}", "ru": "Не удалось вступить в группу: {reason}", "en": "Could not join the classroom: {reason}"},
    # ---- parent linking ----------------------------------------------------
    "parent_linked": {"uz": "👨‍👩‍👧 Muvaffaqiyatli bog'landi!", "ru": "👨‍👩‍👧 Успешно связано!", "en": "👨‍👩‍👧 Linked successfully!"},
    "parent_link_invalid": {"uz": "❌ O'quvchi topilmadi yoki havola eskirgan, bekor qilingan yoki ishlatilgan.", "ru": "❌ Ученик не найден, или ссылка устарела, отменена или уже использована.", "en": "❌ Student not found, or the link has expired, been revoked or already been used."},
    "parent_link_needed": {"uz": "❌ Ota-ona ulanishi uchun o'quvchidan xavfsiz havola oling.", "ru": "❌ Чтобы подключиться как родитель, получите защищённую ссылку у ученика.", "en": "❌ Ask the student for a secure link to connect as a parent."},
    # ---- Telegram group linking --------------------------------------------
    "link_in_group_only": {
        "uz": "Ushbu buyruqni o'quvchilaringizning Telegram guruhida yozishingiz kerak.\nGuruhga botni admin qilib qo'shing va u yerda yozing:\n👉 <code>/ulash Guruh_Kodi</code> yoki <code>/link_group Guruh_Kodi</code>",
        "ru": "Эту команду нужно написать в Telegram-группе ваших учеников.\nДобавьте бота администратором и напишите там:\n👉 <code>/ulash Код_группы</code> или <code>/link_group Код_группы</code>",
        "en": "Send this command in your students' Telegram group.\nAdd the bot as an administrator and write there:\n👉 <code>/ulash Group_Code</code> or <code>/link_group Group_Code</code>",
    },
    "link_code_missing": {
        "uz": "⚠️ Iltimos, guruh kodini ko'rsating!\nMasalan: <code>/ulash GR-8492</code> yoki <code>/link_group GR-11A</code>",
        "ru": "⚠️ Укажите код группы!\nНапример: <code>/ulash GR-8492</code> или <code>/link_group GR-11A</code>",
        "en": "⚠️ Please give the classroom code!\nFor example: <code>/ulash GR-8492</code> or <code>/link_group GR-11A</code>",
    },
    "link_verified_required": {"uz": "⛔️ Tasdiqlangan hisob talab qilinadi.", "ru": "⛔️ Нужен подтверждённый аккаунт.", "en": "⛔️ A verified account is required."},
    "link_admin_required": {"uz": "⛔️ Telegram guruhi administratori huquqi talab qilinadi.", "ru": "⛔️ Нужны права администратора Telegram-группы.", "en": "⛔️ Telegram group administrator rights are required."},
    "link_lms_account_required": {"uz": "Tasdiqlangan LMS hisobi talab qilinadi.", "ru": "Нужен подтверждённый аккаунт GRANDEC.", "en": "A verified GRANDEC account is required."},
    "link_owner_only": {"uz": "Faqat guruhning o'z ustozi yoki platforma administratori ulay oladi.", "ru": "Подключить может только учитель этой группы или администратор платформы.", "en": "Only the classroom's own teacher or a platform administrator can link it."},
    "link_group_taken": {"uz": "Guruh boshqa Telegram chatga ulangan. Avval xavfsiz uzing.", "ru": "Группа уже привязана к другому чату. Сначала безопасно отвяжите её.", "en": "The classroom is linked to another Telegram chat. Unlink it safely first."},
    "link_chat_taken": {"uz": "Bu Telegram chat boshqa guruhga ulangan.", "ru": "Этот Telegram-чат привязан к другой группе.", "en": "This Telegram chat is linked to another classroom."},
    "link_not_found": {
        "uz": "❌ <b>{code}</b> kodi bo'yicha guruh topilmadi!\nIltimos, kod to'g'ri kiritilganini tekshiring (masalan: <code>/ulash GR-8492</code>).",
        "ru": "❌ Группа с кодом <b>{code}</b> не найдена!\nПроверьте код (например: <code>/ulash GR-8492</code>).",
        "en": "❌ No classroom found for code <b>{code}</b>!\nPlease check the code (for example: <code>/ulash GR-8492</code>).",
    },
    "link_success": {
        "uz": "✅ <b>Guruh muvaffaqiyatli bog'landi!</b>\n\n👥 <b>Guruh:</b> {group}\n👨‍🏫 <b>Ustoz:</b> {teacher}\n🔑 <b>Guruh kodi:</b> <code>{code}</code>\n🎓 <b>O'quvchilar:</b> {students} ta\n\nBoshqaruv menyusini ochish uchun: <code>/menu</code> yoki <code>/guruh</code>",
        "ru": "✅ <b>Группа успешно привязана!</b>\n\n👥 <b>Группа:</b> {group}\n👨‍🏫 <b>Учитель:</b> {teacher}\n🔑 <b>Код группы:</b> <code>{code}</code>\n🎓 <b>Учеников:</b> {students}\n\nМеню управления: <code>/menu</code> или <code>/guruh</code>",
        "en": "✅ <b>Classroom linked!</b>\n\n👥 <b>Classroom:</b> {group}\n👨‍🏫 <b>Teacher:</b> {teacher}\n🔑 <b>Classroom code:</b> <code>{code}</code>\n🎓 <b>Students:</b> {students}\n\nOpen the control menu: <code>/menu</code> or <code>/guruh</code>",
    },
    "unlink_in_group_only": {"uz": "Ushbu buyruq Telegram guruhida ishlatiladi.", "ru": "Эта команда используется в Telegram-группе.", "en": "Use this command in a Telegram group."},
    "unlink_forbidden": {"uz": "⛔️ Faqat shu guruhning tasdiqlangan ustozi yoki platforma admini guruhni uza oladi.", "ru": "⛔️ Отвязать группу может только подтверждённый учитель этой группы или администратор платформы.", "en": "⛔️ Only this classroom's verified teacher or a platform administrator can unlink it."},
    "unlink_not_linked": {"uz": "Ushbu chat biron bir LMS guruhiga ulanmagan.", "ru": "Этот чат не привязан ни к одной группе GRANDEC.", "en": "This chat is not linked to any GRANDEC classroom."},
    "unlink_done": {
        "uz": "✅ «{group}» guruhi Telegram chatidan muvaffaqiyatli uzildi.\nQayta ulash uchun: <code>/ulash Guruh_Kodi</code>",
        "ru": "✅ Группа «{group}» отвязана от Telegram-чата.\nЧтобы привязать снова: <code>/ulash Код_группы</code>",
        "en": "✅ «{group}» was unlinked from the Telegram chat.\nTo link again: <code>/ulash Group_Code</code>",
    },
    "attendance_open_forbidden": {"uz": "⛔️ Faqat shu guruhning tasdiqlangan ustozi davomat ochishi mumkin.", "ru": "⛔️ Открыть посещаемость может только подтверждённый учитель этой группы.", "en": "⛔️ Only this classroom's verified teacher can start attendance."},
    "attendance_close_forbidden": {"uz": "⛔️ Faqat shu guruhning tasdiqlangan ustozi davomatni yakunlay oladi.", "ru": "⛔️ Завершить посещаемость может только подтверждённый учитель этой группы.", "en": "⛔️ Only this classroom's verified teacher can close attendance."},
    "group_action_forbidden": {"uz": "⛔️ Faqat shu guruhning tasdiqlangan ustozi bu amalni bajara oladi.", "ru": "⛔️ Это действие доступно только подтверждённому учителю этой группы.", "en": "⛔️ Only this classroom's verified teacher can do this."},
    "group_not_found": {"uz": "Guruh topilmadi", "ru": "Группа не найдена", "en": "Classroom not found"},
    "assignment_private": {"uz": "Test biriktirish uchun bot bilan shaxsiy chatni oching.", "ru": "Чтобы назначить тест, откройте личный чат с ботом.", "en": "Open a private chat with the bot to assign a test."},
    "assignment_choose": {"uz": "📝 Biriktirish uchun testni tanlang:", "ru": "📝 Выберите тест для назначения:", "en": "📝 Choose a test to assign:"},
    "assignment_empty": {"uz": "Biriktirish uchun mos testingiz yo'q.", "ru": "Нет доступных тестов для назначения.", "en": "You have no eligible tests to assign."},
    "assignment_previous": {"uz": "⬅️ Oldingi", "ru": "⬅️ Назад", "en": "⬅️ Previous"},
    "assignment_next": {"uz": "Keyingi ➡️", "ru": "Далее ➡️", "en": "Next ➡️"},
    "assignment_back": {"uz": "🔙 Testlar", "ru": "🔙 Тесты", "en": "🔙 Tests"},
    "assignment_group": {"uz": "🔙 Guruh", "ru": "🔙 Группа", "en": "🔙 Classroom"},
    "assignment_open": {"uz": "🔗 Testni ochish", "ru": "🔗 Открыть тест", "en": "🔗 Open test"},
    "assignment_confirm_button": {"uz": "✅ Tasdiqlash", "ru": "✅ Подтвердить", "en": "✅ Confirm"},
    "assignment_confirm": {"uz": "Testni guruhga biriktirasizmi?", "ru": "Назначить тест этой группе?", "en": "Assign the test to this classroom?"},
    "assignment_created": {"uz": "✅ Test biriktirildi.", "ru": "✅ Тест назначен.", "en": "✅ Test assigned."},
    "assignment_existing": {"uz": "ℹ️ Bu test allaqachon biriktirilgan.", "ru": "ℹ️ Этот тест уже назначен.", "en": "ℹ️ This test is already assigned."},
    "assignment_group_missing": {"uz": "Guruh topilmadi yoki sizga tegishli emas.", "ru": "Группа не найдена или недоступна.", "en": "This classroom is unavailable to you."},
    "assignment_test_missing": {"uz": "Test topilmadi yoki sizga tegishli emas.", "ru": "Тест не найден или недоступен.", "en": "This test is unavailable to you."},
    "assignment_other_group": {"uz": "Bu test boshqa guruhga biriktirilgan.", "ru": "Этот тест уже назначен другой группе.", "en": "This test is already assigned to another classroom."},
    "assignment_reverify": {"uz": "Hisobingizni qayta tasdiqlang.", "ru": "Подтвердите свой аккаунт повторно.", "en": "Verify your account again."},
    "assignment_rejected": {"uz": "Testni ushbu guruhga biriktirib bo‘lmadi. Nashr va guruh holatini tekshiring.", "ru": "Не удалось назначить тест этой группе. Проверьте публикацию теста и статус группы.", "en": "The assignment could not be saved. Check that the test is published and the classroom is active."},
    # ---- deep links (exam / test / homework / essay) -----------------------
    "deep_link_test_open": {"uz": "⚡️ Testni Telegramda boshlash", "ru": "⚡️ Начать тест в Telegram", "en": "⚡️ Start exam in Telegram"},
    "deep_link_test_prompt": {
        "uz": "📝 <b>{title}</b>\n\n📚 Fan: <b>{subject}</b>\n❓ Savollar soni: <b>{count}</b>\n⏱ Ajratilgan vaqt: <b>{duration}</b>\n\nTestni boshlash uchun quyidagi tugmani bosing:",
        "ru": "📝 <b>{title}</b>\n\n📚 Предмет: <b>{subject}</b>\n❓ Вопросов: <b>{count}</b>\n⏱ Время: <b>{duration}</b>\n\nНажмите кнопку ниже, чтобы начать:",
        "en": "📝 <b>{title}</b>\n\n📚 Subject: <b>{subject}</b>\n❓ Questions: <b>{count}</b>\n⏱ Time limit: <b>{duration}</b>\n\nTap below to begin:",
    },
    "deep_link_unlimited": {"uz": "cheklanmagan", "ru": "без ограничения", "en": "unlimited"},
    "deep_link_minutes": {"uz": "{minutes} daqiqa", "ru": "{minutes} мин.", "en": "{minutes} min"},
    "deep_link_test_not_found": {
        "uz": "ℹ️ Havoladagi test topilmadi yoki sizga ochiq emas. Asosiy menyu ochiladi.",
        "ru": "ℹ️ Тест по ссылке не найден или недоступен вам. Открываю главное меню.",
        "en": "ℹ️ The linked exam was not found or is not assigned to you. Opening the main menu.",
    },
    "deep_link_hw_open": {"uz": "📚 Vazifani ochish", "ru": "📚 Открыть задание", "en": "📚 Open homework"},
    "deep_link_hw_prompt": {
        "uz": "📚 <b>{title}</b>\n\n📅 Muddat: <b>{due}</b>\n\nVazifani bajarish uchun quyidagi tugmani bosing:",
        "ru": "📚 <b>{title}</b>\n\n📅 Срок сдачи: <b>{due}</b>\n\nНажмите кнопку ниже, чтобы открыть задание:",
        "en": "📚 <b>{title}</b>\n\n📅 Due date: <b>{due}</b>\n\nTap below to open your homework:",
    },
    "deep_link_hw_not_found": {
        "uz": "ℹ️ Havoladagi vazifa topilmadi yoki sizga biriktirilmagan.",
        "ru": "ℹ️ Задание по ссылке не найдено или не назначено вам.",
        "en": "ℹ️ The linked homework was not found or is not assigned to you.",
    },
    "deep_link_essay_open": {"uz": "✍️ Esseni ochish", "ru": "✍️ Открыть эссе", "en": "✍️ Open essay"},
    "deep_link_essay_prompt": {
        "uz": "✍️ <b>{title}</b>\n\nEsseni boshlash uchun quyidagi tugmani bosing:",
        "ru": "✍️ <b>{title}</b>\n\nНажмите кнопку ниже, чтобы перейти к эссе:",
        "en": "✍️ <b>{title}</b>\n\nTap below to open the essay assignment:",
    },
    "deep_link_essay_not_found": {
        "uz": "ℹ️ Havoladagi esse mavzusi topilmadi yoki sizga ochiq emas.",
        "ru": "ℹ️ Тема эссе по ссылке не найдена или недоступна вам.",
        "en": "ℹ️ The linked essay was not found or is not available to you.",
    },
    # ---- group privacy replies ---------------------------------------------
    "group_leaderboard_unbound": {
        "uz": "Bu guruh LMS guruhiga bog'lanmagan.",
        "ru": "Эта группа не привязана к классу GRANDEC.",
        "en": "This chat is not linked to a GRANDEC classroom.",
    },
    "group_leaderboard_forbidden": {
        "uz": "🔒 Batafsil natijalar faqat guruhning tasdiqlangan ustoziga shaxsiy chatda yuboriladi.",
        "ru": "🔒 Подробные оценки отправляются только подтверждённому учителю группы в личный чат.",
        "en": "🔒 Detailed grades are sent privately only to this classroom's verified teacher.",
    },
    "group_leaderboard_sent_privately": {
        "uz": "📊 Batafsil hisobot ustozning shaxsiy chatiga yuborildi (guruhda shaxsiy baholar oshkor qilinmaydi).",
        "ru": "📊 Подробный отчёт отправлен учителю в личный чат (личные оценки в группе не публикуются).",
        "en": "📊 Detailed report sent privately to the teacher (individual grades are not posted in the group).",
    },
    "group_leaderboard_dm_required": {
        "uz": "Hisobotni olish uchun bot bilan shaxsiy suhbatni boshlang.",
        "ru": "Откройте личный чат с ботом, чтобы получить отчёт.",
        "en": "Start a private chat with the bot to receive the report.",
    },
    # ---- titul OMR & group PDF reports -------------------------------------
    "omr_test_forbidden": {
        "uz": "🚫 Bu test topilmadi yoki sizga tegishli emas.",
        "ru": "🚫 Этот тест не найден или недоступен вам.",
        "en": "🚫 This test was not found or does not belong to you.",
    },
    "omr_album_limit": {
        "uz": "⚠️ Albomda ko'pi bilan {limit} ta rasm qabul qilinadi. Ko'proq varaqlar uchun PDF yuboring.",
        "ru": "⚠️ В альбоме принимается не более {limit} фото. Для большего числа листов отправьте PDF.",
        "en": "⚠️ At most {limit} photos are accepted in an album. Send a PDF for more sheets.",
    },
    "group_pdf_error": {
        "uz": "⚠️ *{group}* guruhi PDF hisobotini tayyorlashda xatolik yuz berdi.",
        "ru": "⚠️ Не удалось подготовить PDF-отчёт для группы *{group}*.",
        "en": "⚠️ Could not generate the PDF report for classroom *{group}*.",
    },
    # ---- generic -----------------------------------------------------------
    "error_try_later": {"uz": "⚠️ Xatolik yuz berdi. Iltimos, keyinroq urinib ko'ring.", "ru": "⚠️ Произошла ошибка. Попробуйте позже.", "en": "⚠️ Something went wrong. Please try again later."},
}


def bt(key: str, lang: str | None = None, **values) -> str:
    """Text for ``key`` in ``lang`` (default: the current update's language)."""
    entry = T[key]
    code = normalize_lang(lang or menu_lang())
    text = entry.get(code) or entry["uz"]
    return text.format(**values) if values else text


__all__ = ["T", "SUPPORTED", "bt"]
