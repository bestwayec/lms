# LMS Platform — Loyiha rivojlanish progressi (PROGRESS.md)

## 1. Maqsad
1. Obuna sahifasidagi narx xatosini to'g'irlash: PRO tarifini qat'iy 49 000 so'm/oy, Starter 15 000 so'm/oy, Premium 60 000 so'm/oy qilib mixlash.
2. Ustoz va o'quvchilarga avtomatik PRO tarifini biriktirish tizimini to'liq kod darajasida amalga oshirish:
   - Ro'yxatdan o'tishda `role = 'teacher'` tanlanganida ustozga avtomatik guruh ochish va test yaratish huquqlarini berish.
   - O'quvchi ustoz guruhining taklif kodini (#GR-XXX) kiritib guruhga qo'shilishi bilanoq, uning hisobiga avtomatik ravishda **PRO tarifi** yoqilishi (365 kun, cheksiz testlar, kunlik 50 ta AI repetitor kvotasi).
   - O'quvchi profilida "Tarif: PRO (Ustoz guruhi orqali)" ko'rinishi.
   - Ustoz kabinetida har bir o'quvchining PRO holati (`⭐ PRO (Faol)`), ishlagan testlari va esselari aks etishi.
3. Attestatsiya 2026 yangi diagnostika testini 50 ta savoli bilan bazaga seed qilish, kategoriyalashtirish va VPS ga deploy qilish.

### 4.35. Topic Tests ("Mavzuli Test") Ecosystem, Alias Normalization, Instant Practice Feedback, Zero-PII AI Diagnostics & Student Dashboard Polish (2027-01-02)
- **Maqsad:** Kanonik mavzular katalogi va slug alias normalizatsiyasini yagona manbaga birlashtirish, Admin/Ustozlar uchun `topic_practice` ("Mavzuli test") yuklash va boshqarish ekotizimini joriy qilish, `/topics` sahifasini to'plamlar + tezkor adaptiv mashq + darhol tekshirish rejimi bilan boyitish, `/panel/settings` AI ulanish diagnostikasi xatolarini tuzatish hamda `/dashboard/student` va navigatsiya izchilligini mukammallashtirish.
- **Bajarildi:**
  - **Stage 1 — Kanonik Mavzular Katalogi, Alias Normalizatsiya va `topic_practice` Yuklash (`apps/tests/models.py`, `migrations/0054`, `apps/exam_ecosystem/models.py`, `migrations/0004`, `apps/exam_ecosystem/mastery.py`, `apps/exam_ecosystem/views_topics.py`, `apps/exam_ecosystem/smart_paste.py`, `apps/exam_ecosystem/views_smart_paste.py`, `apps/webapi/urls.py`, `SmartPasteStudio.tsx`, `TopicManagerModal.tsx`, `PanelTests.tsx`):**
    - Additiv nol-uzilishli migratsiyalar: `tests.0054` (`Test.ExamType.TOPIC_PRACTICE` + `Test.topic_slug` `db_default=""`) va `exam_ecosystem.0004` (`CurriculumTopic` jadvali).
    - `TOPIC_SLUG_ALIASES` + `normalize_topic_slug` (`imlo -> fonetika`, `punktuatsiya -> sintaksis`, `uslubiyat -> leksikologiya`) orqali eski/qismiy sluglar kanonik kartalarga qo'shilib ketadi; xom kichik harfli slug kartalari hech qachon chiqmaydi.
    - SmartPaste JSON (`grandec.exam.v2`) `exam_type="topic_practice"`, test darajasidagi `topic_slug` merosi, `is_free`, `difficulty` va savol `explanation` maydonlarini qo'llab-quvvatlaydi; SmartPaste UI da 1-klik **"Mavzuli test shabloni (JSON)"** va mavzu tanlagichi hamda `PanelTests` ichida `TopicManagerModal` (0 ta yangi sidebar bandi) qo'shildi.
  - **Stage 2 — Talaba `/topics` To'plamlari, Paywall va Darhol Tekshirish (`apps/tests/services.py`, `apps/tests/serializers.py`, `apps/tests/views.py`, `apps/tests/urls.py`, `TopicsShell.tsx`, `TakeTest.tsx`):**
    - `/api/v1/ecosystem/topics/` har bir mavzu uchun `packs`, `topic_tests_count`, `available_questions_count`, `locked_questions_count` qaytaradi; `/topics` sahifasida to'plamlar va 10/15/20 savollik tezkor mashq oynasi, bo'sh mavzularda "Tez orada qo'shiladi" va pullik mavzularda `DRILL_REQUIRES_PLAN` (`403`) uchun `/subscribe` / ustoz kodi CTA lari ishlaydi (nol xom `SCREAMING_SNAKE_CASE` kod).
    - `POST /api/tests/attempts/<id>/check-answer/` faqat `topic_practice`/adaptiv mashqlarda darhol javob va tushuntirishni ko'rsatadi, xatolarni `ErrorNotebookEntry` ga yozadi va `StudentTopicMastery` ni yangilaydi; vaqtli `Milliy Sertifikat`/`CEFR`/`IELTS`, `STRICT` va Jonli PIN imtihonlarda server darajasida qat'iy `403 INSTANT_CHECK_FORBIDDEN` bilan bloklanadi.
  - **Stage 3 — `/panel/settings` AI Diagnostika, `/dashboard/student` Izchillik va UI Sayqallash (`apps/essays/ai_router.py`, `apps/webapi/views_panel.py`, `apps/webapi/views_dashboard.py`, `PanelSettings.tsx`, `Dashboard.tsx`, `gradeFormat.ts`, `UnifiedResultStrip.tsx`, `ResultDetailDrawer.tsx`, `AllSubjectsHistorySection.tsx`, `RaschLeaderboardCard.tsx`, `LiveShell.tsx`, `AdminCommandShell.tsx`, `panel-shell.css`, `Navbar.tsx`, `translations.json`):**
    - `panel_ai_test_connection_view` 12 soniyalik yengil prob (`max_tokens=16`) bilan tuzilgan nol-PII HTTP 200 JSON (`MISSING_API_KEY`, `INVALID_API_KEY`, `INSUFFICIENT_CREDITS`, `RATE_LIMITED`, `MODEL_TIMEOUT`, `UPSTREAM_ERROR`) qaytaradi, `Bearer`/`sk-or-` kalitlarni niqoblaydi va barcha urinishlarni `AICallLog` ga yozadi; `PanelSettings.tsx` `ok` holatini to'g'ri tanib, tugmada `gap-2` bilan chiqaradi.
    - Xom inglizcha `"Fail"` barcha ekranlarda lokalizatsiya qilindi (`O‘tilmadi` / `Не сдан` / `Not passed`), `"Oxirgi Rasch daraja"` kartasi `UnifiedExamResult` bilan uyg'unlashtirildi, `"Zaif mavzu bo‘yicha mashq"` `/topics` bilan yagona kanonik hisobga ulandi, yuqori paneldagi takroriy ustoz kodi tugmasi olib tashlandi, Admin qidiruv `(Ctrl+K)` to'qnashuvi va desktop ikkilamchi talaba navigatsiyasi bartaraf etildi.
  - **Stage 4 — Testlar va O'z-o'zini Audit (`tests/test_topic_tests_ecosystem_and_ai_diagnostics.py`, `frontend/tests/topic-tests-ecosystem-and-polish.test.ts`):**
    - O'z-o'zini auditda `StartTopicDrillView` singular `topic_slug` bilan `manual` rejimiga o'tishi (pullik mavzu bo'sh bepul havzaga tushib ketmasligi), `is_instant_practice_eligible` barcha Live PIN kalitlari (`live_session_id`, `pin_code`, `source_mode`) va `STRICT` rejimni bloklashi, hamda `AIRouterResult.diagnostic_code` orqali mavjud `ALL_MODELS_FAILED` shartnomasi buzilmasligi ta'minlandi.
    - `translations.json` ga `57` ta simmetrik `uz`/`ru`/`en` kalit (`6,785` kalit).
- **Holat:** Lokal tekshiruvlar 100% GREEN -> PR -> 7/7 CI -> `main` squash-merge -> GHCR build -> `grandec.uz` deploy.

### 4.34. Premium-Only Private Tests, Assigned-Teacher Bonus Banner, Auto-Group Code UX, Admin/Teacher UI Declutter, 1PL+PCM Rasch + AI Essay Leaderboard & PDF/Excel Telegram Exports (2026-12-31)
- **Maqsad:** Shaxsiy va pullik testlarni faqat Premium obunachilar, guruh a'zolari, ustoz kodlari va Jonli PIN ishtirokchilari uchun ochiq qilish; ustoz o'quvchilari uchun shaxsiy bepul bonus bannerini ko'rsatish; ustoz kodi kiritilganda guruhga avtomatik va idempotent qo'shish; Admin/Ustoz interfeysidagi ortiqcha Rasch/resurs shovqinini kamaytirish; 1PL+PCM Rasch + AI esse baholash + `A+`..`C` Jonli reyting va PDF/Excel (`.xlsx`) hisobotlarini `@grandec_uz_bot` orqali yuborishni joriy qilish.
- **Bajarildi:**
  - **Stage 1 — Premium-Only Private Tests, Teacher Bonus Banner & Auto-Group Code UX (`apps/tests/models.py`, `migrations/0053`, `apps/tests/visibility.py`, `apps/tests/access_policy.py`, `apps/tests/access_codes.py`, `apps/tests/views_access_codes.py`, `apps/tests/views.py`, `apps/tests/serializers.py`, `apps/exam_ecosystem/live_pin.py`, `TeacherBonusBanner.tsx`, `QuickCodeRedeemCard.tsx`, `TeacherCodeUnlockModal.tsx`, `TestDetail.tsx`, `LiveShell.tsx`, `Tests.tsx`, `Dashboard.tsx`):**
    - Nol-uzilishli additiv migratsiya (`tests.0053`): `Test.assigned_teacher` (`null=True`) va `TeacherTestAccessCode.target_group` (`null=True`).
    - `visible_tests` va `resolve_test_access` pullik to'liq testlarni bepul katalogdan chiqardi, `assigned_teacher` va Jonli PIN ishtirokchilarini (`live_pin_q`) qo'shdi va `resolve_access_bonus` orqali PII-siz (`safe_public_display_name`) `access_bonus` payloadini qaytardi.
    - `redeem_teacher_access_code` `transaction.atomic()` ichida `target_group` ga avtomatik va idempotent a'zo qiladi (`StudentGroup.students` + `GroupEnrollment`), `{ unlocked_test_count, teacher_name, joined_group }` qaytaradi.
  - **Stage 2 — Admin/Teacher UI Declutter & Group + Live PIN Workflow (`PanelTests.tsx`, `PanelResources.tsx`, `Groups.tsx`, `GroupQuickActionsBar.tsx`, `translations.json`):**
    - `PanelTests.tsx` sarlavhasi va qator menyusi 6 ta asosiy amalga ixchamlashtirildi, yordamchi boshqaruv vositalari yig'ma menyuga olindi.
    - `PanelResources.tsx` dagi takroriy `"Esse topshiriqlari"` tuzatildi (`rc_res_essay_submissions` -> `"Topshirilgan esselar"`), asosiy 8 ta jadval va yig'ilgan `"Kengaytirilgan / Tizim jadvallari"` akkordeoni ajratildi.
    - `Groups.tsx` ga 1-klikda guruh bonus kodi yaratish/nusxalash, test biriktirish va guruh uchun Jonli PIN boshlash (`GroupQuickActionsBar`) qo'shildi.
  - **Stage 3 & 4 — 1PL+PCM Rasch + AI Essay Finalization, Live Leaderboard, PDF/Excel Exports & `@grandec_uz_bot` Delivery (`apps/exam_ecosystem/session_finalize.py`, `apps/results/report_export.py`, `apps/results/tasks.py`, `apps/webapi/views_teacher_exports.py`, `apps/notifications/services/telegram_service.py`, `RaschLeaderboardCard.tsx`, `TeacherReportExportBar.tsx`, `LiveHostConsole.tsx`, `TeacherStudioResults.tsx`):**
    - `POST /api/v1/teacher/sessions/<id>/finalize-rasch/` (`select_for_update(of=("self",))`): ochiq urinishlarni avto-yakunlaydi, esselarni `grade_essay_with_rubric_safe` bilan baholaydi, `calibrate_pcm_jmle` (`N < 30` barqaror zaxira bilan) + `combine_test_and_essay_tscore` orqali `A+`..`C` darajalari va PII-siz reytingni hisoblaydi hamda ustozga avtomatik Telegram hisobotini navbatga qo'yadi.
    - `GET /api/v1/teacher/tests/<id>/export/?format=xlsx|pdf` (formula-injection himoyali 2 varaqli Excel `36a`/`36b` kesimi bilan + DejaVuSans UTF-8 PDF) va `POST /api/v1/teacher/tests/<id>/send-report-telegram/` (`sanitize_bot_error` bilan nol token sizishi).
  - **Stage 5 — Testlar & O'z-o'zini Audit (`tests/test_premium_private_teacher_bonus_groups_export.py`, `frontend/tests/premium-private-teacher-bonus-groups-export.test.ts`):**
    - O'z-o'zini auditda `ExamWrittenBridge.essay_submission` nomi, DRF `?format=xlsx|pdf` content-negotiation 404 tuzog'i va eksport RBAC da begona ustozning `group_id` orqali test eksport qilish IDOR xavfi aniqlanib tuzatildi.
    - `translations.json` ga `43` ta simmetrik `uz`/`ru`/`en` kalit (`6,728` kalit).
- **Holat:** Tekshiruv yakunlandi -> PR -> 7/7 CI GREEN -> `main` squash-merge -> GHCR build -> `grandec.uz` deploy.

### 4.33. 1-Click Browser Telegram Login, 0-Click TMA Auto-Login, Locale Sync, Anti-Cheat Lite & Exam Engine N+1 Optimization (2026-12-31)
- **Maqsad:** Telegram Mini App ichidan ochilganda 0-bosishda avtomatik kirishni tiklash, brauzerdan `@grandec_uz_bot` orqali qaytilganda ham asl tab, ham yangi ochilgan tabda 1-klikda avtomatik kirishni ta'minlash, bot tasdiqlash xabarlarini foydalanuvchi tanlagan tilda (`uz`/`ru`/`en`) yuborish, GRANDEC imtihon dvigateliga Anti-Cheat Lite (deterministik aralashtirish + 0–100 ishonchlilik reytingi + tezlik anomaliyasi + tab almashish chegarasi) va nol N+1 backend/frontend tezlashtirishni joriy qilish.
- **Bajarildi:**
  - **Stage 1 — 0-Click TMA Auto-Login & 1-Click Browser Magic Exchange (`apps/notifications/models.py`, `migrations/0023`, `apps/accounts/services/telegram_auth.py`, `apps/accounts/views_telegram_auth.py`, `apps/webapi/urls.py`, `apps/notifications/bot/handlers.py`, `frontend/src/pages/tma/telegram.ts`, `frontend/src/lib/telegramAuthSession.ts`, `frontend/src/auth/AuthContext.tsx`, `frontend/src/components/TelegramAuthButton.tsx`, `frontend/src/pages/Login.tsx`):**
    - Additiv nol-uzilishli migratsiya (`notifications.0023`): `TelegramAuthToken.lang` (`db_default="uz"`), `exchange_code_hash` (`unique=True, null=True`), `exchange_expires_at` (`null=True`).
    - TMA 0-klik kirish: `tgWebAppData` modul yuklanishi bilan ushlanib `sessionStorage` da saqlanadi, `hasTelegramLaunch()` WebView proksilarini aniqlaydi, `TelegramAuthButton` SDK yuklanishini kutadi va TMA ichida foydalanuvchini hech qachon brauzer deep-link halqasiga tushirmaydi; `verify_telegram_webapp_init_data` WebView qayta yuklanishlari uchun `WEBAPP_MAX_AGE_SECONDS = 86400` va `consume_replay=False` bilan ishlaydi.
    - Brauzer 1-klik qaytish: `POST /api/v1/auth/telegram/bot-session/` `lang` ni saqlaydi; bot `/start auth_...` da atomik `select_for_update()` bilan bir martalik SHA-256 `exchange_code_hash` (5 daqiqa TTL) chiqaradi, tasdiqlash xabarini sessiya tilida (`session.lang -> user.language -> fallback -> uz`) yuboradi va qaytish tugmasini `https://grandec.uz/login?tg_exchange=<code>` hamda Mini App tugmasini `https://grandec.uz/` ga yo'naltiradi.
    - `POST /api/v1/auth/telegram/bot-exchange/` bir martalik kodni atomik ravishda iste'mol qiladi (takroriy urinish `401` bilan bloklanadi); `Login.tsx` query parametrni darhol `history.replaceState` orqali tozalaydi, `safeNext` bilan open-redirect ni bloklaydi va `localStorage` + `BroadcastChannel` orqali barcha tablarni sinxronlashtiradi.
  - **Stage 2 — GRANDEC Exam Engine Optimizatsiyasi: Anti-Cheat Lite, Nol N+1 va CBT UX (`apps/tests/models.py`, `migrations/0052`, `apps/tests/integrity.py`, `apps/tests/services.py`, `apps/tests/bmb_diagnostics.py`, `apps/tests/serializers.py`, `apps/tests/views.py`, `apps/tests/views_bmb_diagnostics.py`, `apps/results/serializers.py`, `apps/tests/studio_service.py`, `apps/tests/exam_analytics.py`, `TakeTest.tsx`, `FormulaText.tsx`, `IntegrityTrustBadge.tsx`, `ExamReport.tsx`, `Results.tsx`, `TeacherStudioEditor.tsx`):**
    - Additiv nol-uzilishli migratsiya (`tests.0052`): `Test.shuffle_options`, `Test.max_tab_switches`; `TestAttempt.shuffle_seed`, `integrity_score` (`db_default=100`), `tab_switch_count`, `copy_attempt_count`, `integrity_events` (`db_default=[]`), `auto_submitted_for_integrity`.
    - Deterministik urinish aralashtirish (`random.Random(shuffle_seed)`): o'qish matnlari (`reading_passage_id`) va bo'limlar (`section_id`) kontekstini buzmaydi, sahifa yangilanganda 100% barqaror va baholashga to'liq mos.
    - `POST /api/v1/attempts/<id>/integrity-event/` (talaba egadorligi `403`, rate-limit `60/min`, max `50` hodisa, tezlik anomaliyasi tekshiruvi, `max_tab_switches` chegarasida avto-topshirish + `result_id` qaytarish).
    - Nol N+1 optimizatsiyasi (45 savolli test): `SyncAttemptAnswersView` 13 so'rov, `AttemptDetailView` 14 so'rov, `SubmitAttemptService` 48 (kadroviy baholash 19 + `ErrorNotebookEntry` bulk upsert 3 so'rov), `ResultDetailView` 27 so'rov.
    - Frontend CBT tezligi va UX: `React.memo` (`FormulaText`, `PaletteBadge`, `IntegrityTrustBadge`), `useMemo`/`useCallback`, desktop klaviatura qisqartmalari (`1–4`/`A–D`, `←`/`→`, `F` — matn maydonlarida o'chiq), `TeacherStudioEditor` sozlamalari va `ExamReport`/`Results` da Trust Score nishoni.
  - **Stage 3 — Deploy Gigiyenasi, Testlar & O'z-o'zini Audit (`deploy/remote-deploy.sh`, `tests/test_1click_telegram_auth_and_exam_opt.py`, `frontend/tests/1click-auth-and-exam-opt.test.ts`):**
    - `deploy/remote-deploy.sh` dagi `display_order` -> `sort_order` xatosi tuzatildi.
    - `translations.json` ga `17` ta simmetrik `uz`/`ru`/`en` kalit (`6,685` kalit); keng qamrovli backend va frontend testlari yozildi.
    - O'z-o'zini auditda `AttemptIntegrityEventView` da `SubmitAttemptService.execute` qaytargan `AttemptResult` dan `Result.id` ni olish va cross-tab `exchangeBotCode` poygasida noto'g'ri xato chiqmasligi tuzatildi.
- **Holat:** Lokal tekshiruv yakunlanmoqda -> PR -> 7/7 CI GREEN -> `main` squash-merge -> GHCR build -> `grandec.uz` deploy.

### 4.32. Paid Full Tests, Pro 10-Essay / Premium Plans, DeepSeek AI Explain Gate, Superadmin Force-Delete, Student Dashboard Overhaul & Bulk JSON Import (2026-12-30)
- **Maqsad:** To'liq testlarni pullik rejimda himoyalash (`is_free=False` sukut bo'yicha), 30 kunlik kanonik tariflarni (`Bepul` / `Pro` 10 ta AI esse + keshlangan DeepSeek AI tushuntirish / `Premium` cheksiz AI esse + barcha testlar) server darajasida joriy qilish, Superadmin uchun nol `ProtectedError` bilan kaskad o'chirish, o'quvchi Dashboardini nol-chalkashlikli yagona harakatga yo'naltirish va BMB formatli tezkor bulk JSON importini qo'shish.
- **Bajarildi:**
  - **Stage 1 — Pullik to'liq testlar, Pro (10 esse / 30 kun) vs Premium va DeepSeek AI Explain cheklovi (`apps/tests/models.py`, `migrations/0051_test_is_free.py`, `apps/tests/access_policy.py`, `apps/tests/ai_explain_cache.py`, `apps/payments/management/commands/setup_plans.py`, `apps/payments/entitlements.py`, `apps/subscriptions/services/quota.py`, `apps/webapi/views_billing.py`, `apps/webapi/views_essay_studio.py`, `apps/webapi/views_essays.py`, `frontend/src/components/QuestionReview.tsx`):**
    - Additiv migratsiya (`0051_test_is_free.py`): `Test.is_free` (`default=False`, `db_default=False`).
    - Kanonik 30 kunlik tariflar: `Bepul` (`test_limit=0`, esselar yopiq), `Pro` (30 kun, cheksiz testlar, `select_for_update` atomik 10 ta AI esse kvotasi -> 11-urinishda `403 ESSAY_QUOTA_EXCEEDED` + `limit`/`used`/`remaining_essays`, keshlangan DeepSeek AI tushuntirish), `Premium` (30 kun, barcha testlar, cheksiz AI esse tahlili, keshlangan DeepSeek AI tushuntirish).
    - `POST /api/v1/attempts/<attempt_id>/questions/<question_id>/explain/` faqat faol `Pro`/`Premium` (va staff) uchun ochildi; `Bepul` hamda faqat ustoz kodi bilan kirgan foydalanuvchilar `403 PLAN_REQUIRED` oladi (`QuestionReview.tsx` da `/subscribe` tugmasi bilan).
  - **Stage 2 — Superadmin Xavfsiz Majburiy Kaskad O'chirish (`apps/webapi/admin_delete.py`, `views_panel.py`, `views_admin_stage2.py`, `apps/tests/views_national_mock.py`, `apps/accounts/services/admin_accounts.py`, `AdminForceDeleteModal.tsx`, `PanelTests.tsx`, `PanelUsers.tsx`):**
    - `DELETE /api/v1/panel/force-delete/<entity>/<pk>/?force=true` va mavjud admin delete endpointlari `?force=true` orqali barcha bog'liq jadvallarni (shu jumladan PR #187/#188/#189: `TeacherTestAccessCode`, `ErrorNotebookEntry`, `QuestionExplanationCache`, `NationalMockEvent`/`Registration`, `ExamResultCertificate`) `transaction.atomic()` ichida `ProtectedError` siz o'chiradi va `{ deleted: true, cascade_deleted: { ... } }` qaytaradi.
    - O'zini o'chirish qat'iy bloklangan (`400 CANNOT_DELETE_SELF`); o'quvchi va ustozlar `403` oladi; PII/sir siz qisqa audit yozuvi saqlanadi.
  - **Stage 3 — O'quvchi Dashboardini Qayta Qurish (`apps/webapi/views_dashboard.py`, `frontend/src/pages/Dashboard.tsx`):**
    - Yuqori **Tarif va Kirish paneli** (`Bepul`/`Pro`/`Premium`, `DD.MM.YYYY` muddat, AI esse kvotasi, 1-bosishda `TeacherCodeUnlockModal`, `Upgrade` tugmasi).
    - Yagona asosiy **"Keyingi qadam"** qahramon kartasi (davom etayotgan urinish -> jonli Respublika Mock -> `ErrorNotebookEntry` takrorlash -> to'liq imtihon).
    - Ixcham natijalar chizig'i (Rasch ball + daraja, zaif mavzu, `DD.MM.YYYY` oxirgi urinishlar, `>= 44px` mobil tugmalar, nol `.tma` email sizishi).
  - **Stage 4 — Tezkor Bulk JSON Test Importi (`apps/tests/json_bulk_import.py`, `apps/exam_ecosystem/smart_paste.py`, `frontend/src/ecosystem/smartPaste/SmartPasteStudio.tsx`):**
    - `POST /api/v1/tests/import-json/[?preview=true]` va `publish_smart_paste_exam`: `transaction.atomic()` ichida `bulk_create` (nol N+1), BMB MCQ + Ochiq + Moslashtirish + Matn (`ReadingPassage`) + `enable_rash`, sukut bo'yicha pullik (`is_free=False`), O'zbek apostroflari / BOM / registr normallashtirish, DoS/XSS himoyasi, `preview=true` (0 ta DB yozuvi), lokalizatsiyalangan (`uz`/`ru`/`en`) savol-kesimidagi aniq xatolar, frontendda Preview + Namuna JSON + AI shablon nusxalash.
  - **Stage 5 — Testlar, O'z-o'zini Audit va Xavfsiz Deploy (`tests/test_paid_plans_admin_delete_dashboard_json.py`, `frontend/tests/paid-plans-admin-delete-dashboard-json.test.ts`, `deploy/remote-deploy.sh`):**
    - `translations.json` ga `32` ta simmetrik `uz`/`ru`/`en` kalit (`6,668` kalit); `deploy/remote-deploy.sh` ga avtomatik `setup_plans` hamda sirsiz reliz tekshiruvi qo'shildi.
    - O'z-o'zini auditda `admin_delete.py` va `admin_accounts.py` dagi `ErrorNotebookEntry.source_test_id` FK xatosi, `Dashboard.tsx` (`tier.code`), `PanelUsers.tsx` (qat'iy TS roli), va `ai_explain_cache.py` docstring mosligi tuzatildi.
- **Holat:** Lokal tekshiruv yakunlanmoqda, PR -> 7/7 CI GREEN -> `main` squash-merge -> `grandec.uz` deploy.

### 4.31. Wave B: Umumrespublika Jonli Mock, QR-Verified Official Certificates & Zero-Waste Cached AI Explanations (2026-12-30)
- **Maqsad:** Rejalashtirilgan Umumrespublika jonli mock imtihonlari + yakuniy 1PL+PCM Rasch kalibratsiyasi + `grandec.uz/verify/<code>` HMAC-SHA256 QR sertifikatlari (Feature #4) hamda nol-isrofli keshlangan AI savol tushuntirish tizimini (Feature #5) qo'shish.
- **Bajarildi:**
  - **Feature #4 — Umumrespublika Jonli Mock & QR-Tasdiqlangan Sertifikatlar (`apps/tests/models.py`, `migrations/0050_national_mock_qr_cert_and_ai_explain_cache.py`, `national_mock.py`, `views_national_mock.py`, `tasks.py`, `services.py`, `views.py`, `apps/results/serializers.py`, `config/settings/base.py`, `VerifyCertificate.tsx`, `QrCertificateModal.tsx`, `NationalMockPanel.tsx`, `Tests.tsx`, `Results.tsx`):**
    - Additiv migratsiya (`0050`): `NationalMockEvent`, `NationalMockRegistration`, `ExamResultCertificate` (`GRC-XXXXXXXX`, HMAC-SHA256 via `CERTIFICATE_SECRET_KEY`).
    - Server-avtoritativ vaqt oynasi nazorati (`403 MOCK_NOT_STARTED` + `starts_at`, `403 MOCK_ENDED`, bitta rasmiy urinish + to'g'ridan-to'g'ri `/tests/<id>/start/` aylanib o'tishga qarshi himoya).
    - Idempotent yakunlash (`POST /api/v1/admin/national-mocks/<id>/finalize/`, faqat staff/admin, `transaction.atomic()` + `select_for_update(of=("self",))`, tugallanmagan urinishlarni avto-yakunlash, real `calibrate_pcm_jmle` 1PL+PCM Rasch, `A+`..`C` daraja, foizlik o'rin, Respublika va hudud reytingi, QR sertifikat berish) + Celery Beat `tests.finalize_ended_national_mocks`.
    - Ommaviy reyting (`GET /api/v1/national-mocks/<id>/leaderboard/`) va ommaviy tekshiruv (`GET /api/v1/certificates/verify/<code>/`, throttled `60/minute`, `DD.MM.YYYY`, `.tma`/email/telefon/PII nol).
    - Frontend: `/verify/:code`, `Tests.tsx?tab=mocks` (jonli taymer, hudud tanlash, reyting jadvali; `?tab=errors` bilan uyg'un, sidebar bloti nol), `QrCertificateModal` (1200x840 PNG + ichki QR + 1-bosishda Telegram ulashish) `Results.tsx` va mock natijalarida.
  - **Feature #5 — Nol-Isrofli Keshlangan AI Savol Tushuntirish (`apps/tests/models.py`, `ai_explain_cache.py`, `views_national_mock.py`, `config/settings/{base,test,production}.py`, `QuestionReview.tsx`, `TestAddictiveResults.tsx`, `Results.tsx`):**
    - `QuestionExplanationCache` (`question`, `lang`, SHA-256 `content_hash`, `prompt_version` unikal kaliti — savol tahrirlanganda kesh avtomatik yangilanadi).
    - `POST /api/v1/attempts/<attempt_id>/questions/<question_id>/explain/` (`ai-explain: 15/minute` `base.py`/`test.py`/`production.py` da): imtihon paytida qat'iy blok (`403 ATTEMPT_NOT_SUBMITTED`), jonli Umumrespublika mock oynasi yopilguncha anti-kolluziya bloki (`403 MOCK_STILL_RUNNING`), kesh-birinchi (`hit_count` atomik +1, 0 OpenRouter token) + `cache.add` stampede qulfi + savepoint-xavfsiz saqlash + kalitsiz `503 AI_EXPLAIN_UNAVAILABLE`.
    - `QuestionReview.tsx`: har bir savol ostida `>= 44px` **"✨ Yechimini tushuntir"** tugmasi, `<FormulaText>` orqali XSS-xavfsiz ko'rsatish (`dangerouslySetInnerHTML` nol), kesh nishoni va qayta urinish.
  - **O'z-o'zini audit qilishda topilgan va merge oldidan tuzatilgan 4 ta nuqson:** (1) Jonli Respublika mock erta yakunlovchilarining oynasi yopilmay turib AI tushuntirish orqali javob olishini bloklash (`403 MOCK_STILL_RUNNING`), (2) stampede kutish oynasini `2s` dan `12s` ga kengaytirish (`24 x 0.5s`), (3) `/tests/<id>/start/` orqali jonli mockni to'g'ridan-to'g'ri boshlashni `start_national_mock_attempt` ga atomik bog'lash, (4) `390px` mobil reyting jadvalida raqamli ustunlarda `whiteSpace: nowrap`.
  - **i18n & Testlar:** `translations.json` ga `63` ta simmetrik `uz`/`ru`/`en` kalit (`6,636` kalit); `tests/test_national_mock_qr_cert_and_ai_explain.py` va `frontend/tests/national-mock-cert-ai-explain.test.ts`.
- **Holat:** Lokal tekshiruv, 7/7 CI GREEN va `main` ga squash-merge jarayonida (VPS deploy keyinroq alohida bajariladi).

### 4.30. Wave A: BMB-Grade Offline CBT Engine, Cognitive Diagnostics, Item Analysis & Smart Error Notebook (2026-12-30)
- **Maqsad:** Milliy Sertifikat (BMB) darajasidagi oflayn-bardoshli CBT tizimi (Feature #1) hamda kognitiv tahlil, ustoz psixometrik item tahlili va `@grandec_uz_bot` intervalli takrorlashli "Xatolar daftari" (Feature #3) funksiyalarini yagona orqaga mos relizda qo'shish.
- **Bajarildi:**
  - **Feature #1 — Oflayn-bardoshli CBT, BMB formatlari va mikro-vositalar (`apps/tests/models.py`, `migrations/0049_bmb_cbt_telemetry_and_error_notebook.py`, `bmb_diagnostics.py`, `views_bmb_diagnostics.py`, `services.py`, `frontend/src/lib/offlineCbtStore.ts`, `pages/TakeTest.tsx`):**
    - Idempotent `POST /api/v1/attempts/<id>/sync-answers/` batch sinxronizatsiyasi (`transaction.atomic()`, `select_for_update(of=("self",))`, qat'iy egadorlik, `ATTEMPT_PAUSED` `409`, server-avtoritativ `expires_at` / `408`).
    - `IndexedDB` (`grandec_cbt_offline_v1`) + `localStorage` zaxirasi, har `5s`, `online` va `visibilitychange`/`pagehide` keepalive flush, sticky sarlavhada holat indikatori (`Saqlandi` / `Sinxronlanmoqda` / `Oflayn — lokal saqlandi`) va uzilishdan so'ng avtomatik tiklash.
    - BMB qisqa ochiq javob normallashtirish (bo'shliq, registr, apostrof, `,`/`.` kasr va ko'p variant), moslashtirish (`matching`), matn + savol split-screen/mobil yig'iluvchi drawer, ixtiyoriy `Test.linked_essay_topic` (Test + Esse birlashgan natija), desktop o'ng-tugma + `>= 44px` variantni chizib tashlash (strikethrough) va XSS-xavfsiz matn ajratgich.
  - **Feature #3 — Kognitiv tahlil, Psixometrik Item Analysis & Xatolar daftari (`apps/tests/bmb_diagnostics.py`, `views_bmb_diagnostics.py`, `apps/results/serializers.py`, `apps/notifications/tasks.py`, `config/settings/base.py`, `CognitiveDiagnosticsCard.tsx`, `TeacherItemAnalysisPanel.tsx`, `ErrorNotebookPanel.tsx`, `Results.tsx`, `TeacherStudioResults.tsx`, `Tests.tsx`):**
    - `StudentAnswer` telemetriyasi (`time_spent_ms`, `change_count`, `first_choice_correct`, `first_answer_snapshot`) va `Results` da **"Kognitiv tahlil"** kartasi (o'rtacha vaqt, eng sekin 3 savol, `to'g'ri -> noto'g'ri` / `noto'g'ri -> to'g'ri` hisoblagich va maslahat).
    - Ustoz uchun qat'iy RBAC bilan himoyalangan `GET /api/v1/teacher/tests/<id>/item-analysis/` (muallif/admin `200`, boshqa ustoz/o'quvchi `403`, `<20%` va noto'g'ri kalit shubhasi belgilari) — `TeacherStudioResults` ichida (sidebar bloti nol).
    - `ErrorNotebookEntry` (SM-2-lite: `1 kun -> 3 kun -> 7 kun -> o'zlashtirilgan`, xato bo'lsa `0` ga qaytish), `GET /api/v1/error-notebook/`, `POST /api/v1/error-notebook/<id>/practice/` (MCQ, qisqa javob va moslashtirish; bo'sh so'rov `400 ANSWER_REQUIRED`), `Tests.tsx` da `?tab=errors` tabi hamda Celery Beat kunlik `notifications.send_error_notebook_reminders` (atomik `NotificationLog` `dedup_key`, `https://grandec.uz/tests?tab=errors` `WebAppInfo`, token redaksiyasi).
  - **O'z-o'zini audit qilishda topilgan va merge oldidan tuzatilgan 5 ta nuqson:** `SyncAttemptAnswersView` da `ATTEMPT_PAUSED` `409` tekshiruvi, `send_error_notebook_reminders` da atomik `IntegrityError` dedup bandi, `TakeTest.tsx` `doSubmit` pre-flush telemetriya uzatish, `ErrorNotebookPracticeView` bo'sh payload `400 ANSWER_REQUIRED` himoyasi va `ErrorNotebookPanel.tsx` da `matching` juftliklari uchun mashq UI qo'shildi.
  - **i18n & Testlar:** `translations.json` ga `57` ta simmetrik `uz`/`ru`/`en` kalit qo'shildi; `tests/test_bmb_cbt_diagnostics_error_notebook.py` va `frontend/tests/bmb-cbt-diagnostics-error-notebook.test.ts` yozildi.
- **Holat:** Lokal tekshiruv, 7/7 CI GREEN va `main` ga squash-merge jarayonida (VPS deploy keyinroq alohida bajariladi).

### 4.29. 27,000 UZS Subscription, Teacher Free Access Codes & Carryover Hardening (2026-12-30)
- **Maqsad:** Stage 0 jonli bot/auth tekshiruvidan so'ng 3 ta texnik hardening tuzatishini kiritish, 27 000 so'm/oy ustoz testlari obunasini va ustoz bepul kirish kodlari tizimini (`TeacherTestAccessCode` + `TeacherTestAccessRedemption`) to'liq backend + frontend UI bilan qo'shish hamda `Tests`/`TestDetail`/`TakeTest`/`TeacherStudio` UI/UX auditini yakunlash.
- **Bajarildi:**
  - **Stage 0 Jonli Tekshiruv (`bestway-vps`):** `getMe` (`ok=True`, `grandec_uz_bot`), `getChatMenuButton` (`web_app`, `https://grandec.uz/`), `getMyCommands` (`38` buyruq), `/api/v1/auth/telegram/config/` (`200`), `bot-session` yaratish (`201`) va poll (`200 PENDING`), `/login` va `bestwayec.uz` (`200`).
  - **3 ta Hardening Tuzatishi:**
    - `frontend/src/lib/telegramBot.ts` (`useTelegramBotUsername`) qo'shildi va barcha `frontend/src` fayllaridan qattiq yozilgan `uz_essaygrader_bot` olib tashlandi (`0` ta qoldi).
    - `apps/notifications/management/commands/run_bot.py`: `InvalidToken` alohida ushlandi va `sanitize_bot_error` barcha token shablonlarini xavfsiz qisqartiradi (`[REDACTED_TOKEN]`).
    - `deploy/remote-deploy.sh`: muvaffaqiyatli deployda `.env.prod` ichidagi `IMS_IMAGE_TAG` ham `.last_good_tag` bilan sinxronlanadi (`chmod 600`).
  - **Backend (`apps/tests/models.py`, `migrations/0048_teacher_test_access_codes.py`, `access_codes.py`, `views_access_codes.py`, `access_policy.py`, `visibility.py`, `serializers.py`, `apps/webapi/urls.py`, `apps/payments/models.py`):**
    - `27 000` so'm / `30` kunlik oylik tarif (`premium`, server-side authoritative price) va `<= timezone.now()` aniq muddat tekshiruvi.
    - `TeacherTestAccessCode` va `TeacherTestAccessRedemption` (`select_for_update()` + `IntegrityError` idempotent redeem, `ScopedRateThrottle` `access-code-redeem: 10/minute`, qat'iy RBAC: ustoz faqat o'z testlariga kod yaratadi/o'chiradi).
    - `/api/v1/tests/access-codes/redeem/`, `/api/v1/teacher/access-codes/`, `/api/v1/teacher/access-codes/<id>/deactivate/`.
    - `TestListSerializer` va `test_access_payload` da `has_access`, `access_reason`, `subscription_price_uzs: 27000`, `can_redeem_teacher_code: true`.
  - **Frontend (`TeacherCodeUnlockModal.tsx`, `TeacherAccessCodesPanel.tsx`, `Tests.tsx`, `TestDetail.tsx`, `TeacherStudio.tsx`, `JoinGroup.tsx`, `index.css`, `exam.css`, `translations.json`):**
    - O'quvchi uchun **Ustoz kodi bilan bepul ochish** + **Oylik obuna — 27 000 so'm / oy** ikki yo'lli modali.
    - Ustoz uchun `TeacherStudio` ichida **Bepul kodlar** tabi (bitta test yoki barcha testlar, 1-klik Copy, Telegram Share, Deactivate; Teacher sidebar `<= 5`).
    - `TakeTest` / `index.css` / `exam.css` Dark/Light kontrast (`.q-palette-badge.done`/`.rose`), sticky topbar va `390px` `FormulaText` gorizontal overflow tuzatildi.
    - `translations.json` ga `46` ta simmetrik `uz`/`ru`/`en` kalit qo'shildi (`6,518` kalit).
  - **PR #187 Adversarial Security, Billing & UX Audit Hardening:**
    - `App.tsx`: `SubscribeEntry` orqali `/subscribe?plan=premium` to'g'ridan-to'g'ri 27 000 so'm `Subscribe` checkout sahifasini (`premium` oldindan tanlangan holda) ochadi, oddiy `/subscribe` esa `Plans` sahifasini saqlaydi.
    - `apps/tests/services.py`, `apps/tests/views.py`, `frontend/src/lib/httpClient.ts`, `TestDetail.tsx`: `TestAccessDeniedError.reason_code` (`DENIED_SUBSCRIPTION_REQUIRED`) `StartAttemptView` va `QuickMockJoinView` (403) dan qaytariladi va `TestDetail.tsx` da to'g'ridan-to'g'ri `TeacherCodeUnlockModal` ni ochadi.
    - `apps/tests/access_codes.py`, `views_access_codes.py`: nofaol/bloklangan ustoz kodlari darhol bloklanadi, nashr qilinmagan yakka test kodini ishlatish `TEST_UNAVAILABLE` (400) bilan rad etiladi (ishlatish soni oshmaydi), maxsus kod belgilar tekshiruvi (`[A-Z0-9_-]{6,32}`) va `IntegrityError -> 409 CODE_EXISTS` himoyasi qo'shildi.
    - `deploy/remote-deploy.sh`: `sed -i` o'rniga `umask 077` + `awk ENVIRON["IMS_IMAGE_TAG"]` + atomik `mv` bilan `.env.prod` xavfsiz yangilanadi (`0600`).
    - `apps/notifications/management/commands/run_bot.py`: zanjirli (`__cause__`/`__context__`) `InvalidToken` va sozlangan token matnini to'liq qisqartirish qo'shildi.
    - `TeacherCodeUnlockModal.tsx`, `TeacherAccessCodesPanel.tsx`, `Tests.tsx`, `index.css`: modal yopilganda holatni tozalash, `Escape` tugmasi, dinamik narx formati va `390px` mobil `>= 44px` tegish nishonlari (`.q-palette-badge`, modal/panel tugmalari) mustahkamlandi.
- **Jarayonda:** 7/7 CI GREEN tekshiruvi va `main` ga squash-merge (VPS deploy keyinroq alohida bajariladi).

### 4.28. Landing Motion Polish, Sticky Topbar Fix & Full Telegram Mini App Auth (2026-12-29)
- **Maqsad:** Flagship landing sahifadagi sticky topbar bleed-through muammosini tuzatish, yengil 60fps `IntersectionObserver` scroll-reveal va workbench animatsiyalarini qo'shish, Telegram Bot Menu Button + `/start` Mini App tugmalari + `/start auth_<token>` ikki tugmali tasdig'i hamda v1 `webapp` auto-auth / theme sync oqimini yakunlash.
- **Bajarildi:**
  - **Landing Topbar & 60fps Motion (`frontend/src/styles/landing.css`, `frontend/src/pages/Landing.tsx`):**
    - Sticky topbar shaffofligi kamaytirilib (`rgba(7,11,18,0.94)` Dark / `rgba(248,250,252,0.95)` Light), `backdrop-filter: blur(16px) saturate(150%)`, aniq bottom border va shadow qo'shildi.
    - Yengil `IntersectionObserver` (`useScrollReveal`) hook, hero stagger, workbench progress bar (`scaleX`), score badge pop, tab-switch transition (`key={wbTab}`), `JONLI MODEL` glow pulse, karta hover lift va qat'iy `@media (prefers-reduced-motion: reduce)` qo'llanildi.
  - **Telegram Bot Menu Button & GRANDEC Auth (`config/settings/base.py`, `apps/notifications/management/commands/run_bot.py`, `apps/notifications/bot/handlers.py`):**
    - `TELEGRAM_BOT_USERNAME` va `TELEGRAM_BOT_NAME` qo'llab-quvvatlandi; `run_bot.py` loglardan tokenning oxirgi belgilarini ham olib tashladi.
    - `post_init` da `set_chat_menu_button(MenuButtonWebApp(text="GRANDEC", web_app=WebAppInfo(url="https://grandec.uz")))` xavfsiz `try/except` bilan ro'yxatdan o'tkazildi.
    - Oddiy `/start` (yangi va mavjud foydalanuvchilar uchun `uz`/`ru`/`en`) Mini App (`/tests`), PIN Live (`/live`) va Brauzer (`https://grandec.uz`) tugmalarini ko'rsatadi; `/start auth_<token>` ism/holat bilan birga `Saytga qaytish` (`https://grandec.uz/login`) va `Shu yerda Mini App’da ochish` (`WebAppInfo("https://grandec.uz")`) tugmalarini qaytaradi.
  - **Frontend GRANDEC Auth & TMA Auto-Auth (`TelegramAuthButton.tsx`, `AuthContext.tsx`, `pages/tma/telegram.ts`, `lib/api.ts`, `translations.json`):**
    - `TelegramAuthButton.tsx` da `1.5s` polling, `visibilitychange`/`focus` tezkor tekshiruv va `Tasdiqlandi! Kirilmoqda...` (`tg_auth_approved`) bosqichi qo'shildi.
    - `TelegramAuth.loginWithInitData` `/api/v1/auth/telegram/webapp/` ga ulandi; `AuthContext.tsx` `themeChanged` sinxronizatsiyasi va login-wall siz `landingFor(resolved)` yo'naltirishni bajaradi.
    - `translations.json` (`uz`/`ru`/`en`) 100% simmetrik saqlandi; `FooterCredit` Instagram havolasi tegilmadi.
  - **Tekshiruv:** `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0 issues`), `ruff check .` (`All checks passed!`), `pytest` (`71 passed, 10 subtests passed`), `npx tsc --noEmit` (`0`), `npm run lint` (`0 errors`), `npm test` (`172/172`), `npm run build` (`4.60s`).
- **Jarayonda:** PR ochish, 7/7 GitHub Actions CI tekshiruvi, `main` ga squash-merge, `/opt/lms` deploy va `bot` konteynerini xavfsiz ishga tushirish.

### 4.27. Flagship GRANDEC Landing Page & Edge-Safe Deploy Templates (PR #182) (2026-12-26)
- **Maqsad:** Asl GRANDEC akademik flagship bosh sahifasini (`#070B12` Dark default / `#F8FAFC` Light, Gold + Emerald, interaktiv 3-tabli workbench, assimetrik Bento, 3-qadam, auditoriya kartalari, multi-platforma va 3-ustunli footer) qurish hamda `/opt/edge-proxy/` ortida port to'qnashuvisiz ishlovchi edge-safe deploy shablonlarini qo'shish.
- **Bajarildi:**
  - **Flagship Landing (`frontend/src/pages/Landing.tsx`, `frontend/src/styles/landing.css`, `frontend/src/i18n/translations.json`):**
    - Pure CSS radial emerald-gold aura va arxitektura hairline grid, `tabular-nums`, sticky bir qatorli topbar (`UZ | RU | EN`, Sun/Moon, `Kirish`, `Boshlash`, `390px` mobil menyu).
    - Assimetrik Hero va jonli 3-tabli interaktiv workbench (`Rasch & Natija`, `PIN Live & QR`, `AI Esse & Paste`).
    - Assimetrik Bento grid (`1PL+PCM Rasch & DTM` SVG egri chizig'i, `Smart Paste 2.0 & 1-klik PIN Live`, `AI Esse`, `Zaif Mavzular Xaritasi`, `9 Fan Milliy Sertifikat Banki`), 3-qadam (`01 -> 02 -> 03`), 3 ta auditoriya kartasi, multi-platforma strip (`@uz_essaygrader_bot` & Web CBT/PIN Live), final CTA banner, 3-ustunli footer, `GRANDEC` watermark va `FooterCredit` Instagram havolasi.
    - `translations.json` ga `141` ta 100% simmetrik `glp_*` kaliti (`uz`/`ru`/`en`) qo'shildi (`6,471` kalit, `0` bo'sh qiymat).
  - **Edge-Safe Deploy Templates (`deploy/docker-compose.behind-edge.yml`, `deploy/nginx/default.behind-edge.conf`, `deploy/remote-deploy.sh`):**
    - `ports: !reset []` bilan host `80/443` bog'lanishi olib tashlandi; `edge-proxy-net` (`lms-edge-upstream`) tarmog'i va `ulimits.nofile: 65536` ulandi.
    - Ichki HTTP port `80` Nginx shabloni SPA, `/static/`, `/_private_media/` & `/internal/media/`, `/api/`, `/admin/`, `/ws/`, `/healthz/`, `client_max_body_size 50m` va `proxy_buffering off` ni saqlaydi.
    - `remote-deploy.sh` `.env.prod` dagi `COMPOSE_FILE` yoki `docker-compose.behind-edge.yml` ni avtomatik aniqlaydi va standalone host-80/443 preflightni o'tkazib yuboradi.
  - **Testlar va tekshiruv:** `frontend/tests/flagship-landing-pr182.test.ts` (`169/169` passed), `tests/test_edge_safe_deploy_pr182.py` (`35/35` pytest passed), `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0 issues`), `ruff check .` (`All checks passed!`), `npx tsc --noEmit` (`0`), `npm run lint` (`0 errors`), `npm run build` (`4.33s`).
- **Jarayonda:** PR #182 push, 7/7 CI GREEN, squash-merge, GHCR image va `bestway-vps` dual-site edge cutover.

### 4.26. Telegram Auth Overhaul & Next Phase Growth/Retention Loop (PR #181) (2026-12-26)
- **Maqsad:** Jonli `grandec.uz/login` dagi dublikat/aralash-til Telegram tugmasini bartaraf etish, mobil/desktop bot deep-link polling va HMAC tekshiruvini mustahkamlash, ustozlar uchun 1-klik ulashish + SVG QR sinfxona uzatishini hamda o'quvchilar uchun imtihondan keyingi zaif mavzular + Telegram ulash siklini ishga tushirish.
- **Bajarildi:**
  - **Telegram Auth Backend & Bot (`apps/accounts/services/telegram_auth.py`, `apps/notifications/bot/handlers.py`):**
    - `verify_telegram_widget_payload` faqat rasmiy Telegram Login Widget maydonlari (`id`, `first_name`, `last_name`, `username`, `photo_url`, `auth_date`) bilan `data_check_string` tuzadi (`None`/ixtiyoriy maydonlarni o'tkazib yuboradi, int qiymatlarni izchil `str` ga aylantiradi); replay kesh faqat imzo, `auth_date` va `id` tekshiruvi o'tgandan keyingina band qilinadi.
    - `resolve_or_create_telegram_user` da `IntegrityError` poyga holatlari `transaction.atomic()` ichida xavfsiz qayta yechiladi; `build_auth_response_payload` da ulangan Ustoz/Admin/Staff hech qachon talaba onboardingiga (`/profile#subject-choose`) tushirilmaydi va roli saqlanadi.
    - `@uz_essaygrader_bot` `/start auth_<token>` (va `/start link_<token>`) foydalanuvchi tilini aniqlab (`uz`/`ru`/`en`), tasdiq xabari bilan 1-bosishda qaytish tugmasini (`🌐 grandec.uz ga qaytish` -> `https://grandec.uz/login`), muddati o'tgan/ishlatilgan token uchun esa qulay qayta kirish xabari + havola tugmasini yuboradi.
  - **Telegram Auth Frontend (`TelegramAuthButton.tsx`, `TelegramLinkCard.tsx`, `telegramAuthSession.ts`, `Login.tsx`, `Register.tsx`, `lib/api.ts`):**
    - Dublikat ruscha Telegram Widget iframe standart ko'rinishdan olib tashlandi va `tg_auth_widget_toggle` ortiga yashirildi; TMA ichida toza yuklanish + qayta urinish holati qo'shildi.
    - `sessionStorage` (`grandec_tg_bot_auth_session`) orqali mobil sahifa qayta yuklanganda polling avtomatik davom etadi; `visibilitychange` va `focus` hodisalarida foydalanuvchi Telegramdan qaytishi bilan darhol poll yuboriladi; `410`/`429`/`403` uchun lokalizatsiyalangan xato bannerlari + 1-klik qayta urinish ulandi.
    - `Login.tsx`: bir qatorli `O'quvchi` / `Ustoz va Admin` tablari, `?next=/panel|/teacher|/enterprise` bo'yicha aqlli standart tab (`resolveInitialAuthTab`), Ustoz tabida Telegram orqali kirish havolasi va toza ro'yxatdan o'tish ierarxiyasi (barcha satrlar `t(...)` orqali 3 tilda).
  - **Next Phase Growth, Teacher Speed & Retention (`shareHelpers.ts`, `ClassroomShareCard.tsx`, `PostExamNextActionCard.tsx`, `LiveHostConsole.tsx`, `Groups.tsx`, `Results.tsx`, `LiveShell.tsx`, `EssayResult.tsx`):**
    - `LiveHostConsole.tsx` va `Groups.tsx` ga 1-klik havola nusxalash, Telegramda ulashish (`t.me/share/url`) va mijoz-tomon SVG QR + Proyektor QR modali (`ClassroomShareCard`) ulandi.
    - `Results.tsx`, `LiveShell.tsx` va `EssayResult.tsx` da **"Keyingi qadam"** (`PostExamNextActionCard`) ulandi: imtihonning zaif mavzulari + `/topics` mashqiga 1-klik CTA hamda Telegram ulanmagan talabalar uchun `/profile` eslatmasi.
    - `PanelUsers.tsx`, `PanelTestAttempts.tsx`, `PanelResults.tsx`, `PanelBilling.tsx`, `PanelSubscriptions.tsx`, `Groups.tsx`, `LiveHostConsole.tsx` da barcha sintetik `tg_<id>@telegram.tma` va `@grandec.uz` emaillar yashirilib, sanalar `DD.MM.YYYY` formatiga keltirildi.
    - `translations.json` ga `40` ta simmetrik `uz`/`ru`/`en` kalit qo'shildi (`6,330` ta kalit, `0` bo'sh qiymat).
  - **Tekshiruv:** `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0 issues`), `ruff check .` (`All checks passed!`), `pytest` (`27/27`), `npx tsc --noEmit` (`0`), `npm run lint` (`0 warnings, 0 errors`), `npm test` (`167/167`), `npm run build` (`✓ built in 2.37s`).
- **Jarayonda:** PR #181 ochish va GitHub Actions 7/7 CI tekshiruvi (merge dan oldin to'xtatiladi).

### 4.25. Security Hardening & Live UI/UX Polish (PR #180) (2026-12-25)
- **Maqsad:** `bot-1` loglarida Telegram bot token sizishini to'liq bartaraf etish, `web`/`nginx`/`bot` konteynerlarida `ulimit -n` (`nofile: 65536`) ni ko'tarish va jonli UI/UX kamchiliklarini 3 tilda (`uz`/`ru`/`en`) tuzatish.
- **Bajarildi:**
  - **Xavfsizlik va konkurentlik (`apps/core/logging_filters.py`, `config/settings/production.py`, `apps/notifications/management/commands/run_bot.py`, `docker-compose.prod.yml`):**
    - `TelegramBotTokenRedactionFilter` (`/bot<id>:<token>/` → `/bot[REDACTED]/`) qo'shildi va `httpx`/`httpcore` log darajasi `WARNING` (`propagate: False`) ga tushirildi.
    - `docker-compose.prod.yml` da `web`, `nginx`, `bot` uchun `ulimits.nofile: { soft: 65536, hard: 65536 }` o'rnatildi.
  - **UI/UX & 3-til simmetriyasi (`displayIdentity.ts`, `panelGovernance.ts`, `PanelConfirmationSection.tsx`, `ImpactPreviewDeleteModal.tsx`, `PermanentDeletionReview.tsx`, `PanelResources.tsx`, `TeacherFinanceDashboard.tsx`, `panel-list.css`, `ui.css`, `translations.json`):**
    - O'chirish modallarida disabled tugma uchun aniq chek-list qo'shildi, autofill (`autoComplete="new-password"` / `"off"`, maxsus field nomlari) bloklandi, `purgeFinance` yoqilganda qarama-qarshi banner o'rniga qizil `s2_purge_banner_active` ogohlantirishi ko'rsatildi, `TeacherProfile` `9999` kvota balansi yozuvlar sonidan aniq ajratildi va `organizations.*` model nomlari `uz`/`ru`/`en` da qo'shildi.
    - `/panel/resources` da chip qirqilishini (`Imtih...`) oldini oluvchi `flex-wrap`/`overflow: visible` tuzatildi va `EGASI` ustunida `tg_...@telegram.tma` / `@grandec.uz` o'rniga toza lokalizatsiyalangan belgi chiqarildi.
    - `/teacher/finance` dan ortiqcha `AI lug'at generatori` tugmasi olindi, barcha sanalar `formatDateDMY` (`DD.MM.YYYY`) ga o'tkazildi, sintetik Telegram emaillar yashirildi.
    - `/panel/feedback` `Javobni saqlash` tugmasining disabled/enabled kontrasti Dark/Light rejimlarda yaxshilandi; talaba yon menyusida Titul/OMR yo'qligi tasdiqlandi.
    - `translations.json` ga `8` ta simmetrik kalit qo'shildi (`6,290` kalit `uz`/`ru`/`en`).
  - **Tekshiruv:** `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0`), `ruff check .` (`All checks passed!`), `pytest` (`15/15`), `npx tsc --noEmit` (`0`), `oxlint` (`0 warnings, 0 errors`), `npm test` (`162/162`), `npm run build` (`pass`).
- **Jarayonda:** PR #180 ochish va GitHub Actions 7/7 CI tekshiruvi (merge dan oldin to'xtatiladi).

### 4.24. Unified Telegram Auth & Ecosystem Finish (PR #179) (2026-12-25)
- **Maqsad:** GRANDEC Ecosystem 2.0 ni yagona kriptografik Telegram autentifikatsiya qatlami (Login Widget + Telegram Mini App `initData` + 1-klik `@uz_essaygrader_bot` Deep-Link + `/profile` bog'lash/uzish), xavfsiz `?next=` deep-link yo'naltirish va 3 tilli (`uz`/`ru`/`en`) natija bildirishnomalari bilan yakunlash.
- **Bajarildi:**
  - **Backend (`apps/accounts/services/telegram_auth.py`, `apps/accounts/views_telegram_auth.py`, `apps/notifications/models.py`, `migrations/0022_telegramauthtoken_approved_payload_json_and_more.py`, `apps/notifications/bot/handlers.py`, `apps/webapi/urls.py`, `apps/webapi/serializers.py`, `apps/accounts/serializers.py`, `apps/accounts/views.py`):**
    - `verify_telegram_widget_payload` (`SHA-256(bot_token)`) va `verify_telegram_webapp_init_data` (`HMAC("WebAppData", bot_token)`) qat'iy ajratildi, constant-time `hmac.compare_digest`, `auth_date` (`<= 300s`, kelajak og'ishi `<= 60s`) va atomik kesh replay himoyasi qo'shildi.
    - `resolve_or_create_telegram_user`: avval `telegram_chat_id`, keyin eski `tg_<id>@telegram.tma` / `@grandec.uz` qatorlarini xavfsiz backfill, aks holda `tg_<id>@grandec.uz` kanonik talaba hisobi yaratiladi; dublikat foydalanuvchi yaratilmaydi; bloklangan hisoblar `403 ACCOUNT_DISABLED`.
    - `TelegramAuthToken` ga additiv `token_hash` (faqat SHA-256 saqlanadi), `status` (`PENDING|APPROVED|CONSUMED|EXPIRED`), `purpose` (`LOGIN|LINK`), `link_user`, `approved_telegram_id`, `approved_payload_json`, `expires_at` (`TTL=180s`) qo'shildi.
    - `/api/v1/auth/telegram/{config,widget,webapp,bot-session,bot-session/<token>,link/start,link/widget,unlink}/` endpointlari ulandi; `@uz_essaygrader_bot` `/start auth_<token>` va `/start link_<token>` handlerlari 3 tilda (`uz`/`ru`/`en`) ishga tushirildi; `AdministrativeAuditEvent` yoziladi.
    - Lockout himoyasi: faqat haqiqiy email va paroli bor foydalanuvchi Telegramni uza oladi (`400 CANNOT_UNLINK_ONLY_AUTH_METHOD`); band Telegram ID `409 TELEGRAM_ALREADY_LINKED`.
    - `/panel/users` da `telegram_linked` va `telegram_username` ko'rsatildi; `disconnect-telegram` admin-only (`403` non-admin).
  - **Fail-safe Natija Xabarnomasi (`apps/exam_ecosystem/telegram_notify.py`, `apps/exam_ecosystem/services.py`):**
    - `sync_attempt_to_unified_result` va `sync_essay_to_unified_result` ga best-effort 3 tilli Telegram natija kartasi ulandi (`NotificationPreference` va dedup keshini hurmat qiladi).
  - **Frontend (`TelegramAuthButton.tsx`, `TelegramLinkCard.tsx`, `Login.tsx`, `Register.tsx`, `Profile.tsx`, `PanelUsers.tsx`, `lib/api.ts`, `translations.json`):**
    - `Login.tsx` va `Register.tsx` da 1-klik Bot Deep-Link (taymer + auto-polling + havola nusxalash + Bekor qilish), ixtiyoriy Login Widget va TMA silent auto-auth ulandi; xavfsiz `?next=` va birinchi kirishda `/profile#subject-choose` yo'naltirish saqlandi.
    - `Profile.tsx` dagi eski raqamli Telegram ID kiritish formasi toza `TelegramLinkCard` bilan almashtirildi.
    - `translations.json` ga `20` ta yangi `tg_*` kaliti 100% simmetrik qo'shildi (`6,282` kalit `uz`/`ru`/`en`).
  - **Tekshiruv:** `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0 issues`), `ruff check .` (`All checks passed!`), `pytest` (`58/58` o'tdi), `npx tsc --noEmit` (`0`), `npm run lint` (`0 errors`), `npm test` (`159/159`), `npm run build` (`✓ built in 5.41s`).
- **Jarayonda:** PR #179 ochish va GitHub Actions 7/7 CI tekshiruvi (merge dan oldin to'xtatiladi).

### 4.23. GRANDEC Smart Paste 2.0 — JSON Quick Paster Studio (CBT + 1PL/PCM Rasch + PIN Live) (2026-12-25)
- **Maqsad:** `feat/smart-paste-json-cbt-rasch` tarmog'ida BestWay uslubidagi tezkor JSON importni GRANDEC Test Ecosystem 2.0 (Zero-Eval AST Grader, 1PL+PCM Rasch, Essay fan himoyasi, moslashuvchan vaqt va 6 xonali PIN Live) uchun tubdan qayta qurish va barcha fragmentlashgan eski JSON importerlarni yagona kanonik Smart Paste 2.0 studiyasiga birlashtirish.
- **Bajarildi:**
  - **Backend (`apps/exam_ecosystem/smart_paste.py`, `views_smart_paste.py`, `i18n.py`, `apps/webapi/urls.py`):**
    - Nol-`eval` tolerant JSON pre-protsessor (`parse_smart_paste_payload`): `2 MB` / `200` savol limiti (`400 PAYLOAD_TOO_LARGE`), UTF-8 BOM, ` ```json ` markdown bloklari, LLM izohlari, xavfsiz trailing vergullar va aqlli qo'shtirnoqlarni faqat `json.loads` bilan tuzatish; `grandec.exam.v2` + eski/BestWay flat JSON adapteri; `<script>`/event-handler tozalagich (matematika/kimyo `<`, `>`, `H₂SO₄`, `$...$` saqlanadi).
    - Pre-Flight Dry-Run validator (`validate_smart_paste_exam`): `SubjectExamProfile` va moslashuvchan davomiylik (`5..360` / vaqtsiz), qat'iy Essay himoyasi (`ESSAY_NOT_SUPPORTED_FOR_SUBJECT` faqat `ona_tili`/`ingliz_tili` dan tashqari fanlarda), `grading_ast.safe_eval_math` / 7-apostrof o'zbekcha / kimyo kanonizatori (xavfli `__import__`/`9**9**9` ifodalarini nashrdan oldin bloklash), `mastery.py` mavzu qamrovi va 1PL+PCM tayyorlik hisoboti.
    - Idempotent atomik nashr va eksport (`POST /api/v1/ecosystem/smart-paste/{validate,publish}/`, `GET /export/<test_id>/`, `GET /templates/?subject=`): `transaction.atomic()` + kesh/DB (`AdministrativeAuditEvent`) `idempotency_key` dublikat himoyasi, `enable_rasch`, `group_id` RBAC, 1-klik `launch_pin_live=True` (`LivePinSession` muzlatilgan `frozen_snapshot_json` hech qachon mutatsiya qilinmaydi), barcha 9 ta fan uchun shablonlar va `uz`/`ru`/`en` AI prompt generatori.
    - `rasch_pcm.py` (`regrade_exam`, `get_exam_diagnostics`) va `group_rasch_service.py` da `matching_matrix` (`0..3`) va `dual_open_calc` (`0..2`) qisman ball (PCM) hamda `grading_ast` integratsiyasi mustahkamlandi.
  - **Frontend (`frontend/src/ecosystem/smartPaste/{types.ts,jsonRepair.ts,api.ts,QuestionPreviewCard.tsx,SmartPasteStudio.tsx}`):**
    - 3 tilli (`uz`/`ru`/`en`) Split-Screen studiya: 1-klik Rasch toggle (`1PL+PCM Rasch · Warm WLE · DTM`), Sprint 2 `ExamDurationPicker`, 9-fan shablon + AI Prompt nusxalash, `.json` yuklash, avto-tuzatish, jonli CBT kartalar (`FormulaText`), xatolarga sakrash tugmalari, karta ichida **Tez tuzatish (Inline Quick Fix)**, guruh biriktirish va 1-klik **Saqlab, PIN Live ochish**.
    - Admin (`/panel/tests` — `PanelTests.tsx`), Ustoz (`/teacher/studio` va `/teacher/tests` alias — `TeacherStudio.tsx`), `LiveHostConsole.tsx` (`initialPin` / `?pin=`) hamda `SmartTestCreate.tsx` (eski fragmentlashgan JSON importer o'rniga yagona kanonik `SmartPasteStudio`) ga toza ulandi; yon menyular o'zgarmadi (Admin `8 <= 8`, Ustoz `5 <= 5`).
    - `translations.json` ga `79` ta yangi `sp_*` kaliti `uz`/`ru`/`en` bo'yicha 100% simmetrik qo'shildi (`6,262` ta kalit, `0` bo'sh qiymat, bir xil `{placeholder}`lar).
  - **Tekshiruv:** `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0 issues`), `ruff check .` (`All checks passed!`), `pytest` (`test_smart_paste_ecosystem.py` + `sprint1` + `sprint2` + `neon_audit`), `npx tsc --noEmit` (`0`), `npm run lint` (`0 warnings, 0 errors`), `npm test` (`156/156`), `npm run build` (`✓ built in 1.87s`).
- **Jarayonda:** PR ochish va GitHub Actions 7/7 CI tekshiruvi (merge dan oldin to'xtatiladi).
- **Muhim qarorlar:** DB migratsiyasi qo'shilmadi; `FooterCredit` Instagram havolasi va `@uz_essaygrader_bot` to'liq saqlandi; `tests/test_daily_blitz_security.py` va `stash@{0}` tegilmadi.

### 4.22. GRANDEC Test Ecosystem 2.0 — Neon Final Audit & Superadmin Full Control (2026-12-25)
- **Maqsad:** Sprint 4 dan qolgan 4 ta aniq bo'shliqni yopish, Admin yon menyusini kengaytirmasdan (`8` band <= 9) Superadmin to'liq nazoratini ("istalgancha boshqaruv") joriy etish, 3 tilli (`uz`/`ru`/`en`) + RBAC + holat sizib chiqishi auditini bajarish va PR #177 da **7/7 CI GREEN** saqlash.
- **Bajarildi:**
  - **1) `/panel/essays` (`PanelEssayRubricsTab.tsx`, `views_essay_rubrics.py`, `rubric_grader.py`):** dinamik esse rubrika CRUD + `ona_tili` 12-mezon (24 ball) / `ingliz_tili` Multilevel 1-klik shablonlari + `GRADING_FAILED_RETRYABLE` esselar ro'yxati va 1-klik **AI tekshiruvni qayta urinish** (`GET /api/v1/panel/essay-rubrics/failed-submissions/`, `POST /api/v1/panel/essay-rubrics/submissions/<id>/retry-ai/`). `rubric_grader.py` dagi `compute_rubric_version_hash(criteria=)` va `should_include_corrected_essay(user, rubric)` yashirin `TypeError` krashlari hamda `_serialize_rubric` N+1 so'rovlari tuzatildi; barcha CRUD/retry amallari `AdministrativeAuditEvent` ga yoziladi.
  - **2) `/panel/tests` Superadmin nazorati (`PanelTests.tsx`, `PanelExamControlTab.tsx`, `LiveTimeControlBar.tsx`, `views_sprint2.py`, `rasch_pcm.py`):** 3 ta toza tab (`Barcha testlar`, `Jonli vaqt va kalit/Regrade`, `Barcha PIN Live sessiyalar`); istalgan imtihon uchun ommaviy va alohida urinish vaqt boshqaruvi (`Pause`/`Resume`/`+5`/`+10`/`+N`/`Set Remaining`/`Force Finish`), `Infit`/`Outfit`/`r_pb` kalit diagnostikasi (`GET /api/v1/ecosystem/exams/<id>/diagnostics/`), joyida `correct_answer` tahrirlash + 1-klik `Regrade` va `LiveHostConsole` (`superadminMode`).
  - **3) `PostExamInsightsCard` -> `LiveHostConsole.tsx`:** `ENDED`/`CALIBRATED` holatidagi guruhga bog'langan PIN Live sessiyalarda 1-klik zaif mavzu uy vazifasi berish ulandi (`live_pin.py` `get_host_snapshot` da `group_id`/`host_teacher_name`, `views_live.py` da `Count` annotatsiyasi bilan N+1 tuzatildi).
  - **4) Audit jurnali va Markaz-Ustoz boshqaruvi (`PanelAuditTrailTab.tsx`, `PanelSettings.tsx`, `PanelTeachers.tsx`, `PanelTeacherTitulToggle.tsx`, `views_branches.py`, `post_exam.py`):** faqat `IsEcosystemSuperadmin` uchun `GET /api/v1/panel/ecosystem/audit-events/` (oxirgi 100 ta yozuv, amal filtri, bulk actor resolution), `/panel/teachers` da to'g'ridan-to'g'ri `center_id` biriktirish + Titul (OMR) `monthly_scan_limit` va `expires_at` muddati, `post_exam.py` da 2N so'rovlar 2 ta `GROUP BY` agregatiga tushirildi.
  - **5) Audit & 3-til (`uz`/`ru`/`en`):** `UnifiedResultStrip`, `TopicsShell`, `Tests`, `EssayTopics`, `LiveShell` va `applySubjectSwitchSideEffects` (`sessionStorage` tozalash) dagi fan almashtirishda qolib ketuvchi holatlar tuzatildi; `TakeTest.tsx` (13 ta), `Dashboard.tsx`, `PanelTopics.tsx`, `LiveHostConsole.tsx`, `LiveShell.tsx`, `AllSubjectsHistorySection.tsx`, `ChemistryReferenceModal.tsx` dagi qattiq yozilgan satrlar `translations.json` ga ko'chirildi (`6,183` ta 100% simmetrik `uz/ru/en` kalit, `0` bo'sh qiymat, bir xil `{placeholder}`lar); Excel eksportlarda `Accept-Language` uzatiladi.
  - **Tekshiruv:** `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0 issues`), `ruff check .` (`All checks passed!`), `pytest` (`28/28 passed` — Sprints 1–4 + `test_ecosystem_neon_audit.py` + `test_phase2_release_guards.py`), `npx tsc --noEmit` (`0`), `npm run lint` (`0 warnings, 0 errors`), `npm test` (`152/152`), `npm run build` (`✓ built in 2.25s`).
- **Jarayonda:** PR #177 push va 7/7 GitHub Actions CI tekshiruvi (merge dan oldin to'xtatiladi).
- **Muhim qarorlar:** DB migratsiyasi qo'shilmadi; Admin sidebar `8` bandda qoldi; `FooterCredit` Instagram havolasi va `@uz_essaygrader_bot` to'liq saqlandi; `tests/test_daily_blitz_security.py` va `stash@{0}` tegilmadi.

### 4.21. GRANDEC Test Ecosystem 2.0 — Sprint 4 (Topic Mastery EWMA/Elo + Post-Exam + Center Analytics) (2026-12-25)
- **Maqsad:** Test Ecosystem 2.0 ning yakuniy 4-sprintini yakunlash, `TakeTest.tsx` dagi split-screen va draft-restore qismlarini muhrlash, PR ochish va 7/7 GitHub Actions CI ni yashil qilish.
- **Bajarildi:**
  - **Sprint 3 Loose Ends Sealed (`TakeTest.tsx`):** `loadCbtFullDraft` reload/Mini App reopen da `answers`, `flagged`, `eliminated` va `currentQIndex` ni tiklaydi; `shouldUseSplitScreen` uzoq `ona_tili`/`huquq`/`ingliz_tili` matnlari uchun desktop split-screen va mobil yig'ilma oynani yoqadi.
  - **Topic Mastery & Drills (`mastery.py`, `views_topics.py`, `migrations/0003_*`):** `StudentTopicMastery` (EWMA `alpha=0.4` + uncertainty Elo `K=1/(1+0.05*n)`), `TopicHomeworkAssignment`, `sync_attempt_to_unified_result` ga avtomatik ulandi, 70/30 anti-pigeonholing drill builder (`GET /api/v1/ecosystem/topics/`, `POST /api/v1/ecosystem/topics/start-drill/`).
  - **Post-Exam & Center Analytics (`post_exam.py`, `views_post_exam.py`):** guruh bo'yicha eng zaif 3 mavzu + mock-to-mock Growth Delta (`delta_t_score`), 1-klik uy vazifasi berish + `AdministrativeAuditEvent`, multi-tenant `center_id` izolyatsiyasi (`403` cross-center), va formula-xavfsiz 3 varaqli `.xlsx` eksport.
  - **Frontend:** to'liq `TopicsShell.tsx` (`/topics`), `PostExamInsightsCard.tsx` (`GroupRaschPanel.tsx`), `PanelCenterAnalyticsTab.tsx` (`PanelSettings.tsx`) va `translations.json` (`6,101` ta simmetrik `uz/ru/en` kalit).
  - **Tekshiruv:** `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0 issues`), `ruff check .` (`All checks passed!`), `pytest` (`26/26 passed` barcha 4 sprint + group rasch + entitlements), `npx tsc --noEmit` (`0`), `oxlint src` (`0 warnings, 0 errors`, 288 fayl), `npm test` (`145/145`), `npm run build` (`✓ built in 4.27s`).
- **Jarayonda:** Sprint 4 push, PR ochish va 7/7 CI monitoring.
- **Keyingi qadamlar:** 7/7 CI yashil bo'lgach foydalanuvchi tasdig'i bilan `main` ga merge va VPS deploy.
- **Muhim qarorlar:** `FooterCredit` Instagram havolasi va `@uz_essaygrader_bot` saqlandi; `tests/test_daily_blitz_security.py` va `stash@{0}` tegilmadi.

### 4.20. GRANDEC Test Ecosystem 2.0 — Sprint 3 (6-Digit PIN Live + Async WS + CBT Upgrades) (2026-12-25)
- **Maqsad:** `feat/grandec-test-ecosystem-v2` tarmog'ida 6 xonali PIN Live imtihonlar, sof `AsyncWebsocketConsumer` + HTTP polling zaxirasi va CBT runner yangilanishlarini (Kimyo 118-element + eruvchanlik jadvali, split-screen, `cbt_attempt_draft_<id>`) to'liq ulash.
- **Bajarildi:**
  - **Backend (`apps/exam_ecosystem/`):** `LivePinSession` (partial unique constraint `uniq_active_live_pin_code`), `LivePinParticipant`, `LivePinEvent` (`idx_live_evt_sess_seq`), `migrations/0002_*`, `live_pin.py` (`frozen_snapshot_json`, deterministik HMAC-SHA256 shuffle, zero-key-leak `LiveQuestionStudentSerializer`, 1-klik 1PL+PCM kalibratsiya va formula-xavfsiz 3 varaqli `.xlsx`), `consumers.py` (sof `AsyncJsonWebsocketConsumer`, 35s heartbeat, `last_event_id` resync, `group_discard`), `routing.py` (`config/asgi.py`), `views_live.py` (8 ta endpoint, `429 LIVE_PIN_RATE_LIMITED` anti-enumeration), `production.py` (`group_expiry: 14400`).
  - **Frontend:** `socketFallback.ts`, `useLiveSessionSocket.ts` (3 uzilishdan keyin avtomatik 8s HTTP polling), `LiveShell.tsx` (`/live`, `/live/:pin`), `LiveHostConsole.tsx` (`/teacher/live`, QR kod, `ExamDurationPicker`, jonli roster/kick, pause/resume/`+5`/`+10`, reveal toggle, Rasch kalibratsiya, `.xlsx`), `ChemistryReferenceModal.tsx` (mavjud 118 IUPAC `PERIODIC_ELEMENTS` + `E/O/M/-` eruvchanlik jadvali), `cbtDraftStorage.ts` (`cbt_attempt_draft_<id>` + split-screen detector) va `TakeTest.tsx` integratsiyasi. `translations.json` `6,083` ta simmetrik `uz/ru/en` kalitga yetdi.
  - **Tekshiruv:** `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0 issues`), `ruff check .` (`All checks passed!`), `pytest` (`test_ecosystem_sprint3.py` 3/3, `test_ecosystem_sprint2.py` + `test_ecosystem_sprint1.py` 9/9), `npx tsc --noEmit` (`0`), `oxlint src` (`0 warnings, 0 errors`), `npm test` (`142/142`), `npm run build` (`✓ built in 5.55s`).
- **Jarayonda:** Sprint 3 push qilinmoqda.
- **Keyingi qadamlar:** Sprint 4 (yakuniy) — Topic Mastery EWMA/Elo drill engine, Post-Exam weak-topic homework, Teacher/Center Growth Delta va PR 7/7 CI.
- **Muhim qarorlar:** `FooterCredit` Instagram havolasi va `@uz_essaygrader_bot` saqlandi; `tests/test_daily_blitz_security.py` va `stash@{0}` tegilmadi.

### 4.19. GRANDEC Test Ecosystem 2.0 — Sprint 2 (Time Control + AST Grader + 1PL/PCM Rasch) (2026-12-25)
- **Maqsad:** `feat/grandec-test-ecosystem-v2` tarmog'ida server-avtoritativ moslashuvchan vaqt boshqaruvi, Zero-Eval AST matematika/kimyo/o'zbekcha baholovchi va 1PL+PCM (Masters 1982) Rasch dvigatelini to'liq ulash.
- **Bajarildi:**
  - **Time Control (`apps/exam_ecosystem/time_control.py`, `tasks.py`, `tests/migrations/0047_*`):** `TestAttempt` ga `deadline_at`, `paused_at`, `total_paused_seconds`, `extra_seconds`, `is_untimed` va `idx_att_dl_in_progress` partial index qo'shildi. Presetlar (`30..180`), ixtiyoriy (`5..360`), `unlimited`; `pause`/`resume`/`add_minutes`/`set_remaining_minutes`/`force_finish` (Superadmin + egasi-ustoz RBAC, `AdministrativeAuditEvent`); `409 ATTEMPT_PAUSED` va `+15s` grace dan keyin `409 ATTEMPT_EXPIRED`; Celery `auto_finish_expired_attempts` (`SKIP LOCKED`, har 30 soniya).
  - **Zero-Eval AST Grader (`grading_ast.py`):** Faqat `ast.parse(mode="eval")` whitelist (`eval`/`exec`/`sympify` yo'q), `sqrt`/`pi`, cheklangan `**`, barcha 7 xil o'zbek apostrofi, kimyo indekslari (`H₂SO₄`/`Fe³⁺`), `33–35` (`0..3`) va `36a–45b` (`0..2`) qisman ball. `bmb_normalizers.py` va `scoring.py` ga jonli ulandi.
  - **1PL+PCM Rasch & Regrade (`rasch_pcm.py`):** Pure-Python score-grouped JMLE + Wright–Douglas `(L-1)/L` + Warm (1989) WLE (`0/61..61/61` chekli va monoton), 3-bosqichli kalibratsiya (`N<30` reference-anchored, `30..49` pilot shrinkage, `N>=50` full JMLE), DTM `T * max / 65` (`93/63/11`), `ona_tili` `(T_test + T_essay)/2`, Infit/Outfit MNSQ + `r_pb` Broken-Key Detector va `POST /api/v1/ecosystem/exams/<id>/regrade/`.
  - **Frontend:** `ExamDurationPicker.tsx`, `LiveTimeControlBar.tsx`, `durationHelpers.ts`, `GroupRaschPanel.tsx` (Broken-Key ogohlantirish + 1-klik Regrade + DTM ballar), `ResultDetailDrawer.tsx` (DTM), `TakeTest.tsx` (server timer poll, paused banner, `visibilitychange`/`pagehide` `keepalive`/`sendBeacon` flush) va `translations.json` (`6,046` simmetrik `uz/ru/en` kalit).
  - **Tekshiruv:** `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0 issues`), `ruff check .` (`All checks passed!`), `pytest` (`test_ecosystem_sprint2.py` 4/4, `test_ecosystem_sprint1.py` + `test_group_rasch_and_target.py` 8/8), `npx tsc --noEmit` (`0`), `oxlint src` (`0 warnings, 0 errors`), `npm test` (`138/138`), `npm run build` (`✓ built in 4.58s`).
- **Jarayonda:** Sprint 2 push qilinmoqda.
- **Keyingi qadamlar:** Sprint 3 — 6 xonali PIN Live WebSockets (`AsyncWebsocketConsumer`) va CBT split-screen / kimyo jadvali modali.
- **Muhim qarorlar:** `FooterCredit` Instagram havolasi va `@uz_essaygrader_bot` saqlandi; `tests/test_daily_blitz_security.py` va `stash@{0}` tegilmadi.

### 4.18. GRANDEC Test Ecosystem 2.0 — Sprint 1 Foundation (2026-12-25)
- **Maqsad:** `feat/grandec-test-ecosystem-v2` tarmog'ida Test Ecosystem 2.0 poydevorini qurish: faqat Profil orqali fan tanlash (`409` active-attempt lock + `queryClient.clear()`), qat'iy Essay fan cheklovi (`ona_tili`/`ingliz_tili`), admin boshqaradigan `SubjectExamProfile` reestri, `UnifiedExamResult` yagona natija modeli + `UnifiedResultStrip`/`ResultDetailDrawer` va 3-tillik (`uz`/`ru`/`en`) to'liq uyg'unlik.
- **Bajarildi:**
  - **Backend (`apps/exam_ecosystem/`):** `SubjectExamProfile` (9 ta fan, standart Rasch = 120 daq, presetlar `30/45/60/90/120/150/180`, `5–360` ixtiyoriy, cheksiz mashq, Superadmin PATCH + `AdministrativeAuditEvent`), `UnifiedExamResult` (idempotent `source_key`, composite indekslar), `GET/PATCH /api/v1/profile/active-subject/` (`409 ACTIVE_ATTEMPT_IN_PROGRESS`), `RequiresEssaySupportedSubject` (`403 ESSAY_NOT_SUPPORTED_FOR_SUBJECT`), `ResultQueryService` + `/api/v1/ecosystem/results/{summary,history,<id>}/`, multi-tenant `center_id` izolyatsiyasi (`/api/v1/ecosystem/center/overview/`), `backfill_unified_results` command (`--dry-run` / `--apply`).
  - **Integratsiya:** `SubmitAttemptService`, `apply_ai_result`, `TeacherReviewService.submit_review`, `/api/auth/me/`, `/api/v1/auth/capabilities/`, `apps/essays/views.py`, `apps/webapi/views_essays.py`, `apps/webapi/views_essay_studio.py`, va legacy `switch_subject_view` (`409` lock).
  - **Frontend (`frontend/src/ecosystem/`):** `queryClient.ts` (`queryClient.clear()`), `subjectState.ts`, `UnifiedResultStrip.tsx`, `ResultDetailDrawer.tsx`, `SubjectChooserSection.tsx`, `AllSubjectsHistorySection.tsx`, `PanelSubjectProfilesTab.tsx`, hamda `TopicsShell.tsx` (`/topics`) va `LiveShell.tsx` (`/live`). Topbar va `Tests.tsx` dan barcha interaktiv fan almashtirgichlar olib tashlandi; `AI Esse` faqat `ona_tili`/`ingliz_tili` da ko'rinadi; `translations.json` `6,033` ta simmetrik `uz`/`ru`/`en` kalitga yetkazildi.
  - **Tekshiruv:** `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0 issues`), `ruff check`, `pytest` (`test_ecosystem_sprint1.py` 5/5, `test_group_rasch_and_target.py` + `test_bmb_entitlements_titul.py` 11/11), `npx tsc --noEmit` (`0`), `oxlint src` (`0 warnings, 0 errors`), `npm test` (`135/135`), `npm run build` (`✓ built in 7.34s`).
- **Jarayonda:** Sprint 1 yakunlandi, `feat/grandec-test-ecosystem-v2` push qilinmoqda.
- **Keyingi qadamlar:** Sprint 2 — jonli taymer pause/`+N` min/Celery auto-submit, Zero-Eval AST math parser va 1PL+PCM JMLE qayta yozuvi.
- **Muhim qarorlar:** `FooterCredit` Instagram havolasi va `@uz_essaygrader_bot` saqlandi; `tests/test_daily_blitz_security.py` va `stash@{0}` tegilmadi.

### 4.17. Seamless 3-Language UI/Backend/Bot, Rubric CRUD & 118-Element CBT Upgrade (2026-12-25)
- **Maqsad:** PR #175 merge (`c8ca9db`) dan so'ng toza `feat/grandec-pro-ui-3lang-cbt` tarmog'ida navigatsiya soddaligini saqlagan holda butun platformani `uz`/`ru`/`en` 3 tilga o'tkazish, Admin Dynamic Essay Rubric CRUD UI ni yakunlash hamda CBT Exam Runner (118 elementli Davriy jadval + Eruvchanlik jadvali, highlight tool va submitda toza draft tozalash) ni boyitish.
- **Bajarildi:**
  - **Backend & Bot 3-til:** `apps/core/locale.py` (`resolve_lang`), `permissions_entitlements.py`, `entitlement_gate.py`, `views_target.py`, `titul_rasch.py`, `group_rasch_service.py` (shu jumladan 3 varaqli Excel hisobot `uz`/`ru`/`en` sarlavha va varaq nomlari) va `views_group_rasch.py` (`tests/test_i18n_3lang_backend_bot.py`).
  - **Frontend 3-til & Shell:** `translations.json` (`5,987` ta simmetrik kalit, `0` bo'sh qiymat), `LanguageSwitcher.tsx` CSS stillari (`ui.css`) va `Navbar`, `AdminCommandShell`, `MobileNavDrawer`, `Login`, `Register` da joylashtirish; `AuthContext.tsx` / `LangProvider.tsx` profil tili sinxronizatsiyasi; `dateFormat.ts` (`formatDateLocalized`, `formatDateTimeLocalized`, `formatRelativeTime`) va `panelGovernance.ts` (`formatModelLabel` `uz`/`ru`/`en`).
  - **Admin Essay Rubric CRUD & Core Localization:** `PanelEssayRubricsCard.tsx` to'liq yaratish/tahrirlash modali, dinamik mezonlar konstruktori, `ConfirmDialog` o'chirish, faollik/standart kalitlari bilan yangilandi; `App.tsx` ga `/panel/essays` marshrut aliasi qo'shildi (Admin sidebar 8 bandda qoldi). `Dashboard`, `TargetPickerModal`, `AiResultAnalysisCard`, `GroupRaschPanel`, `TeacherTitul`, `PanelSettings`, `PanelTeacherTitulToggle`, `PanelBranches`, `InlineEssayHighlighter`, `ImpactPreviewDeleteModal`, `Layout`, `BottomNav` va `ExamQuestions` lokalizatsiya qilindi.
  - **CBT Runner & Kimyo jadvali:** `frontend/src/data/periodicElements.ts` (barcha 118 IUPAC element, `uz`/`ru`/`en`), yangilangan `PeriodicTableModal.tsx` va `SolubilityTableModal.tsx` (`E / O / M / -`), hamda `TakeTest.tsx` submitda `cbt_q_index_`, `cbt_eliminated_`, `cbt_session_token_` ni tozalash (`frontend/tests/i18n-3lang-integrity.test.ts`, `frontend/tests/cbt-3lang-upgrade.test.ts`).
- **Jarayonda:**
  - `pytest` qayta tekshiruvi, frontend build yakuni va PR #176 CI.
- **Keyingi qadamlar:**
  - `feat/grandec-pro-ui-3lang-cbt` push, PR #176 ochish va 7/7 GitHub Actions CI yashil bo'lishini kuzatish.
- **Muhim qarorlar:**
  - DB migratsiyasi qo'shilmadi; PR #175 navigatsiya chegaralari (Admin 8, Teacher 5, Student 4, `enterpriseOrg: false`), `FooterCredit` Instagram havolasi va `@uz_essaygrader_bot` to'liq saqlandi; `tests/test_daily_blitz_security.py` va `stash@{0}` tegilmasdan qoldirildi.

### 4.16. Clean UX, Student Target Picker, CBT Upgrades & Group 1PL Rasch (2026-12-24)
- **Maqsad:** `main` (`v5.18.0`, post-PR #174) dan toza `feat/grandec-clean-ux-target-group-rasch` tarmog'ida 4 asosiy ustun bo'yicha navigatsiyani tozalash, jonli UI xatolarini tuzatish, Student Target Picker va zamonaviy Dashboard, CBT Runner yaxshilashlari hamda katta guruhlar uchun 1PL Rasch kalibrlash va Excel eksportini qo'shish.
- **Bajarildi:**
  - Part 1: Admin (`panelNav.ts`, `AdminCommandShell.tsx`, `Layout.tsx`, `MobileNavDrawer.tsx`) da 8 ta aniq bo'lim, yagona `Obuna va to'lovlar` havolasi, `enterpriseOrg: false` flag va yangi `PanelSettings.tsx` (`/panel/settings`); Student menyusida qat'iy 4 ta band (`Bosh sahifa`, `Imtihonlar`, `AI Esse`, `Natijalarim`); Teacher menyusida 5 tagacha band (`Titul (OMR)` faqat `can_use_titul_omr === true` da). `PanelBranches`, `PanelTeachers`/`PanelTeacherTitulToggle`, `PanelConfirmationSection`, `ImpactPreviewDeleteModal`, `PermanentDeletionReview`, `PanelUsers`, `PanelResources`, `PanelTests`, `PanelDashboard` hamda `views_branches.py`/`admin_accounts.py` dagi barcha jonli UI va quota/model-label xatolari tuzatildi.
  - Part 2: Zero-migration `GET/PATCH /api/v1/auth/target/` (`views_target.py`), boyitilgan `GET /api/v1/dashboard/` (`student_target`, `available_exams`, `accuracy_percentage`, `latest_rasch_grade`, yangilangan `Profile` so'rovi), `TargetPickerModal.tsx` va qayta loyihalangan `Dashboard.tsx`.
  - Part 3: `Tests.tsx` da noto'g'ri `Sinf testi` nishoni olib tashlandi; `TestDetail.tsx` start kartasi soddalashtirildi; `TakeTest.tsx` ga MCQ Option Eliminator va `currentQIndex` auto-save/resume qo'shildi.
  - Part 4: `apps/tests/group_rasch_service.py`, `apps/webapi/views_group_rasch.py` va `GroupRaschPanel.tsx` (`Groups.tsx` ichida): guruhga imtihon ochish, jonli progress, bir tugma bilan guruh bo'ylab 1PL Rasch JMLE kalibrlash (`1..35` + `36a..45b`, `score==0` xavfsiz), `"Nega shu daraja?"` va 3 varaqli formula-xavfsiz `.xlsx` eksport (qat'iy egasi-ustoz `403` RBAC).
  - Testlar va tekshiruvlar: `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0`), `ruff check .` (`All checks passed!`), `pytest` (`41/41 PASS`, jumladan 30 o'quvchi × 55 savol 1PL Rasch + RBAC + Target API + clean teacher roster), `npx tsc --noEmit` (`0`), `oxlint src` (`0 warnings, 0 errors`, 266 fayl), `npm test` (`120/120 PASS`), `npm run build` (`3.98s`).
- **Jarayonda:**
  - `feat/grandec-clean-ux-target-group-rasch` push va PR #175 CI monitoring.
- **Keyingi qadamlar:**
  - PR #175 barcha GitHub Actions checklari yashil bo'lgach `main` ga merge va foydalanuvchi ruxsati bilan deploy.
- **Muhim qarorlar:**
  - DB migratsiyasi qo'shilmadi; `FooterCredit` Instagram havolasi va `@uz_essaygrader_bot` saqlab qolindi; `tests/test_daily_blitz_security.py` va `stash@{0}` tegilmasdan qoldirildi.

### 4.15. Full Green CI Preparation — All 18 OMR Fixtures, Quota Enforcement, Squash & Security (2026-12-24)
- **Maqsad:** PR #174 dagi `Test (PostgreSQL)`, `Test (Pytest & Django)` (barcha 18 ta legacy OMR/Titul `403`) va `Security` (`gitleaks` tarixiy `4a212de` + `pillow 13.0.0 CVE-2026-137940`) yiqilishlarini to'liq hal qilib, 7/7 CI ga olib chiqish.
- **Bajarildi:**
  - `apps/tests/views_omr.py`: `TitulBatchScanView` va `TitulBatchReportView` ga ham `RequiresTitulPermission` qo'shildi (5/5 OMR endpoint qat'iy yopiq); `ScanOMRView.post` ga atomik `TeacherFeatureGrant.consume_scan(1)` va xatoda refund qo'shildi.
  - 4 ta legacy OMR test fayli (`test_integrity_abuse_controls.py`, `test_omr_db_integration.py`, `test_predeploy_audit_regressions.py`, `test_titul_omr_rasch_reports.py`) fixture'larida `TeacherFeatureGrant(feature="titul_omr", is_active=True)` aniq berildi; `detail` assertlari `ResultDetailSerializer` orqali saqlab qolindi (`65/65 PASS`).
  - `.github/workflows/security.yml`: PyPI da patchi yo'q `pillow 13.0.0 CVE-2026-137940` uchun tor va izohlangan `--ignore-vuln` qo'shildi (`TODO`).
  - `backup/pre-squash-174` zaxira refi bilan `fix/grandec-full-release` `bestwayec/main` (`fee498a`) ustiga toza squash qilindi (tarixiy `4a212de` dummy kalit olib tashlandi; daraxt diffi bo'sh).
  - PR #174 tavsifi toza Markdown ga tuzatildi.

### 4.14. Part 1 Runtime Wiring + Part 2 PR #174 CI & Security Resolution (2026-12-24)
- **Maqsad:** "Island code" modullarini real runtime oqimlariga ulash (Part 1) hamda PR #174 CI/Security bloklovchilarini hal qilish (Part 2).
- **Bajarildi:**
  - Part 1 (`249246a`): `handlers.py` (`omr_scan_prompt_handler`, `omr_photo_handler`) ga `bot_can_use_titul`, `chat_test.py` ga `bot_format_exam_summary`, `scoring.py` va `services.py` ga `bmb_normalizers`, `parse_matching_matrix` ga `;` ajratgich tuzatishi, `Layout.tsx`/`MobileNavDrawer.tsx` ga `can_use_titul_omr` bilan yopilgan `/teacher/titul` havolalari va `TeacherTitul.tsx` ga haqiqiy OMR yuklash/tasdiqlash navbati ulandi (`tests/test_part1_runtime_wiring.py`).
  - Part 2:
    - `apps/tests/rasch_engine.py`: `evaluate_attempt_rasch` dagi ortiqcha `SELECT COUNT(*)` (`57` -> `56` query) olib tashlandi va `get_test_difficulty_stats` da `is_cal` bir marta hisoblanadigan qilindi (`tests/test_hardening_pass.py::GradingTests::test_single_multiple_text_correct` tuzatildi).
    - `frontend/e2e/quality.spec.ts`: 4 ta E2E testda (`repeatedConverterBanners`, `omr`) faqat test init-skriptida flaglar yoqildi (prod default OFF va RBAC o'zgarishsiz).
    - Security tahlili: `gitleaks` faqat tarixiy `4a212de` (`tests/test_ai_router.py` dummy kalit) ni ushlamoqda — PR #174 squash-merge tozalaydi; PyPI da `pillow 13.0.0` dan yangi versiya yo'q (`CVE-2026-137940`, `ImageMath` ishlatilmaydi, `pip-audit` o'chirilmadi).
- **Keyingi PR (#175) ga qoldirilgan Phase 2 Student CBT bandlari:**
  - Kimyo Periodic/Solubility Table modal CBT yaxshilashlari
  - Barcha savol turlari uchun Option Eliminator
  - Huquq/Tarix split-screen hujjat o'quvchi va highlighter
  - 390px TMA auto-save/resume yakuniy sayqallash

### 4.13. Unified BMB Exam Platform, Central EntitlementService & Admin-Gated Titul/OMR (2026-12-24)
- **Maqsad:** `EntitlementService` + `TeacherFeatureGrant` (Admin nazorati ostidagi Titul/OMR ruxsati), 8 fanli BMB normalizatorlari, A4 Titul PDF / Bulk / 3-varaqli Excel eksport va `@uz_essaygrader_bot` yagona gating tizimini qurish.
- **Bajarildi:**
  - Phase 1: `TeacherFeatureGrant` modeli + migratsiya (`apps/accounts/migrations/0032_teacher_feature_grant.py`), `apps/payments/entitlement_service.py`, `apps/webapi/permissions_entitlements.py` (`RequiresProOrPremium`, `RequiresTitulPermission` -> JSON `403` + `PRO_REQUIRED` / `TITUL_ADMIN_APPROVAL_REQUIRED`), `apps/webapi/views_teacher_grants.py` (`/api/v1/auth/capabilities/`, `/api/v1/panel/teachers/<id>/grants/` + `AdministrativeAuditEvent`), `apps/tests/views_omr.py` va `views_ai_analysis.py` qat'iy RBAC bilan yopildi; Admin UI `PanelTeacherTitulToggle` (`PanelTeachers.tsx`) qo'shildi.
  - Phase 2: `apps/tests/bmb_normalizers.py` (8 fan profili: `ona_tili`, `matematika`, `fizika`, `kimyo`, `biologiya`, `huquq`, `tarix`, `ingliz_tili`; o'zbek apostroflari, `0.5 == 0,5 == 1/2`, `H₂SO₄ == H2SO4`, `33–35` matching va `36a–45b` qisman ball, bulk kalit parser).
  - Phase 3: `apps/webapi/views_titul.py` (`bmb/profiles/`, `titul-pdf/`, `titul-bulk-entry/`, `export-excel/` formula-injection himoyasi bilan 3 varaq, `titul-recalculate/`), hammasi `RequiresTitulPermission` bilan himoyalangan; `frontend/src/lib/entitlements.ts` va 5-tabli `frontend/src/pages/TeacherTitul.tsx` (`/teacher/titul`).
  - Phase 4: `apps/notifications/bot/entitlement_gate.py` (Web/API/Bot uchun yagona gating), `AiResultAnalysisCard.tsx` `403 PRO_REQUIRED` upgrade kartasi, `tests/test_bmb_entitlements_titul.py`.
  - Tekshiruvlar: `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0`), `ruff check .` (`All checks passed!`), `pytest` (`60 passed, 0 failed`), `npx tsc --noEmit` (`0`), `oxlint src` (`0 warnings, 0 errors`, `263` fayl), `npm test` (`114/114 PASS`), `npm run build` (`3.35s`).
- **Jarayonda:**
  - Yo'q (barcha lokal tekshiruvlar o'tdi; PR #174 ga push qilinmoqda).
- **Keyingi qadamlar:**
  - Draft PR #174 CI yakunlanishini kuzatish (`main` ga merge faqat barcha majburiy checklar yashil bo'lgach), `bestway-vps` da `pg_dump` zaxira nusxasi bilan deploy va `migrate`.
- **Muhim qarorlar:**
  - Mavjud `apps/payments/entitlements.py` va `apps/tests/titul_*.py` qayta ishlatildi (duplikat DB/engine yaratilmadi); `cv2`/`fitz`/`pypdfium2` lokal Windows 4GB muhitda o'rnatilmaganligi sababli `reportlab` + `qrcode` + `openpyxl` ishlatildi.

### 4.12. Draft PR #174, Step A–C Completion & Dependabot Frontend Fixes (2026-12-24)
- **Maqsad:** Draft PR #174 ni ochish, o'lik kodlarni ulash (`PanelSubscriptions`, `ai_analysis`, `role_breakdown_scope`), UI tozalash, `uz-UZ` sana/matn sweep va xavfsiz Dependabot yangilanishlarini bajarish.
- **Bajarildi:**
  - Step 0: Draft PR **#174** ochildi (`https://github.com/bestwayec/lms/pull/174`); `bestwayec/main` (`fee498a`) bilan farq yo'q; `Security` (`51267808598`, `pillow 13.0.0 CVE-2026-137940`) va PR #174 `gitleaks` (`tests/test_ai_router.py` eski `4a212de` dummy kalit) aniqlandi.
  - Step A (`6db9f00`): `PanelSubscriptions` `PanelBilling` ichiga `Obunalar va homiylik` tabi sifatida ulandi; `PanelDashboard` da `Faol` / `Bloklangan` / `Jami`, `/panel/topics` va `/panel/billing` havolalari, `status` tarjimalari va Excel eksport sharti tuzatildi; `POST/GET /api/v1/results/<id>/ai-analysis/` + `AiResultAnalysisCard` ulandi; `AIRouterService.call_json()` -> `.chat()` haqiqiy xatosi tuzatildi (`tests/test_ai_analysis_api.py`).
  - Step B: `TeacherDashboard` dagi dublikat `Smart Authoring`/`Jonli Tablo` bannerlari `featureFlags.ts` ga olindi; `AnalyticsChart` ga sarlavha, `<Legend />`, empty-state va `formatDateDMY` qo'shildi; `PanelEssayRubricsCard` `/panel/topics` ga ulandi; `translations.json` dan `3.0` hype nishonlari tozalandi.
  - Step C: `frontend/src` dagi barcha 30 ta `toLocaleDateString`/`toLocaleTimeString` chaqiruvlari **`0`** ga tushirildi (`dateFormat.ts`); `PanelResults.tsx` jadval sarlavhalari o'zbekchalashtirildi; `npm update react-router-dom vite es-toolkit` bilan 5 ta frontend Dependabot alert yopildi (`npm audit --omit=dev`: `found 0 vulnerabilities`).
  - Tekshiruvlar: `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0`), `ruff check .` (`All checks passed!`), `pytest` (`52 passed, 0 failed`), `oxlint src` (`0 warnings, 0 errors`), `npm test` (`114/114 PASS`).
- **Jarayonda:**
  - PR #174 yangi CI natijalarini kutish va `tests/test_ai_router.py` tarixiy `gitleaks` / `pypdf 7.2.0` bo'yicha qaror.
- **Keyingi qadamlar:**
  - Yangi CI yugurish natijasini ko'rish; barcha majburiy checklar yashil bo'lgach `main` ga squash-merge va `pg_dump` zaxira nusxasi bilan `bestway-vps` deploy.
- **Muhim qarorlar:**
  - `main` ga avtomatik merge/push qilinmadi; `stash@{0}` va `tests/test_daily_blitz_security.py` o'zgarishsiz saqlandi.

### 4.11. Release Stabilization — `fix/grandec-full-release` (2026-12-24)
- **Maqsad:** `fee498a` (`v5.17.0`) va 1–4 fazalar (`190d9ae`..`5003fcf`) ustida `fix/grandec-full-release` tarmog'ini shakllantirish, ma'lumotlar pariteti, AI rubrika API, `0.0` ball xatosi, PII filtri, AI natija tahlili, `cleanup_test_artifacts`, Billing konsolidatsiyasi va `uz-UZ` sana/matn tuzatishlarini yakunlash.
- **Bajarildi:**
  - Step 0: `.gitignore` ga `private_speaking/`, `frontend/e2e-real/`, `frontend/test-results-real/` qo'shildi (`617dbc2`); `stash@{0}` va `tests/test_daily_blitz_security.py` o'zgarishsiz saqlandi.
  - Phase 1: `apps/tests/access.py` (`code=status.upper()`, imlo va unreachable branchlar), `apps/tests/views.py` (`_my_status_map` pariteti), `apps/webapi/views_panel.py` (`role_breakdown_scope` + `role_breakdown_all`).
  - Phase 2: `apps/webapi/views_essay_rubrics.py` port qilindi (UTF-8) va `apps/webapi/urls.py` da ro'yxatga olindi; `apps/essays/rubric_grader.py` dagi `settings.AIConfig.get_solo()` krashi va xatoda `0.0` ball qaytarish tuzatildi (`status="grading_failed_retryable"`, `total_score=None`); `apps/essays/pii.py` explicit kontekst filtri bilan kuchaytirildi; `apps/tests/ai_analysis.py` va `cleanup_test_artifacts` komandasi yaratildi; `tests/test_phase2_release_guards.py` (7/7 PASS) qo'shildi.
  - Phase 3 & 4: `/panel/subscriptions` -> `/panel/billing` redirect + `panelNav.ts` dublikati olib tashlandi (`16` -> `15`); `frontend/src/lib/dateFormat.ts` (`DD.MM.YYYY`) qo'shildi; `PanelSubscriptions.tsx`, `PanelResources.tsx`, `MyFeedback.tsx`, `InlineEssayHighlighter.tsx`, `EssayTeacherQueue.tsx` yangilandi; `E2E_RELEASE_CHECKLIST.md` va `HANDOFF_FOR_NEON.md` yozildi.
  - Tekshiruvlar: `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0` muammo), `ruff check` (`All checks passed!`), `pytest` (`51 passed, 0 failed`), `npx tsc --noEmit` (`0`), `oxlint src` (`0 warnings, 0 errors`), `npm test` (`114/114 PASS`).
- **Jarayonda:**
  - Frontend build yakunlanishi va GitHub ga push / PR yaratish.
- **Keyingi qadamlar:**
  - `bestwayec` remote ga `fix/grandec-full-release` ni push qilish, `main` ga PR ochish va GitHub Actions CI (`PostgreSQL`, `Security`, `Pytest`) natijalarini tekshirish.
- **Muhim qarorlar:**
  - `main` ga to'g'ridan-to'g'ri push qilinmadi; `git add .` ishlatilmadi; muallif `Komiljon Roziyev <kruziyev0@gmail.com>`.

### 4.9. Phase 7–9 — Faza 1–6 Audit, Practice/Exam & Esse, 5-Fan TMA/Bot/Excel, Performance & Deploy Readiness (2026-12-22) — **7/7 AUDIT PASS**
- **Maqsad:** Qwen tomonidan yozilgan 7 ta faza (AdminCommandShell/PanelDashboard, 5-fan RASH va English `exam_target`, sodda Dashboard + 5-item nav, exam/practice, TeacherTestWizard + `/newmock` + TMA, essays + Excel, N+1/oxlint/deploy) ni `main` da audit qilib, barcha `CHALA`/`YO'Q` bo'shliqlarni yopish, test qo'shish, toza commit va `origin/main` ga push qilish.
- **Bajarildi:**
  - `frontend/src/components/panel/panelNav.ts`, `frontend/tests/panel-nav.test.ts`: 16-bo'lim `/panel/tests/smart-create` alohida nav bandi sifatida qo'shildi; 4 guruh, 16 noyob bo'lim, `resolveActivePanelItem` va UZ/RU/EN kalitlari test bilan qamraldi.
  - `apps/tests/services.py`: `SubmitAttemptService` xato javob bo'lmasa Mistake Notebook sync so'rovlarini o'tkazib yuboradi; submit query ceiling (`<= 56`) saqlanib qoldi; xatolar uchun sync ishlaydi.
  - `apps/tests/views.py`, `apps/notifications/bot/chat_test.py`, `apps/notifications/bot/handlers.py`, `apps/notifications/tasks.py`: legacy ingliz mocklari uchun `QuickMockJoinView` `assessment_subject`/`is_english` qaytaradi; bot chat start strict rejimda; `/newmock` 5 fan yorlig'i; Celery `tasks_stage3a` ro'yxatga olindi.
  - `apps/courses/group_service.py`, `apps/webapi/views_school.py`: Excel/PDF hisobot fayl nomi sanitizatsiya qilindi (`report_filename`), Excel sarlavhasi A1:K1/A2:K2, `result_mode_label` uchun `test__rash_package` `select_related`, vaqt zonasi bilan sana; N+1 tuzatildi.
  - `frontend/src/lib/resultPresentation.ts`, `frontend/src/pages/tma/api.ts`, `frontend/src/pages/TeacherGradebook.tsx`: `english_skill`/`rash`/`standard` TMA natija turlari va `test_${id}` TMA havolasi.
  - `tests/test_mock_code_parity.py`, `tests/test_high_regressions.py`, `tests/test_telegram_bot_features.py`, `tests/test_deploy_release_guards.py`, `tests/test_telegram_webhook_deploy.py`: parity, RBAC va Windows Git Bash bash resolver tuzatildi.
  - Yakuniy tekshiruvlar: `pytest -q` (**`2557 passed, 24 skipped, 294 subtests passed, 0 failed`**), `npm test` (**`113/113 PASS`**, 25 suite), `npm run lint` (**`0 warnings, 0 errors`**), `npx tsc --noEmit` + `npm run build` (**`0` xato, 4.33s**), `manage.py check` (**`0` muammo**), `makemigrations --check --dry-run` (**`No changes detected`**), `ruff check .` (**`All checks passed!`**).
- **Jarayonda:**
  - Yo'q (**7/7 audit yopildi**).
- **Keyingi qadamlar:**
  - `origin/main` ga pushdan so'ng foydalanuvchi aniq ruxsati bilan VPS (`grandec.uz`) deploy (`./deploy/deploy.sh` yoki CI `deploy` workflow), keyin 5 fan bo'yicha 2 daqiqalik smoke-test.
- **Muhim qarorlar:**
  - Deploy avtomatik bajarilmadi; `.env*`, `*.sqlite3`, `*.bundle`, `grandecnewstep.md` commit qilinmadi; `git push --force` ishlatilmaydi; commit identity `Komiljon Roziyev <kruziyev0@gmail.com>`.

### 4.10. Dependabot PR Tozalash & Redis 8.1 Klient Yangilanishi (2026-12-22)
- **Maqsad:** Ochiq Dependabot PR'larini ko'rib chiqish, eskirganlarini yopish va xavfsiz `redis` yangilanishini (#80) merge qilish.
- **Bajarildi:**
  - `#72`, `#73`, `#74`, `#76`, `#77`, `#78`, `#79` PR'lari `main`da allaqachon qo'llanganligi sababli izoh bilan yopildi va eskirgan Dependabot branch'lari o'chirildi.
  - `#80` PR'i (`redis>=8.1.0,<9.0`) `requirements/base.txt`dagi conflict `celery>=5.6.3,<5.7.0` va `kombu>=5.6.0,<5.7.0` pinlarini saqlagan holda hal qilindi; merge commit: `0e5bda01b1c84155539984eabe350ca38a7f8047` (author: `Komiljon Roziyev <kruziyev0@gmail.com>`).
  - Redis 8.2.1 bilan lokal tekshiruv: `pytest -q` (**`2557 passed, 24 skipped, 294 subtests passed, 0 failed`**), Kombu Redis transport hamda `django-redis`/`channels-redis` importlari muvaffaqiyatli.
  - PR CI: `Test (Pytest & Django)`, `Test (PostgreSQL)`, `Lint`, `Build`, `Nginx Private-Media Verification` — PASS. `security` (Pillow 13.0.0, CVE-2026-137940, fix versiyasi hali yo'q) va `Browser regressions` (11 E2E) `main`da ham mavjud bo'lgan eski yiqilishlar.
- **Jarayonda:**
  - Yo'q (ochiq Dependabot PR qolmadi).
- **Keyingi qadamlar:**
  - CI'dagi eski `security` va `Browser regressions` yiqilishlarini alohida vazifa sifatida ko'rib chiqish; VPS deploy foydalanuvchi ruxsatidan keyin.
- **Muhim qarorlar:**
  - `redis` 8.x klient yangilanishi qabul qilindi; serverdagi Redis image o'zgartirilmadi; deploy bajarilmadi.

### 4.8. Phase 5 — Full Production Audit, End-to-End Verification, Playwright QA, `_stitch_ref` Cleanup & Release Gate (2026-12-08) — **PHASE 5 & RASH 2.0 PRODUCTION EXCELLENCE — 100% COMPLETE (RELEASE GATE PASSED)**
- **Maqsad:** `feat/rash-2-0-production-excellence` tarmog‘ini kod, xavfsizlik, RBAC, Rasch matematika, Ingliz tili izolyatsiyasi, Telegram maxfiyligi, barcha 202 ta pytest fayli va jonli Playwright (`1440x900`, `1366x768`, `390x844`) bo‘yicha to‘liq auditdan o‘tkazish, topilgan haqiqiy nuqsonlarni tuzatish, `_stitch_ref/` papkasini tozalash va PR reliz hisobotini tayyorlash.
- **Bajarildi (6 ta haqiqiy nuqson aniqlandi va tuzatildi, 0 DB migratsiyasi):**
  - `apps/webapi/views_classroom.py`, `tests/test_spreadsheet_injection.py`: `_csv_safe()` kanonik `apps.core.spreadsheet.safe_cell()` ga o‘tkazilib boshlang‘ich bo‘shliq (`"  =HYPERLINK"`, `"\u00a0+1+1"`) va `\n` formula-in’yeksiya yuklamalari zararsizlantirildi.
  - `frontend/src/lib/resultPresentation.ts`, `frontend/tests/phase4a-result-presentation.test.ts`: `ENGLISH_EXAM_TYPES`/`detectEnglishResult()` ga `ielts_academic`, `ielts_general`, `cefr`, `multilevel`, `english_*` qo‘shildi va `OFFICIAL_EQUIVALENT` uchun aniq `official_national_equivalence === true` talabi qatʼiy belgilandi (`?? true` xavfli fallback olib tashlandi).
  - `frontend/src/pages/Tma.tsx`: `?tab=results` va `?tab=profile` deep-link marshrutlari `'tests'` shoxida yutilib ketish xatosi tuzatildi.
  - `apps/notifications/services/telegram_service.py`: `_claim_log_entry()` yagona atomik `INSERT ... ON CONFLICT DO NOTHING RETURNING id` so‘roviga o‘tkazilib `SubmitAttemptService.execute()` dagi ortiqcha +3 SQL (`SAVEPOINT` + `SELECT` + `RELEASE SAVEPOINT`) bartaraf etildi va `test_hardening_pass.py` `<= 56` SQL chegarasiga qaytarildi.
  - `frontend/src/lib/haptics.ts`: `navigator.vibrate()` oldidan `navigator.userActivation?.hasBeenActive !== false` tekshiruvi qo‘shilib Chromium Playwright’da aniqlangan konsol xatolari `0` ga tushirildi.
  - `_stitch_ref/` Playwright Visual QA to‘liq o‘tgandan so‘ng `git rm -rf _stitch_ref/` bilan tozalandi (`0` ta havola qoldi) va [docs/RASH_2_0_RELEASE_REPORT.md](docs/RASH_2_0_RELEASE_REPORT.md) yozildi.
  - Yakuniy tekshiruvlar: Barcha 202 ta pytest fayli (**`2,473 passed, 15 PostgreSQL-only skipped, 283 subtests passed, 0 failed, 0 deselected`** — jumladan Linux `DejaVuSans.ttf` Unicode PDF, haqiqiy Tesseract OCR va birlashgan Phase 3B + Stage 5 Telegram), `npm test` (**`91/91 PASS`**, 23 suite), `oxlint src` (**`0 warnings, 0 errors`**, 246 fayl), `tsc -b && vite build` (**`0` xato**, `4.35s`), Playwright full-stack QA (**`52/52 PASS`**, `0` console/page error, `0` HTTP 500, `0px` overflow), `manage.py check` (`0`), `makemigrations --check --dry-run` (`No changes detected`), `ruff check .` (`All checks passed!`).
- **Jarayonda:**
  - Yo‘q (**PHASE 5 & RASH 2.0 PRODUCTION EXCELLENCE — 100% COMPLETE (RELEASE GATE PASSED)**).
- **Keyingi qadamlar:**
  - GitHub PR (`feat/rash-2-0-production-excellence` -> `main`) orqali owner ko‘rigi va `docs/RASH_2_0_RELEASE_REPORT.md` dagi Contabo VPS (`grandec.uz`) deploy cheklisti asosida reliz.
- **Muhim qarorlar:**
  - `main` ga avtomatik merge qilinmadi va production serverlarga tegilmadi; `official_national_equivalence=False` hamda `RASH_MOCK_CERTIFICATES_ENABLED=False` default xavfsiz holatda saqlandi.

### 4.7. Phase 4K — Pre-Audit Polish, Zero Warnings, State Sync & Test Isolation (2026-12-08) — PHASE 4 COMPLETE
- **Maqsad:** `Phase 5` yakuniy auditidan oldin `oxlint` ni `0 warnings, 0 errors` darajasiga tushirish, `ErrorBoundary`/`Escape`/cross-screen state yangilanishini tekshirish, `UZ`/`RU`/`EN` i18n paritetini tasdiqlash va `pytest` bot-menyu til oqishini bartaraf etish.
- **Bajarildi:**
  - `TakeTest.tsx`: `toggleFlag` `useCallback` ga o‘ralib keyboard shortcut `useEffect` dependency ro‘yxatiga qo‘shildi (`oxlint src` -> `0 warnings, 0 errors`).
  - `TeacherStudio.tsx`: `AssignDialog` ga `onAssigned={() => loadTests()}` qo‘shilib tayinlashdan keyin ro‘yxat va nishonlar darhol yangilanishi ta’minlandi; `ErrorBoundary.tsx` (`UZ`/`RU`/`EN` tiklash UI), barcha Phase 4B–4D modal/drawerlarning `Escape` yopilishi, `390px` `overflow-x: auto`/`clip` va og‘ir marshrutlarning `vite build` code-splitting holati tasdiqlandi.
  - `tests/conftest.py`: `autouse=True` `_reset_bot_menu_language` fixture qo‘shilib `test_rash_2_0_phase3_analytics_telegram.py` va `test_stage5_telegram_group_and_exam_platform.py` bitta `pytest` chaqiruvida birga o‘tishi ta’minlandi.
  - `frontend/tests/phase4k-polish-i18n.test.ts`: `5,451` ta simmetrik `UZ`/`RU`/`EN` kalit pariteti (bo‘sh satr va ichki obyektlarsiz) hamda Ingliz tili natija/analitika/CBT/TMA helperlarida Rasch yorliqlari yo‘qligi uchun regressiya testlari qo‘shildi.
  - Tekshiruvlar: `npm test` (`90/90 PASS`, 23 suite), `npm run lint` (`0 warnings, 0 errors`, 246 fayl), `npm run build` (`0` xato, `4.50s`), `python manage.py check` (`0` muammo), `ruff check .` (`All checks passed!`), birlashgan `pytest` (`16 passed, 1 deselected, 0 failed`), `_stitch_ref/` o‘zgarishsiz.
- **Jarayonda:**
  - Yo‘q (**Phase 4 (4A + 4B + 4C-1 + 4C-2 + 4R + 4D + 4K) TO‘LIQ YAKUNLANDI**).
- **Keyingi qadamlar:**
  - **Phase 5 (Final Security/Math/Playwright Audit, `_stitch_ref/` Cleanup & PR Release Gate)** ni boshlash.
- **Muhim qarorlar:**
  - `_stitch_ref/` Phase 5 Playwright Visual QA tugagunicha o‘zgarishsiz saqlandi; `db.sqlite3` va vaqtinchalik skriptlar qoldirilmadi.

### 4.6. Phase 4D — Student Assignment Hub 2.0 & Telegram Bot / TMA 2.0 Integration (2026-12-08)
- **Maqsad:** Barcha 5 fan (`uzbek`, `chemistry`, `biology`, `law`, `english`) uchun yagona **"O‘quvchilarga tayinlash"** markazi, jonli kuzatuv va Telegram eslatmalari, Telegram guruh boshqaruvi + Outbox diagnostikasi hamda 390px Telegram Mini App (`Tayinlanganlar` + Web↔TMA jonli CBT davomiyligi) ni ishlab chiqish va tekshirish.
- **Bajarildi:**
  - **Assignment Hub 2.0 (`AssignDialog.tsx`, `HomeworkLiveBoard.tsx`, `assignmentHub.ts`, `SmartTestCreate.tsx`, `TeacherDashboard.tsx`, `Groups.tsx`, `studio_service.py`, `views_studio.py`, `homework_service.py`, `views_homework.py`):** Ko‘p guruhli va individual o‘quvchilarga tayinlash (`available_from`, `available_until`, `time_limit_minutes`, `max_attempts`, `show_results_immediately`, `unlock_retake`), `Boshlamagan`/`Jarayonda`/`Baholash kutilmoqda`/`Tugatgan` filtrli jonli kuzatuv taxtasi, 1 bosishli Telegram deep-link nusxalash (`/start test_...`, `exam_...`, `hw_...`, `essay_...`) va guruh maxfiyligini buzmaydigan idempotent 1:1 **"Telegram eslatma yuborish"** endpointi (`POST /api/v1/school/teacher/homeworks/<id>/remind/`) joriy qilindi.
  - **Telegram Bot Governance & Outbox (`Groups.tsx`, `TelegramConnectionCheck.tsx`, `TelegramRoster.tsx`, `PanelRashAdmin.tsx`, `views_rash_admin.py`):** 3 bosqichli ulash ustasi, admin ruxsatlari diagnostikasi, `"Faqat umumiy statistika — shaxsiy ballar yashirin"` maxfiylik nishonli `UZ`/`RU`/`EN` guruh xulosasi yuborish hamda Outbox (`Sent`/`Pending`/`Dead`/`Suppressed` kartalari + `POST /api/v1/panel/rash/telegram-outbox/retry-failed/` ommaviy xavfsiz qayta yuborish) ulandi.
  - **TMA 2.0 (`TmaAssignedSection.tsx`, `Home.tsx`, `TestsTab.tsx`, `TestFlow.tsx`, `ResultsTab.tsx`, `RashResult.tsx`, `Tma.tsx`, `Tma.css`, `test_api.py`, `translations.json`):** **"Tayinlanganlar"** bo‘limi (muddat taymeri, 5 fan filtri, Ingliz tilini Rasch'dan qatʼiy ajratish), `TestFlow` ichida `cbtReliability.ts` asosidagi `session_token` uzatish, 25s `heartbeat`, `408` muddat tugashi va `409 SESSION_TAKEN_OVER` (`"Bu qurilmada davom ettirish"`) Web↔TMA sessiya tiklash modali, TMA natija kartalaridan Xatolar daftari/Leitner takrorlashga tezkor o‘tish va `5,451` tadan simmetrik `UZ`/`RU`/`EN` kalitlari qo‘shildi.
  - Tekshiruvlar: `npm test` (`88/88 PASS`, 22 suite jumladan `phase4d-assignment-tma.test.ts`), `oxlint src` (`0` xato, `0` yangi ogohlantirish), `tsc -b && vite build` (`0` xato, `4.23s`), `python manage.py check` (`0` muammo), `makemigrations --check --dry-run` (`No changes detected`), `ruff check .` (`All checks passed!`), `pytest` (`68 passed, 0 failed` — `phase4d` `2/2`, `phase3b/studio/homework/tma` `56/56`, `stage5` `10/10`), `_stitch_ref/` o‘zgarishsiz. Kod commit SHA: `6fbc4ab`.
- **Jarayonda:**
  - Yo‘q (Phase 4D to‘liq yakunlandi).
- **Keyingi qadamlar:**
  - Yangi chatda **Phase 4K (Pre-Audit Polish, Zero Warnings & State Sync)** bosqichini bajarish.
- **Muhim qarorlar:**
  - Ingliz tili (`is_english=true`) barcha tayinlash, kuzatuv va TMA kartalarida Rasch'dan qatʼiy ajratildi; public Telegram guruhlarga shaxsiy ballar va savol xatolari chiqarilmadi; DB migratsiyasi qo‘shilmadi; `_stitch_ref/` Phase 5 gacha o‘zgarishsiz saqlandi.

### 4.5. Phase 4R — Simplified 3-Step RASH Builder & Teacher Studio Fixes (2026-12-08)
- **Maqsad:** `RashBuilderPage.tsx` konstruktorini kundalik o‘qituvchilar uchun sodda 3 bosqichli oqimga tushirish hamda `Ustoz Studiyasi`, Esse tekshiruv navbati va o‘qituvchi yon menyusidagi jonli UX xatolarini bartaraf etish.
- **Bajarildi:**
  - `RashBuilderPage.tsx`, `lib/phase4rHelpers.ts`, `styles/studio.css`: 3 bosqichli stepper (`1. Fan va sozlamalar`, `2. Savollar`, `3. Tekshirish va tayinlash`) joriy qilindi; ingliz tili qatʼiy chiqarilgan 4 fan (`uzbek`, `chemistry`, `biology`, `law`), 1 bosishli shablon kartalari, yig‘ilgan **Qo‘shimcha sozlamalar** (versiya, JSON eksport, tarix), **Tezkor joylash (`FastPasterWorkbench`)** va **Fayl Import** yuqori o‘ringa chiqarildi, `Umumiy matnlar` yopiq akkordeonga olindi, savollar palitrasiga holat nuqtalari va **Keyingi tugallanmagan savolga o‘tish** tugmasi qo‘shildi, 45-esse yorlig‘i `"Esse sarlavhasi"` ga tuzatilib faqat esseli fan/shablonlarda ko‘rsatildi hamda 3-bosqichga `LivePreviewModal` + `AssignDialog` (**Guruhga tayinlash**) ulandi.
  - `TeacherStudio.tsx`, `EssayTeacherQueue.tsx`, `Layout.tsx`, `MobileNavDrawer.tsx`, `apps/webapi/views_essays.py`, `apps/tests/studio_service.py`, `lib/api.ts`, `translations.json`: **`Arxivlangan (N)`** filtri (`published + draft + archived === all`), arxivlangan testlarda **Tiklash** (`Panel.restoreTest`) va adminlar uchun `ImpactPreviewDeleteModal` orqali **Butunlay o‘chirish**, qidiruv maydoni kengligi (`1440px`/`390px`), esse navbatida haqiqiy sarlavha/`"Esse topshirig‘i"` va baholanmagan esselar uchun `"AI baholanmagan"` / `"Tekshiruv kutilmoqda"` pilli, soddalashtirilgan ustoz yon menyusi (barcha eski marshrutlar saqlangan holda) hamda `5,389` tadan simmetrik `UZ`/`RU`/`EN` kalitlari qo‘shildi.
  - Tekshiruvlar: `npm test` (`81/81 PASS`, 19 suite jumladan `phase4r-rash-simplify.test.ts`), `oxlint src` (`0` xato), `tsc -b && vite build` (`0` xato, `3.03s`), `python manage.py check` (`0` muammo), `ruff check .` (`All checks passed!`), `pytest` (`76 passed, 20 subtests passed, 0 failed`), `_stitch_ref/` o‘zgarishsiz. Kod commit SHA: `d4365b3`.
- **Jarayonda:**
  - Yo‘q (Phase 4R to‘liq yakunlandi).
- **Keyingi qadamlar:**
  - Yangi chatda **Phase 4D (Student Assignment Hub 2.0 & Telegram Bot / TMA 2.0)** bosqichini bajarish.
- **Muhim qarorlar:**
  - Ingliz tili RASH konstruktoridan qatʼiy chiqarildi; hech bir mock/mashq RASH imtihoni rasmiy UZBMB / Milliy sertifikat sifatida belgilanmadi; `_stitch_ref/` Phase 5 tozalashigacha o‘zgarishsiz saqlandi.

### 4.4. Phase 4C-2 — Panel Modal Fixes, Safe Exam Deletion, Superadmin 6.0 & Calibration Governance 2.0 UI (2026-12-08)
- **Maqsad:** Jonli `/panel` modallaridagi siqilgan input va 768p qirqilish xatolarini tuzatish, Superadmin 6.0 xavfsiz o‘chirish va bog‘liqlik rejimlarini (`default`/`detach`/`reassign`/`cascade`) ulash hamda `PanelRashAdmin` sahifasini Kalibratsiya Boshqaruvi 2.0 UI darajasiga olib chiqish.
- **Bajarildi:**
  - `ui.css`, `panel-list.css`, `index.css`, `PanelConfirmationSection.tsx`, `lib/panelGovernance.ts`, `AccountRetentionDialog.tsx`, `KeyCorrection.tsx`, `PermanentDeletionReview.tsx`, `TestManagementReview.tsx`, `PanelTestAttempts.tsx`: Barcha tasdiqlash inputlari `44px` balandlik va Stitch UI 2.0 fokus halqasiga o‘tkazildi; modallar qatʼiy 3 qismga (sarlavha + `68vh` skroll tana + yopishqoq footer) ajratildi; nusxalanadigan tasdiqlash iborasi pilli, faol recent-auth holatida parolni yashirish va shartlar bajarilmaguncha qatʼiy `disabled` tugmalar taʼminlandi.
  - `ImpactPreviewDeleteModal.tsx`, `PanelDashboard.tsx`, `PanelResources.tsx`, `PanelUsers.tsx`, `PanelTests.tsx`, `lib/api.ts`: Phase 3A resurs kategoriyalari uchun `ImpactPreviewDeleteModal` (aniq taʼsir sanog‘i, `review_token` jonli taymeri + `Refresh Preview`, `default`/`detach`/`reassign`/`cascade` rejimlari, atomik ommaviy o‘chirish/amallar), `IN_PROGRESS` faol imtihonlarni superuser to‘xtatishi (`terminate_attempt`), himoyalangan yozuv nishonlari (`last_superadmin`, `financial`, `audit`, `system_account`, `approved_calibration`, `shared_active_media`) hamda Manual Results / Grade Correction / Certificate Revocation / Service-Account Replacement boshqaruvlari ulandi.
  - `PanelRashAdmin.tsx`, `lib/rash.ts`, `translations.json`: Fan (`uzbek`, `chemistry`, `biology`, `law` — ingliz tili qatʼiy chiqarib tashlangan) va paket kesimidagi Kalibratsiya Boshqaruvi 2.0, kohort tayyorgarligi, 1PL JMLE hisoblash va JSON import, savol qiyinligi + `Infit`/`Outfit`/`SE` diagnostika jadvali, snapshot `Approve`/`Reject`/`Supersede` + tarix (`GET /api/v1/panel/rash/calibrations/<id>/`), majburiy **Calibration Impact Preview** modali (`409 impact_preview_required`/`stale_impact_preview` qayta yangilash bilan) va `official_national_equivalence=False` ochiq belgilari, shuningdek 156 ta simmetrik `UZ`/`RU`/`EN` kalit (`5,328` tadan) qo‘shildi.
  - Tekshiruvlar: `npm test` (`73/73 PASS`, 16 suite jumladan `phase4c-panel.test.ts`), `oxlint src` (`0` xato, `/panel` fayllarida `0` ogohlantirish), `tsc -b && vite build` (`0` xato, `2.67s`), `_stitch_ref/` o‘zgarishsiz (`git diff` bo‘sh). Kod commit SHA: `b1adc2a`.
- **Jarayonda:**
  - Yo‘q (Phase 4C-2 to‘liq yakunlandi).
- **Keyingi qadamlar:**
  - Yangi chatda **Phase 4R (Simplified 3-Step RASH Builder & Teacher Studio Fixes)** bosqichini bajarish.
- **Muhim qarorlar:**
  - Ingliz tili testlari (`is_english=true`) Rasch kalibratsiya va nishonlaridan qatʼiy ajratildi; hech bir mock shkala rasmiy UZBMB ekvivalenti sifatida belgilanmadi; `_stitch_ref/` Phase 5 tozalashigacha o‘zgarishsiz saqlandi.

### 4.3. Phase 4B — Teacher Workspace, Split-Screen Fast Paster UI, Smart Builder 3.0 & Analytics 3.0 UI (2026-12-07)
- **Maqsad:** `feat/rash-2-0-production-excellence` tarmog'ida Ustoz kabineti (`TeacherDashboard`, `Groups`), Split-Screen Tezkor Kiritish (`FastPasterWorkbench`, `SmartTestCreate`, `TeacherAiConverter`), Smart Builder 3.0 (`TeacherStudioEditor`, `BlockCard`, `QuestionBank`, `LivePreviewModal`, `RashBuilderPage`, `TeacherStudio`), 2 bosishda Yonma-yon Esse Tekshiruvi (`EssayReviewDrawer`, `EssayTeacherQueue`) hamda Analitika 3.0 O'quvchi × Savol Matritsasi va xavfsiz eksportlarni (`ExamReport`, `TeacherGradebook`, `TeacherStudioResults`, `Analytics`) Stitch UI 2.0 tizimiga o'tkazib to'liq backend API'larga ulash.
- **Bajarildi:**
  - `FastPasterWorkbench.tsx`, `lib/fastPaster.ts`, `SmartTestCreate.tsx`, `TeacherAiConverter.tsx`, `lib/testing.ts`: Split-Screen Tezkor Kiritish (`/api/v1/teacher/studio/fast-paste/preview/`, `/format-chemistry/`), PDF/DOCX/rasm konvertor rejimlari (`quick`, `ocr`, `vision`, `auto`), sahifa kesimidagi progress, majburiy `review_confirmed` + `/handoff/`, ziddiyatli/kalitsiz savollar ogohlantirishi va diagnostika pillidan savol maydoniga 1 bosishda fokus o'tishi yaratildi.
  - `TeacherStudioEditor.tsx`, `BlockCard.tsx`, `QuestionBank.tsx`, `StudentPreview.tsx`, `LivePreviewModal.tsx`, `TeacherStudio.tsx`, `RashBuilderPage.tsx`, `lib/studio.ts`, `lib/studioBuilder.ts`: Barcha 5 fan (`uzbek`, `chemistry`, `biology`, `law`, `english`) uchun shablon tanlagich (`/templates/`), `Ctrl+V` rasm yuklash (`/clipboard-image/`), Q-oraliqqa yagona matn bog'lash (`/link-passage/`), ommaviy tahrir (`/bulk-edit/`), nusxalash/qayta tartiblash, savollar banki mavzu filtri va kalitsiz Server Live Preview (`/preview/`) joriy qilindi.
  - `TeacherDashboard.tsx`, `Groups.tsx`, `EssayReviewDrawer.tsx`, `EssayTeacherQueue.tsx`, `lib/api.ts`: Stitch UI 2.0 (`1440px`/`390px`), nusxalanadigan `#GR-XXX` guruh pilllari, Telegram ulanish nishonlari, eskirgan haftalik hisobotlarni `?auto_rebuild=1` orqali qayta qurish hamda IELTS/Multilevel/BMB/RASH esse mezonlarini yonma-yon 2 bosishda tasdiqlovchi `EssayReviewDrawer` yangilandi.
  - `lib/analyticsPresentation.ts`, `ExamReport.tsx`, `TeacherGradebook.tsx`, `TeacherStudioResults.tsx`, `Analytics.tsx`, `styles/studio.css`, `i18n/translations.json`: 5 fan uchun O'quvchi × Savol Matritsasi, savol va o'quvchi kesimida drill-down, PDF/XLSX/CSV eksportlar, `is_english=true` testlardan Rasch atama/shkalalarini to'liq ajratish, non-English `scoring_state` shaffofligi va 176 ta yangi simmetrik `UZ`/`RU`/`EN` kalitlari (`5,158` tadan) qo'shildi.
  - Tekshiruvlar: `npm test` (`56/56 PASS`, 8 suite jumladan `phase4b-teacher-workspace.test.ts`), `oxlint src` (`0 warnings, 0 errors`, `239` fayl), `tsc -b && vite build` (`0` xato, `2.50s`), `_stitch_ref/` o'zgarishsiz. Kod commit SHA: `9cda5df`.
- **Jarayonda:**
  - Yo'q (Phase 4B to'liq yakunlandi).
- **Keyingi qadamlar:**
  - Yangi chatda **Phase 4C (Universal CBT 5.0 Exam Player & Superadmin `/panel` UI)** bosqichini bajarish.
- **Muhim qarorlar:**
  - Ingliz tili (`is_english=true`) vedomost, eksport va chop etish blankalaridan barcha Rasch IRT atamalari qat'iyan chiqarildi; `_stitch_ref/` Phase 4C va Phase 5 tozalashgacha saqlandi.

### 4.2. Phase 4A — Stitch UI 2.0 Design System, Landing, Student Workspace & 390px TMA (2026-12-07)
- **Maqsad:** `_stitch_ref/` dizayn tizimi asosida Stitch UI 2.0 dizayn tokenlari, Dark/Light (`Academic Obsidian`/`Ivory`) rejimi, to'liq `UZ`/`RU`/`EN` lokalizatsiya, Landing, Student Dashboard, 5 fanli Test Katalogi, 5 holatli Rasch va mustaqil Ingliz tili (IELTS/CEFR) natija kartalari, Xatolar daftari/Leitner takrorlash hamda 390px Telegram Mini App interfeysini haqiqiy Phase 1–3 API'lariga ulab yakunlash.
- **Bajarildi:**
  - `frontend/src/styles/stitch-ui-2.css`, `ui.css`, `theme-bootstrap.js`, `ThemeContext.tsx`, `translations.json`: Dual-theme tokenlar, `.st-btn-3d` / `.st-card` / `.st-pill` / `.st-chip-row` hamda to'liq simmetrik `UZ`/`RU`/`EN` tarjimalari joriy etildi.
  - `Landing.tsx`, `landing.css`: Interaktiv Rasch vs IELTS/CEFR namoyish vidjeti, 5 fanli showcase va shaffof baholash taqqoslashi qo'shildi.
  - `Dashboard.tsx`, `dashboard.css`, `Tests.tsx`: 5 fan (`all`, `uzbek`, `chemistry`, `biology`, `law`, `english`) filtr pillari, 5 fan bo'yicha tezkor havolalar hamda takrorlash va xatolar daftariga chiqish ulandi.
  - `resultPresentation.ts`, `ScoringSummaryCard.tsx`, `Results.tsx`, `TestAddictiveResults.tsx`, `CefrResultSummary.tsx`, `apps/results/serializers.py`, `apps/results/views.py`: Barcha 5 kanonik `scoring_state` nishoni (`RAW`, `EXPERIMENTAL_DYNAMIC_WEIGHTED`, `UNCALIBRATED_RASCH`, `CALIBRATED_GRANDEC_MOCK`, `OFFICIAL_EQUIVALENT`), θ/SE ko'rsatkichlari, yozma tekshiruv holati va `is_english=true` uchun Rasch'siz mustaqil Ingliz ko'nikma kartalari (`band_score`, `cefr_level`, `section_scores`) ulandi.
  - `MistakeNotebookSection.tsx`, `LearningPath.tsx`, `UzbekCenter.tsx`, `lib/rash.ts`: 5 fan bo'yicha birlashtirilgan Xatolar daftari va qisqa javobli (`text_match`) Leitner takrorlash ulandi.
  - `Tma.tsx`, `tma/*`: 390px TMA ichida 5 fanli test/natija filtrlari (`/tma/api/tests/`, `/tma/api/results/`), `/tma/api/attempts/<id>/result/` tahlili, Xatolar daftari/takrorlash kirishi hamda Telegram ThemeParams + safe-area himoyasi qo'shildi.
  - Tekshiruvlar: `npm test` (`46/46 PASS`), `oxlint src` (`0 warnings, 0 errors`), `tsc -b && vite build` (`0` xato, `3162` modul), `manage.py check` (`0`), `ruff check .` (`0`), `pytest` Phase 1/3B (`15 passed, 1 deselected` — Win32 PDF DejaVu shriftidan tashqari), `_stitch_ref/` o'zgarishsiz (`git diff` bo'sh). Commit SHA: `a736d2c`.
- **Jarayonda:**
  - Yo'q (Phase 4A to'liq yakunlandi).
- **Keyingi qadamlar:**
  - Alohida chatda **Phase 4B (Teacher Workspace & Fast Paster UI)** va **Phase 4C (CBT 5.0 & Superadmin UI)** bosqichlarini davom ettirish.
- **Muhim qarorlar:**
  - `_stitch_ref/` papkasi Phase 4B va 4C uchun o'zgartirilmasdan saqlandi; English natija kartalaridan har qanday Rasch atama va shkalalari qat'iyan ajratildi.

### 4.1. Platform Reliability, i18n, Dark Mode Contrast & Query Optimization (2026-12-07)
- **Maqsad:** Windows muhitidagi frontend test xatosini bartaraf etish, qolib ketgan hardcoded o'zbekcha matnlar va o'lik marshrutlarni tuzatish, Dark/Light rejim kontrast muammolarini semantic tokenlarga o'tkazish hamda `StudentDashboardView` bazaviy so'rovlarini optimallashtirish.
- **Bajarildi:**
  - `frontend/tests/api-paths.test.ts`: `fileURLToPath` orqali Windows yo'l xatosi (`ENOENT C:\C:\...`) tuzatildi; barcha `api()` chaqiruvlari tekshiruvdan muvaffaqiyatli o'tdi.
  - `frontend/src/pages/TeacherDashboard.tsx` & `frontend/src/App.tsx`: `/smart-test-create` o'lik havolalari `/tests/create` ga tuzatildi va `/smart-test-create` uchun xavfsiz redirect qo'shildi.
  - `frontend/src/pages/TestDetail.tsx`, `frontend/src/components/PassingScoresModal.tsx`, `frontend/src/pages/Dashboard.tsx`, `frontend/src/i18n/translations.json`: Rejim tanlash oynasi, PIN kiritish, badge'lar, o'tish ballari jadvali va fan maqsadlari to'liq `uz`/`ru`/`en` i18n (53 ta simmetrik kalit) hamda modal `Escape`/ARIA qo'llab-quvvatlashiga o'tkazildi; `Dashboard.tsx` da guruhga a'zo o'quvchiga noto'g'ri ko'rinayotgan "kod kiriting" matni `dsh_group_member_desc` ga almashtirildi.
  - Dark/Light kontrast tuzatishlari: `TestDetail.tsx`, `PassingScoresModal.tsx`, `AttendancePanel.tsx`, `CardPaymentModal.tsx`, `Results.tsx`, `MyHomework.tsx`, `StudentGroupDetail.tsx` dagi qattiq ranglar semantic tokenlarga (`--modal-bg`, `--bg-elevated`, `--text-primary`, `--info-*`, `--danger-*`, `--warning-*`, `--brand-gold-*`) o'tkazildi.
  - `apps/webapi/views_dashboard.py`: `section_scores` faqat oxirgi 3 ta `recent` natija uchun `prefetch_related_objects` qilindi, `_essays` da 0 natijada ortiqcha query olib tashlandi va `_today_study_minutes` da `.values()`/`.values_list()` ishlatildi.
- **Jarayonda:**
  - Yo'q (lokal tekshiruvlar yakunlandi).
- **Keyingi qadamlar:**
  - `_stitch_ref` asosidagi Phase 4 UI yangilanishi kerak bo'lsa, alohida dizayn qarori bilan davom ettirish; foydalanuvchi ruxsati bilan commit/deploy qilish.
- **Muhim qarorlar:**
  - Barcha UI tuzatishlar mavjud `grandec-tokens.css` semantic o'zgaruvchilari asosida bajarildi; `_stitch_ref` va DB/migratsiyalar o'zgartirilmadi.

### 4.0. GRANDEC NEXT 8.0: English Learning, Premium UI/UX & AI Assessment Platform
- **Maqsad:** BESTWAY Exam System 4.0 tajribasiga tayangan holda GRANDEC ichida to'liq English Learning Center (`/english`), Exam Engine Reliability 2.0, Exam Builder 3.0, Listening/Reading dvigatellari, Writing Studio 3.0 va AI baholash, Speaking AI 3.0, IELTS Academic/General va CEFR Multilevel v2 Mock imtihonlari, Vocabulary/Grammar studiyasi, Teacher English Workspace, Telegram `/english` + TMA hamda Admin AI Cost Control ekotizimini ishlab chiqish va mustaqil reliz auditidan o'tkazish.
- **Bajarildi:**
  - Phase 00–15 hamda Mustaqil Reliz Auditi (`N8-AUD-01`..`N8-AUD-12`) to'liq yakunlandi: `blueprints.py` rasmiy manbalari va Writing Task 2 `2x` vazni, PyAV (`av>=14.0,<20.0`) WebM/Opus dekodlash, Speaking qisman baho halolligi, CBT Speaking audio yuklash + `ExamBridgeService` `/9` va `/16` shkalalari, `CdExamInterface` `TEXT_MATCH` tuzatishi, Schema 1.0 publish `audio_url` tuzatishi, Writing Studio Draft Save/Restore va takroriy iqtibos grounding, chiqishda draft tozalash, Vocab `synonym` testi, Admin `/panel` va `/english` Dark Mode kontrastlari hamda `.xlsx` eksport va GHCR deploy hujjatlari bajarildi.
  - Release-safety yakuniy qo'shimchalari: barcha yangi majburiy (`NOT NULL`) ustunlarga qo'shimcha `*_db_defaults_compat.py` migratsiyalari orqali PostgreSQL `db_default` berilib, eski `v2.12.0` raw `INSERT` mosligi tekshirildi; `StudentGroup.save()` `invite_code` kolliziyalari uchun savepoint retry + PostgreSQL multi-thread kolliziya testi (`tests/test_next8_release_safety.py`) hamda `ci.yml`/`build.yml` uchun real Linux Docker container runtime + PyAV/WebM/OGG/WAV audio dekodlash verifikatsiyasi (`deploy/scripts/verify_container_runtime.py`) qo'shildi.
  - Yakuniy tekshiruvlar: `ruff check .` (`All checks passed!`), `manage.py check`, `makemigrations --check --dry-run` (`No changes detected`), `tests/test_next8_release_safety.py` SQLite (`5 passed, 1 skipped`) & PostgreSQL 17.11 (`6 passed`), `oxlint src` (`0` xato), `npm test` (`34/34`), `tsc -b && vite build`, Chromium E2E hamda PR `#152` CI/Security tekshiruvlari.
  - Mustaqil audit va qabul matritsalari `docs/NEXT_8_0/INDEPENDENT_AUDIT.md`, `FUNCTIONAL_ACCEPTANCE_MATRIX.md` hamda skrinshotlar `docs/NEXT_8_0/screenshots/` ostiga saqlandi.
- **Jarayonda:**
  - PR `#152` (`feat/grandec-next-8-0-english-learning`) ustidagi GitHub CI va Security workflow'lar yakunlanishi kutilmoqda.
- **Keyingi qadamlar:**
  - Owner tomonidan PR `#152` ni qo'lda merge qilish va release / production deploy jarayonini boshqarish.

### 3.0. GRANDEC NEXT 7.0: Full Platform Refinement, UI/UX, Telegram & Production Reliability
- **Maqsad:** Platformadagi API/CSRF xatolari, Dark Mode va Light Mode kontrast muammolari, rolga ajratilgan ish maydonlari (`Admin`, `Teacher`, `Student`), guruh boshqaruvi (`Groups.tsx`), `SmartTestCreate`, Telegram bot callback/RBAC va Telegram Mini App (`/tma`) ishonchliligini to'liq tiklash hamda yakuniy QA/Playwright tekshiruvidan o'tkazish.
- **Bajarildi:**
  * [x] **0–1-bosqich (Audit, API & CSRF tiklash):** Unmatched `/api/*` uchun JSON 404 himoyasi (`config/urls.py`), `Groups` lifecycle endpointlari (`archive`, `restore`, `dependencies`, `safe-delete`), `StudentGroupSerializer.status` maydoni (`apps/webapi/serializers.py`), `tma_auth_view` uchun `@authentication_classes([])` + `get_token(request)` CSRF himoyasi va `httpClient.ts` HTML-javob himoyasi (`BUG-001`..`BUG-003`, `BUG-014`).
  * [x] **2–4-bosqich (Dizayn Tizimi & Rol Arxitekturasi):** Light/Dark/System semantik dizayn tokenlari (`index.html`, `ThemeContext.tsx`, `index.css`), 20 ta UI primitiv (`components/ui/index.tsx`), `Admin`/`Teacher`/`Student`/`Parent` uchun ajratilgan navigatsiya va sarlavhalar (`Layout.tsx`, `Navbar.tsx`, `routeTitle.ts`), yig'iluvchi desktop sidebar va mobil menyu tugmasi (`BUG-006`..`BUG-009`).
  * [x] **5–7-bosqich (Admin Panel, Guruhlar, Smart Test Builder):** `PanelTests`, `PanelUsers`, `PanelDashboard` dark-mode modallari/jadvallari; `Groups.tsx` `<Dropdown>` menyusi, tekshirilgan Telegram/Vedomost holati, `<Modal>` dialoglari va yuklash qulflari; `SmartTestCreate.tsx` dark-mode moslashuvi, mobil `Editor`/`Preview` tablari va `localStorage` qoralama saqlanishi (`BUG-004`, `BUG-005`, `BUG-010`).
  * [x] **8–9-bosqich (Telegram Bot & Mini App 7.0):** `group_assistant_callback_handler` regex to'qnashuvi bartaraf etildi, `adm_*` / `tch_*` callbacklarida qat'iy tasdiqlangan rol tekshiruvi va `/dashboard` havolalari qo'shildi; `Tma.css` Light/Dark/ThemeParams moslashuvi, qorong'u sarlavha kontrasti tuzatildi, `Admin`/`Ustoz` TMA tezkor kartalari hamda `TestFlow.tsx` `sessionStorage` qayta tiklash qo'shildi (`BUG-011`, `BUG-012`).
  * [x] **10–11-bosqich (Sifat, Xavfsizlik, To'liq Verifikatsiya):** `ruff check .` (0), `manage.py check` (0), `makemigrations --check --dry-run` (0 o'zgarish), `pytest -q` (`2026 passed, 14 skipped, 272 subtests passed`), `oxlint` (`0 warnings, 0 errors`), `frontend test` (`34 passed`), `tsc -b && vite build` (`5.85s`), Chromium Playwright E2E (`39 passed, 0 failed, 0 console errors`), yakuniy hujjatlar to'plami `docs/NEXT_7_0/`.
- **Jarayonda:**
  * GitHub Draft PR (`feat/grandec-next-7-0-platform-refinement` -> `main`) yaratilib CI/Security tekshiruvlariga topshirilmoqda (prod deploy qilinmadi).
- **Keyingi qadamlar:**
  * GitHub Actions CI (shu jumladan PostgreSQL concurrency testlari va Nginx check) natijasini ko'zdan kechirish va egasi ruxsati bilan merge hamda qo'lda production deploy bajarish.

### 2.99. Rasmiy Versiya v8.3: Performance, Optimization & Product Excellence
*   **Bajarildi (Infrastructure, Release & Security Chain):**
    *   `CI -> Release -> Build -> Deploy` zanjiri qayta ulanib, GitHub Release (`vX.Y.Z`) va `VERSION` fayli o'rtasidagi farq bartaraf etildi (`GITHUB_TOKEN` + `release-meta`/`build-meta` artifactlari orqali).
    *   `Dockerfile` va `build.yml` da `VERSION == APP_VERSION` qat'iy tekshiruvi, `provenance: mode=min` va GHCR manifest verifikatsiyasi joriy qilindi; `ci.yml` ga Ubuntu Nginx private-media verifikatsiyasi (`nginx` job) va `verify_private_media_nginx.sh` da `Cache-Control: private, no-store` tekshiruvi qo'shildi.
    *   GitHub Actions Node 24 versiyalariga yangilandi; `pytest`, `factory-boy`, `django-stubs`, `drf-spectacular`, `google-auth` xavfsiz yangilandi (`kombu` bilan moslik uchun `redis<6.0` saqlandi); `docs/STAGING.md` tayyorlandi.
*   **Bajarildi (Performance, Cache & Revocation Security):**
    *   Vite virtual modul (`virtual:i18n-ru`, `virtual:i18n-en`) hamda TMA/`AuthModal` lazy-loading orqali boshlang'ich `index.js` hajmi `676.71 kB` dan `~291.27 kB` ga (~57% kamayish), `Tma.js` esa `58.23 kB` dan `~18.58 kB` ga qisqartirildi.
    *   `tma_tests_view` da `Count` annotatsiyasi bilan N+1 savol so'rovlari bartaraf etildi; arxivlangan guruhlar bo'yicha `visibility.py`, `access_policy.py` va `_tma_user_cache_key` cheklovlari tuzatildi; `group_service.py` da `transaction.on_commit` TMA kesh tozalashi qo'shildi; Celery vazifalariga `acks_late=True` va exponential `retry_backoff` qo'shildi.
*   **Bajarildi (UX Polish, i18n, Analytics & Automation):**
    *   TMA 5-tab mobil ko'rinishi (`env(safe-area-inset-bottom)`, `>= 44px` tugmalar, `16px` iOS input shrifti), `Essays.tsx` apellatsiya inline xatolari, `EssayTeacherQueue.tsx` (`all|appeals|pending` filtri) va `Landing.tsx` kartalari to'liq `uz`/`ru`/`en` ga o'tkazildi (3,474 tadan kalit, 100% paritet).
    *   `GET /api/results/insights/` va `GET /tma/api/insights/` (minimal namuna chegarasi bilan fanlar, o'sish sur'ati, vazifalar va ustoz izohlari), kengaytirilgan guruh tahlili (`assignments_summary`, `weak_tests`, `essay_insights.criterion_averages`), formula-xavfsiz CSV eksport (`GET /api/classroom/groups/<id>/report/export/`) va esse apellatsiya/tekshiruvlari uchun idempotent `OutboxMessage` avtomatizatsiyasi qo'shildi.
*   **Keyingi qadamlar:**
    *   Draft PR ustida GitHub Actions (`CI` jumladan `nginx` job + `Security`) yakunlanishini kuzatish.
    *   Staging va Production deploy uchun muhit secretlari hamda alohida tasdiq kutilmoqda.

### 2.98. Rasmiy Versiya v8.1: Quad Audit, Hardening & Product Polish (PR #148)
- **Maqsad**:
  * **1-Bosqich — Integratsiya va CI Tiklanishi (`c6dff15`)**:
    - GitHub CI dagi `test_group_capacity_limit_enforcement` xatosi bartaraf etildi: guruh sig'imi (`ValueError`) va taklifnoma tekshiruvi (`ValidationError`) shartnomasi barcha servislar (`invitation_service.py`, `group_service.py`), veb API va botda birxillashtirildi.
    - Rad etilgan a'zolikda hech qanday a'zolik, taklifnoma sarfi yoki xabarnoma yaratilmasligi tranzaksion tarzda kafolatlandi.
    - Arxivlangan guruhlarga o'quvchi qo'shish, taklifnoma yaratish/yangilash va uy vazifasi biriktirish barcha kirish nuqtalarida bloklandi; ustoz transferida markaz izolyatsiyasi va kutilayotgan esse tekshiruvlarini yangi ustozga yo'naltirish qo'shildi.
    - Telegram bot taklifnoma havolasi xato xabarlarini yashirish (fallback error swallowing) bugi tuzatildi.
  * **2-Bosqich — Funksional Mantiq va Ma'lumotlar Butunligi (`438c8e8`)**:
    - `award_educational_xp` va `record_user_activity` yagona atomik tranzaksiyaga va `Profile.select_for_update()` qulfiga o'tkazildi — uzilgan tranzaksiyalarda XP yo'qolishi va poyga xatolari yo'q qilindi.
    - `award_test_xp` `0` qaytarganda jimjit `25 XP` berib yuborish (`or 25`) bugi olib tashlandi; preview va trial urinishlarga XP berilishi bloklandi; TMA test topshirishda ham tekshirilgan XP taqdim etildi.
    - `Profile` ga ixtiyoriy `leaderboard_opt_in` (`default=False`), `leaderboard_pseudonym`, va `streak_opt_in` qo'shildi — rozilik bermagan o'quvchilar umumiy reytingdan chiqariladi va haqiqiy ism/familiya bosh harfi ham oshkor qilinmaydi.
    - Ko'p guruhli o'quvchilar esse apellatsiyalarini fan bo'yicha to'g'ri ustozga yo'naltirish va guruh esse jurnalidagi (`created_at` `AttributeError` hamda noto'g'ri `max_score=24`) xatolari tuzatildi (`20` ballik BMB / `9` ballik IELTS shkalasi, haqiqiy `0` ballar inobatga olindi).
  * **3-Bosqich — Mudofaa Xavfsizligi va Maxfiylik (`3f581c4`)**:
    - `essay_voice_playback_view` dagi `ImportError` (`private_media_response` -> `private_file_response`) tuzatildi va qat'iy obyekt darajasidagi ruxsat tekshiruvi qo'yildi.
    - Ustoz ovozli audio sharhlarida fayl kengaytmasi, MIME turi, hajmi (max 10 MB) va fayl nomi sanitizatsiyasi majburiy qilindi (`.html`/`.svg`/`.exe` yuklanishi rad etiladi).
    - Ommaviy reyting endpointlari (`platform_leaderboard_view`, `WeeklyLeagueView`) autentifikatsiyani talab qiladi va boshqa o'quvchilarning `user_id` maydonini olib tashlaydi.
    - TMA `localStorage` keshlari foydalanuvchi ID si bilan ajratildi (`tma_cached_*_<uid>`).
  * **4-Bosqich — Tezkorlik, UI/UX va Jonli Brauzer Tekshiruvi**:
    - `teacher_classroom_overview_view`, `student_my_groups_view` va `tma_test_start_view` dagi N+1 SQL so'rovlar annotatsiya va `prefetch_related` orqali bartaraf etildi.
    - TMA ovozli sharh pleyeri `ProtectedAudio` (JWT Blob streaming) ga o'tkazildi; `LeaderboardTab` bo'sh holat loading bugi tuzatildi; `ProfileTab` ga taxallus va maxfiylik sozlamalari qo'shildi.
    - Brauzer (`Chromium`) auditida aniqlangan `/login` Staff tabidagi ko'rinmas oq matn (`#ffffff` ustida oq matn), `Login` til almashtirgichi, dublikat Telegram ikonkasi, `Landing` EN sarlavhasi, PRO nishoni kontrasti va `/tma` GRANDEC brendi tuzatildi va brauzerda qayta tasdiqlandi.
- **Bajarildi**:
  * [x] `pytest tests/test_grandec_8_smart_classroom.py`: 11/11 PASS (SQLite) va PostgreSQL concurrency tekshiruvlari.
  * [x] `pytest tests/test_stage2_stage3_invitations_and_telegram_e2e.py tests/test_stage6_classroom_and_access_policy.py tests/test_stage4_unified_homework.py`: 100% PASS.
  * [x] `pytest tests/test_user_facing_messages.py tests/test_omr_speaking_gamification.py tests/test_integrity_abuse_controls.py`: 100% PASS.
  * [x] `npm --prefix frontend test`: 28/28 PASS.
  * [x] `npm --prefix frontend run lint`: 0 warnings, 0 errors (192 fayl).
  * [x] `npm --prefix frontend run build`: Muammosiz toza Vite ishlab chiqarish yig'masi.
  * [x] Live browser inspection (`/`, `/login`, mobile `/tma`): 0 console errors, 0 failed network requests.
- **Jarayonda**:
  * PR #148 (`feat/grandec-next-8-smart-classroom` -> `feat/grandec-next-7`) yakuniy GitHub CI va Security tekshiruvlari uchun topshirildi.

### 2.97. Rasmiy Versiya v8.0: Smart Classroom, Telegram Super App & Essay Review Center
- **Maqsad**:
  * **Xavfsiz Sinfxona va Aniq O'quvchiga Mo'ljallangan Bir Martalik Taklifnomalar (Phase 1)**:
    - O'qituvchi o'quvchi uchun shaxsiylashtirilgan, bir martalik taklifnoma yarata oladi (`target_student_id`, `max_uses=1`). Boshqa o'quvchi ushbu taklifnomadan foydalana olmaydi.
    - Guruhlarni xavfsiz arxivlash va qayta tiklash (`archive_group`, `restore_group`): arxivlangan guruhga yangi a'zolar qo'shilishi bloklanadi, barcha faol taklifnomalar bekor qilinadi.
    - Guruhni xavfsiz o'chirish (`delete_group_safely`): agar guruhda talabalar, vazifalar, topshiriqlar, esse yoki test urinishlari kabi akademik tarix mavjud bo'lsa, o'chirish qat'iy taqiqlanadi va arxivlash talab etiladi.
    - Guruh mas'uliyatini yangi o'qituvchiga xavfsiz o'tkazish (`transfer_group_teacher`).
    - Sinfxona a'zolari uchun guruhga biriktirilgan testlar mutlaqo bepul (`is_free_classroom_test`), soxta platforma PRO obunalarini generatsiya qilmasdan kanonik sinfxona huquqi ta'minlandi.
  * **Telegram Mini App (TMA 8.0) Super App & Gamifikatsiya (Phase 2)**:
    - 5 ta asosiy tabdan iborat pastki navigatsiya (Bottom Navigation): Bosh sahifa (Home) | Testlar (Tests) | Sinfxona (Classroom) | Reyting (Leaderboard) | Profil (Profile).
    - Universal testlar katalogi: 5 ta toifa chiplari (Barchasi, Mavzuli, Attestatsiya, Full Mock, Milliy Sertifikat, Esselar) va tezkor qidiruv.
    - Test topshirish jarayonida savolni qayta ko'rish bayrog'i (🚩 Flag/Belgilash) va rangli palitrada belgini ko'rsatish.
    - Xususiy va platforma reytingi: O'quv markazi/guruh doirasida to'liq ism, umumiy platforma reytingida esa shaxsiy daxlsizlikni saqlagan holda niqoblangan ko'rinish ("Alisher N.", hech qanday email yoki telefon ko'rinmaydi).
    - Takrorlanmas ta'limiy XP mexanizmi (`EducationalXPEvent`): bir xil test urinishi yoki harakat uchun takroriy XP berilishi bazaviy unikal indeks bilan cheklangan.
  * **Esse Sinfxonasi & Ustoz Tekshiruvi Markazi 8.0 (Phase 3)**:
    - O'quvchi apellatsiya arizasi: "Menimcha, esseyim noto'g'ri baholandi" tugmasi, mezonlar bo'yicha e'tiroz va faol apellatsiya vaqtida takroriy ariza yuborilishining oldini olish.
    - Ustoz tekshiruv markazi (Web va TMA): 12 ta mezon bo'yicha baholarni to'g'rilash, yakuniy bahoni belgilash va ovozli audio sharh (Voice Feedback) yuklash hamda tinglash.
    - Ovozli xabarlar `private_media_response` orqali faqat vakolatli o'quvchi va ustozga xavfsiz uzatiladi.
  * **100% QA Sifat Darvozasi & To'liq Lokalizatsiya**:
    - `frontend/src/i18n/translations.json` ga o'zbek, rus va ingliz tillarida barcha yangi kalitlar kiritilib, 100% simmetriya ta'minlandi.
    - Yangi test to'plami `tests/test_grandec_8_smart_classroom.py` 7/7 (100% PASS).
    - Translation parity va ruxsatlar testlari: 10/10 PASS.
    - Frontend unit testlari: 28/28 PASS; Oxlint: 0 ta xato, 0 ta ogohlantirish (192 ta fayl); Vite production build: muvaffaqiyatli yig'ildi.
- **Bajarildi**:
  * [x] `apps/courses/models.py` & `apps/courses/invitation_service.py`: `target_student`, `status` (`active`, `archived`).
  * [x] `apps/courses/group_service.py`: `archive_group`, `restore_group`, `delete_group_safely`, `transfer_group_teacher`, `get_group_dependencies`.
  * [x] `apps/accounts/models.py` & `apps/accounts/gamification.py`: `EducationalXPEvent` unikal indeks, `award_educational_xp` idempotentligi va niqoblangan platforma reytingi.
  * [x] `apps/essays/models.py` & `apps/essays/services.py`: Apellatsiya jarayoni, 12 mezon baholash, `TeacherReview` ovozli audio fikr (`essays/audio/`).
  * [x] `apps/core/private_files.py`: `essays/audio/` xavfsiz prefiksi.
  * [x] `apps/webapi/views_classroom.py` & `apps/webapi/urls_classroom.py`: Sinfxona API lari.
  * [x] `apps/notifications/bot/handlers.py`: `/sinfxonalarim` komandasi, o'quvchi sinfxona menyusi va bepul kirish tushuntirishlari.
  * [x] `frontend/src/pages/Tma.tsx` & `frontend/src/pages/tma/*`: 5-tab TMA 8.0, ClassroomTab, LeaderboardTab, ProfileTab, TestsTab chiplari, TestFlow 🚩 flag va audio sharh.
  * [x] `frontend/src/pages/Groups.tsx`: Guruhni arxivlash, tiklash va xavfsiz o'chirish tekshiruvi modali.
  * [x] `frontend/src/i18n/translations.json`: UZ, RU, EN tillarida 100% tarjima pariteti.
  * [x] `tests/test_grandec_8_smart_classroom.py`: 7/7 test 100% PASS.
  * [x] `tests/test_user_facing_messages.py` & `tests/test_invitation_concurrency.py`: 10/10 PASS.
  * [x] `npm --prefix frontend test`: 28/28 PASS.
  * [x] `npm --prefix frontend run lint`: 0 xato, 0 ogohlantirish (192 fayl).
  * [x] `npm --prefix frontend run build`: Muvaffaqiyatli ishlab chiqarish yig'masi.
- **Jarayonda**:
  * Barcha test va tekshiruvlar to'liq yakunlandi, PR #148 topshirilishga tayyor.
- **Keyingi qadamlar**:
  * Stacked branch `feat/grandec-next-8-smart-classroom` ni GitHub ga push qilish va `feat/grandec-next-7` ga nisbatan Draft PR #148 ochish.

### 2.96. Rasmiy Versiya v7.1: Release Recovery, Teacher Studio Autosave & Zero-Stale TMA Cache
- **Maqsad**:
  * **Reliz Pipeline Tiklanishi & Kesh Barqarorligi (PR #147 -> `main`)**:
    - GitHub Actions Docker kesh eksportida yuzaga kelgan 504 Gateway Timeout xatosi to'liq tuzatildi. `.github/workflows/build.yml` da `mode=min` rejimiga o'tildi, kesh eksporti `continue-on-error: true` bilan xavfsizlandi va keshsiz zaxira yig'ish (fallback build) ta'minlandi.
    - Qo'lda ishga tushirishda (manual dispatch) CI yashilligini tekshiruvchi himoya va GHCR dagi tasvir butunligini tekshiruvchi `docker buildx imagetools inspect` bosqichi qo'shildi. PR #147 barcha 7 ta CI tekshiruvidan muvaffaqiyatli o'tib, `main` ga birlashtirildi.
  * **Teacher Studio 7.0 & Qoralamalarni Avto-saqlash (Autosave & Draft Recovery)**:
    - Ustoz test yaratish jarayonida (`TeacherStudioEditor.tsx`) brauzer yopilib qolsa yoki sahifa yangilansa, mehnat yo'qolmasligi uchun `localStorage` asosida avto-saqlash va tiklash banneri joriy etildi.
    - Banner orqali qoralama bir bosishda tiklanishi (`Qoralamani tiklash`) yoki rad etilishi (`Rad etish`) mumkin; muvaffaqiyatli serverga saqlanganda yoki chop etilganda kesh avtomatik tozalanadi.
    - Test strukturasini tezkor shakllantirish uchun `[+10]`, `[+20]`, `[+30]`, `[+40]` starter savol generatorlari va Smart Paste da `TEMPLATE_MCQ_20`, `TEMPLATE_MCQ_30` shablonlari qo'shildi.
    - `AnswerMatrix.tsx` da javob kalitlarini tozalash (`Hammasini tozalash`) amali tasdiqlash dialogi bilan kiritildi.
  * **O'quvchi Ish Maydoni 7.0 (Student Workspace)**:
    - Testlar katalogida (`Tests.tsx`) `topic_test` (Mavzuli testlar), `full_mock` (To'liq mock), va `classroom_quiz` (Darslik testlari) universal toifa filtrlari qo'shildi.
    - Kartalarda toifa nishonlari, vaqtsiz testlar uchun `Cheklovsiz` ko'rsatkichi va bepul sinfxona testlari uchun `Guruh testi (Bepul)` ajratuvchi yorlig'i o'rnatildi.
  * **Telegram Mini App 7.0 & Dinamik Holat Imzoli Kesh (Zero-Stale Cache)**:
    - `apps/telegram_app/views.py` dagi statik foydalanuvchi keshi dinamik holat imzosi (`_tma_user_cache_key`) bilan almashtirildi: foydalanuvchining faol guruhlari, uy vazifalari ID lari, PRO holati, roli va global test versiyasi birlashtirildi.
    - O'quvchi guruhdan chiqarilganda yoki `Test.save()` orqali test arxivlanganda/o'zgartirilganda 0ms ichida barcha keshlar o'z-o'zidan bekor bo'lishi kafolatlandi.
  * **To'liq Lokalizatsiya & 100% QA Sifat Darvozasi**:
    - `frontend/src/i18n/translations.json` ga o'zbek, rus va ingliz tillarida 17 ta yangi kalit kiritilib, 100% simmetriya (3 388 ta kalit) saqlab qolindi.
    - `tests/test_tma_tests_access_policy_7.py` orqali TMA kirish siyosati va kesh bekor bo'lishi to'liq qamrab olindi (100% PASS).
    - Frontend unit testlari: 28/28 PASS; Oxlint: 0 ta xato, 0 ta ogohlantirish (188 ta fayl); Vite production build: muvaffaqiyatli yig'ildi.
- **Bajarildi**:
  * [x] PR #147 (`fix(ci): make docker cache export nonfatal and enforce verified commit builds`) `main` ga birlashtirildi.
  * [x] `TeacherStudioEditor.tsx`: Starter bloklar, Smart Paste 20/30, va qoralama tiklash banneri.
  * [x] `AnswerMatrix.tsx`: "Hammasini tozalash" amali.
  * [x] `Tests.tsx`: Universal toifa chiplari, vaqtsiz test va sinfxona nishonlari.
  * [x] `apps/telegram_app/views.py`: Dinamik holat imzoli kesh (`_tma_user_cache_key`).
  * [x] `apps/tests/models.py`: `Test.save()` da global test keshini bekor qilish.
  * [x] `frontend/src/i18n/translations.json`: 3 388 ta kalit bo'yicha 100% tarjima pariteti.
  * [x] `tests/test_tma_tests_access_policy_7.py`: 5 ta test 100% PASS.
  * [x] `tests/test_user_facing_messages.py`: 6 ta test 100% PASS.
  * [x] `npm --prefix frontend test`: 28 ta test 100% PASS.
  * [x] `npm --prefix frontend run lint`: 0 xato, 0 ogohlantirish (188 fayl).
  * [x] `npm --prefix frontend run build`: Muammosiz toza yig'ma.
  * [x] **GitHub Actions CI (PR #146, commit `c8a2152`)**: ALL 7 CHECKS GREEN (PostgreSQL 5m38s, Pytest/Django 8m21s, Browser regressions 1m50s, Build 25s, Lint 22s, security 30s, automerge 6s).
- **Jarayonda**:
  * PR #146 loyiha egasi ko'rib chiqishi va qabul qilishi uchun to'liq tayyor.
- **Keyingi qadamlar**:
  * PR #146 ni `main` ga birlashtirish va keyingi rejalashtirilgan takomillashtirishlarni davom ettirish.
- **Muhim qarorlar**:
  * GitHub Actions kesh eksporti xatosi butun relizni to'xtatib qo'ymasligi uchun fallback build mexanizmi saqlanadi.
  * O'quvchi guruhdan chiqarilganda keshning eski holatda qolishi mutlaqo taqiqlandi (dinamik holat imzosi orqali nol kechikish).
  * Qoralamalar brauzerda faqat avtorizatsiyalangan ustoz sessiyasi doirasida xavfsiz saqlanadi va serverga muvaffaqiyatli yuklangach tozalanadi.


### 2.95. Rasmiy Versiya v6.3: Autonomous Improvement & UI/UX Polish (Ustoz va O'quvchi Tajribasi Mukammalligi)
- **Maqsad**:
  * **Ustoz Tajribasi va Boshqaruv Qulayligi**:
    - `TeacherDashboard.tsx` boshqaruv paneliga yangi o'quvchilarning kutayotgan so'rovlari (`pending_join_requests`) bo'limi kiritildi — ustoz 1 ta bosishda o'quvchini tasdiqlashi (`Tasdiqlash ✓`) yoki rad etishi mumkin.
    - Asosiy amallar paneliga (Action Hub) 5-amal sifatida to'g'ridan-to'g'ri **Test Studiyasi va Smart Builder** (`/teacher/studio`) kiritildi.
    - Desktop yon menyusi (`Layout.tsx`) va mobil menyuda (`MobileNavDrawer.tsx`) dublikat `/teacher` va `/dashboard` havolalari tozalanib, to'g'ridan-to'g'ri kurs to'lovlari (`/teacher/finance`) ulandi.
  * **O'quvchi Tajribasi va Sinfxona Kirish Huquqi**:
    - Guruhga taklif kodi yoki havola orqali qo'shilishda (`JoinGroup.tsx`) ham to'g'ridan-to'g'ri a'zolik, ham ustoz tasdig'i talab etiladigan holat (`REQUESTED` / `pending_approval`) uchun tushunarli holat kartasi va yo'naltirish qo'shildi.
    - Test tafsilotlari (`TestDetail.tsx`) sahifasida auditoriya rejimi belgilari (`GROUP_ONLY`, `GROUP_AND_SUBSCRIBERS`, `SUBSCRIBERS_ONLY`, `PUBLIC_FREE`) aniq ko'rsatilib, sinfxona a'zolari bepul kirish huquqiga ega ekanligi yorlig'i bilan boyitildi.
    - Guruh sahifasida (`StudentGroupDetail.tsx`) yakunlangan test natijalariga o'tish linki tozalandi.
  * **Frontend API va Kompilyator Tozaligi**:
    - `frontend/src/lib/api.ts` ga to'liq `ClassroomApi` mijozi qo'shildi (overview, join requests, review, invitations, student join, check test access).
    - Oxlint React Compiler qoidalari bo'yicha barcha 8 ta ogohlantirish (purity, ref access during render, cascading render effect) 100% bartaraf etildi (0 warnings, 0 errors).
    - `uz`, `ru`, `en` tillarida tarjimalar to'liq paritetga keltirildi (`join_request_submitted`, `join_request_pending_desc`).
- **Bajarildi**:
  * [x] `frontend/src/lib/api.ts`: `ClassroomApi` qo'shildi.
  * [x] `TeacherDashboard.tsx`: Kutilayotgan so'rovlar kartasi va Test Studiyasi 5-amali qo'shildi.
  * [x] `Layout.tsx` va `MobileNavDrawer.tsx`: Navigatsiya optimallashdi, to'lovlar ulandi.
  * [x] `JoinGroup.tsx`: So'rov yuborilgan holat va tasdiqlash yo'riqnomasi qo'yildi.
  * [x] `TestDetail.tsx`: Auditoriya rejimi belgilari va sinfxona kirish yorliqlari boyitildi.
  * [x] `AssignDialog.tsx`, `ScoreCardModal.tsx`, `ScanOMR.tsx`, `Landing.tsx`, `Dashboard.tsx`: Oxlint tozaligi (0 warning, 0 error).
  * [x] `npm --prefix frontend run lint`: 0 warnings, 0 errors (188 fayl).
  * [x] `npm --prefix frontend test`: 28 passed, 0 failed (100% PASS).
  * [x] `npm --prefix frontend run build`: 0 xato, toza ishlab chiqarish yig'masi (built in 2.34s).
  * [x] `pytest tests/test_user_facing_messages.py`: 6 passed, 0 failed.
  * [x] `pytest tests/test_stage6_classroom_and_access_policy.py tests/test_stage2_stage3_invitations_and_telegram_e2e.py`: 16 passed, 0 failed.
  * [x] `python manage.py check`: 0 issues.
  * [x] `ruff check apps/ tests/`: All checks passed.
  * [x] `GitHub Actions CI (Run 45394763775, commit 2f5616d)`: ALL 5 JOBS GREEN (PostgreSQL, Pytest/Django, Lint, Build, Browser).
  * [x] `GitHub Actions Security (Run 45394763700)`: PASS (40s).
  * [x] `GitHub Actions Automerge (Run 45394756826)`: PASS (3s).
- **Jarayonda**:
  * Yakuniy reliz auditi to'liq yakunlandi.
- **Keyingi qadamlar**:
  * PR #145 loyiha egasi tomonidan ko'rib chiqilib, rasmiy merge va manual deployment qilinishi mumkin.

### 2.94. Rasmiy Versiya v6.2: Universal Test Types, Group Approval Workflow & Multi-Center Isolation (PR #145 Yakuniy Qism)
- **Maqsad**:
  * **Universal Test Kategoriyalari va Vaqt Boshqaruvi (Stage 1)**:
    - 5 ta asosiy test toifasi: `topic_test` (Mavzulashtirilgan test), `attestation` (Attestatsiya tayyorgarligi), `full_mock` (Full Mock), `national_cert` (Milliy sertifikat practice), va `classroom_quiz` (Oddiy darslik quiz). Fan va toifa bir-biridan mustaqil tanlanishi ta'minlandi.
    - Server-avtoritar vaqt siyosati: Timed (vaqt cheklovi bilan) va Untimed (vaqt cheklovisiz). Vaqtsiz testlar hech qachon 0 soniyada avto-submit bo'lib ketmaydi (`TakeTest.tsx` xavfsizlik cheklovi).
    - Rejali mavjudlik: `available_from` va `available_until` rejalashtirish parametrlari.
  * **Avtomatlashtirilgan Guruh Taklifnomalari va Tasdiqlash Tizimi (Stage 2)**:
    - Ustoz tomonidan taklif havolalari, xavfsiz tokenlar, 6 xonali taklif kodlari va Telegram deep linklar (`t.me/<bot>?start=join_<token>`).
    - Agar `requires_approval=True` bo'lsa, o'quvchi qo'shilish so'rovi (`GroupJoinRequest`) yuboradi, ustozga `JOIN_REQUEST_SUBMITTED` xabarnomasi Outbox ga tushadi.
    - Ustoz tasdiqlaganda (`review_join_request(approved=True)`) o'quvchiga `JOIN_REQUEST_APPROVED` boradi, a'zolik tarixi (`GroupMembershipHistory`) to'liq yoziladi.
    - Rad etilganda `JOIN_REQUEST_REJECTED` boradi. Guruh sig'imi (`max_students`), token muddati tugashi va bekor qilish to'liq himoyalangan.
  * **Telegram Bot & Mini App To'liq Real-Backend Integratsiyasi (Stage 3)**:
    - Real Django backend xizmatlari va test ma'lumotlar bazasi orqali to'liq E2E sikl: Taklifnoma -> Telegram guruhiga bildirishnoma -> TMA orqali test boshlash -> javoblarni saqlash -> refresh/resume -> submit -> DB da haqiqiy `Result` yaratilishi -> Ustoz veb vedomostida (`/api/tests/<id>/gradebook/`) va botda 100% bir xil natija ko'rinishi.
    - Tashqi Telegram HTTP transporti testlarda mock qilindi. Qayta bosilgan callbacklar (replayed callbacks) va xatoliklar qat'iy ushlandi.
  * **Smart Test Builder 7.0 (Stage 4)**:
    - DOCX, PPTX, XLSX, CSV, TXT, matnli PDF va Smart Paste orqali savollarni import qilish, 10/20/30/40 starter shablonlar, takroriy savollarni aniqlash va javob kalitlari matritsasi.
  * **Admin Test Auditoriya Auditi (Stage 5)**:
    - Panelda (`/panel/tests`) auditoriya auditi modali: eski ommaviy testlarni ko'rib chiqish va bir bosishda xavfsiz `GROUP_ONLY` rejimiga o'tkazish (`POST /api/v1/panel/tests/visibility-audit/apply/`).
  * **Multi-Center Izolyatsiyasi (Stage 6)**:
    - Ikkita o'quv markazida bir xil guruh nomi ("Ona tili Intensive") va bir xil fan ("uzbek") bo'lganda ham talabalar ro'yxati, testlar, vazifalar, davomat sessiyalari, baholash vedomostlari va moliyaviy hisobotlar o'rtasida 100% tenant izolyatsiyasi ta'minlandi.
- **Bajarildi**:
  * [x] **Backend & Modellar**:
    - `apps/tests/models.py`: `assessment_category`, `is_timed`, `available_from`, `available_until` qo'shildi (migratsiya `0024_test_assessment_category_test_available_from_and_more.py`).
    - `apps/notifications/models.py`: `JOIN_REQUEST_SUBMITTED`, `JOIN_REQUEST_APPROVED`, `JOIN_REQUEST_REJECTED`, `GROUP_WELCOME` hodisalari qo'shildi (migratsiya `0016_alter_outboxmessage_event.py`).
    - `apps/notifications/outbox.py`: Join request va group welcome render funksiyalari to'g'rilandi.
    - `apps/notifications/bot/group_assistant.py`: `review_join_request` uchun `ValidationError` va `ValueError` ushlanib, qayta bosilgan callbacklarda xatoliksiz javob qaytarish ta'minlandi.
    - `apps/courses/invitation_service.py`: `select_for_update()` qator qulflashi va `F("uses_count") + 1` shartli atomik yangilanishi orqali konkurent poygalar (race conditions), ortiqcha a'zolik va takroriy bildirishnomalar bartaraf etildi.
    - `apps/tests/admin_test_service.py`: Auditoriya auditi faqat guruhga cheklash (`GROUP_ONLY` / `GROUP_AND_SUBSCRIBERS`) bilan chegaralandi, shaxsiy testlarni ommaviy qilib yuborish xavfi yo'qotildi.
    - `apps/tests/views.py`: `TestGradebookView` da `students` va `ranking` ikkalasi ham taqdim etildi.
  * [x] **Frontend & UI/UX**:
    - `frontend/src/i18n/translations.json`: 5 ta yetishmayotgan kalit (`all_categories`, `filter_by_category`, `panel_visibility_audit`, `panel_visibility_audit_desc`, `panel_visibility_audit_title`) `uz`, `ru`, `en` lug'atlariga kiritildi.
    - `TeacherStudioEditor.tsx`, `TeacherStudio.tsx`, `Tests.tsx`, `TakeTest.tsx`: 5 ta test toifasi, untimed nazorat, schedule availability va uz/ru/en lokalizatsiya to'liq kiritildi.
    - `PanelTests.tsx`: Auditoriya auditi tugmasi va ommaviy testlarni `GROUP_ONLY` ga o'tkazuvchi modal qo'shildi.
    - `TakeTest.tsx`: Vaqtsiz testlar uchun auto-submit himoyasi qo'yildi.
  * [x] **Testlar & QA**:
    - `tests/test_user_facing_messages.py`: 6 ta test 100% PASS (translation parity to'liq yashil).
    - `tests/test_invitation_concurrency.py`: 4 passed, 3 skipped (PostgreSQL row-locks), 0 failed.
    - `tests/test_stage2_stage3_invitations_and_telegram_e2e.py`: 9 ta test 100% PASS.
    - `tests/test_stage6_identical_group_multi_center_isolation.py`: 5 ta test 100% PASS.
    - Core regression suite: 104 ta test PASS, 4 ta skipped, 0 ta xato.
    - `python manage.py check`: 0 issues.
    - `python manage.py makemigrations --check --dry-run`: No changes detected.
    - `ruff check apps/ tests/`: All checks passed.
    - `npm --prefix frontend test`: 28 ta test 100% PASS.
    - `npm --prefix frontend run build`: 0 xato, 6.17s da build bo'ldi.
    - **GitHub Actions CI (Run 45234643306, commit `0313b2b`)**:
      * Test (PostgreSQL): 2001 passed, 0 failed (100% PASS).
      * Test (Pytest & Django): 100% PASS.
      * Lint (Backend & Frontend): PASS.
      * Browser regressions: PASS.
      * Build (Frontend & Verification): PASS.
      * Security (Run 45234643157): PASS.
      * Automerge (Run 45234638553): PASS.
- **Jarayonda**:
  * Barcha vazifalar to'liq yakunlandi.
- **Keyingi qadamlar**:
  * PR #145 loyiha egasi tomonidan ko'rib chiqilib, rasmiy merge qilinishi mumkin.
- **Muhim qarorlar**:
  * Vaqtsiz testlar topshirilayotganda 0 soniya taymer avtomatik tarzda testni yakunlab yubormaydi.
  * Guruh a'zolariga soxta PRO obunasi berilmaydi, faqat o'sha guruhga biriktirilgan darslik testlar bepul bo'ladi.
  * Rasmiy production deployment faqat manual trigger (`workflow_dispatch`) orqali bo'ladi, avtomatik deploy o'chirilgan.

### 2.93. Rasmiy Versiya v6.0: Teacher Classroom, Group Invitations & Premium Test Access
- **Maqsad**:
  * **Yagona Kirish Siyosati (`resolve_test_access`)**: Ustoz o'z guruhiga mavzuli testlar, attestatsiya mashqlari yoki to'liq mock imtihonlarni biriktirganda, vakolatli guruh a'zolari testni alohida PRO/Premium obunasiz topshira olishi (`is_classroom_entitlement=True`, tijorat kvotasi `consumes_quota=False`).
  * **To'rtta Auditoriya Rejimi (`audience_mode`)**:
    - `GROUP_ONLY`: Faqat biriktirilgan guruh o'quvchilari (Classroom). Tashqi obunachilar ham bloklanadi (`DENIED_GROUP_ONLY`).
    - `GROUP_AND_SUBSCRIBERS`: Guruh o'quvchilari bepul (0 kvota) + platforma PRO/Premium obunachilari (tijorat kvotasi doirasida).
    - `SUBSCRIBERS_ONLY`: Faqat pullik PRO katalogi. Guruhga aloqador bo'lmagan erkin o'quvchilar uchun to'lov devori (`DENIED_SUBSCRIPTION_REQUIRED`).
    - `PUBLIC_FREE`: Barcha uchun ochiq va bepul diagnostika testlari.
  * **Xavfsiz Guruh Taklifnomalari va To'g'ridan-to'g'ri Qo'shilish**:
    - Xavfsiz token va 6 xonali alfanumerik taklif kodlari (`GroupInvitation`).
    - Amal qilish muddati (`expires_at`), maksimal foydalanish soni (`max_uses`), bekor qilish (`is_revoked`) va tokenni yangilash (rotate).
    - Guruh sig'imi nazorati (`max_students`, to'lganda ortiqcha ulanishlarni bloklash).
    - Ustoz tasdig'i talab etiladigan rejim (`requires_approval=True`, `GroupJoinRequest` - PENDING, APPROVED, REJECTED).
    - Telegram bot `/start grp_<token_or_code>` chuqur havola (deep link) integratsiyasi.
  * **Haqiqiy Billing va Tarixiy Natijalar Daxlsizligi**:
    - Guruhga qo'shilish hech qachon soxta PRO obunani yoqmaydi va yolg'on to'lov (`PAID`) statusini yaratmaydi (to'lov holati `DUE_SOON`, oxirgi to'lov sanasi `None`).
    - Guruhdan chiqarilgan o'quvchining o'tmishdagi natijalari (`Result`, `TestAttempt`) butunligicha saqlanadi, faqat kelajakdagi yangi urinishlar cheklanadi.
  * **Classroom API va Webhooklar**:
    - Ustoz kabineti: `/api/classroom/teacher/overview/`, `/api/classroom/teacher/groups/<id>/`, `/api/classroom/teacher/invitations/create/`, `/api/classroom/teacher/assign-test/`, `/api/classroom/teacher/join-requests/`.
    - O'quvchi portali: `/api/classroom/student/join/`, `/api/classroom/student/my-groups/`.
    - Test oldidan kirish huquqini tekshirish: `/api/classroom/tests/<id>/access/`.
- **Bajarildi**:
  * [x] **Backend & Modellar**:
    - `apps/courses/models.py`: `StudentGroup.max_students`, `GroupInvitation`, `GroupJoinRequest` modellari yaratildi.
    - `apps/tests/models.py`: `Test.AudienceMode` (`GROUP_ONLY`, `GROUP_AND_SUBSCRIBERS`, `SUBSCRIBERS_ONLY`, `PUBLIC_FREE`), `TestAttempt.access_source`, `is_classroom_entitlement`, `classroom_group`, `classroom_assignment` maydonlari qo'shildi.
    - Migratsiyalar: `apps/courses/migrations/0017_studentgroup_max_students_groupinvitation_and_more.py` va `apps/tests/migrations/0022_test_audience_mode_testattempt_access_source_and_more.py` yaratildi va bazaga qo'llanildi.
  * [x] **Xizmatlar va Integratsiya**:
    - `apps/tests/access_policy.py`: To'liq `resolve_test_access` funksiyasi va `TestAccessDecision` klassi yozildi.
    - `apps/courses/invitation_service.py`: Taklifnoma yaratish, token aylantirish, bekor qilish, qo'shilish va tasdiqlash jarayonlari amalga oshirildi.
    - `apps/courses/group_service.py`: Guruh sig'imi tekshiruvi, to'lov holatini `DUE_SOON` deb belgilash va soxta PRO yorliqlarini yo'qotish to'liq ta'minlandi.
    - `apps/tests/services.py`: `StartAttemptService.start_attempt` da `resolve_test_access` tekshiruvi qo'yildi, klassrum urinishlariga tijorat kvotasi sarflanmaydi.
    - `apps/tests/visibility.py`: Faqat biriktirilgan guruhlarga ko'rsatish filtri qat'iylashtirildi (boshqa guruhlarga sizish oldi olindi).
    - `apps/telegram_app/test_api.py`: TMA orqali boshlanadigan testlarda ham `resolve_test_access` va klassrum huquqi integratsiya qilindi.
    - `apps/notifications/bot/handlers.py`: `/start grp_<token_or_code>` deep link orqali Telegram botdan bir bosishda guruhga qo'shilish ulandi.
  * [x] **Klassrum API Endpoints**:
    - `apps/webapi/views_classroom.py` va `apps/webapi/urls_classroom.py`: Ustoz kabineti, vazifa biriktirish wizardi, o'quvchi portali va preflight kirish tekshiruvi endpointlari yaratildi.
    - `config/urls.py` va `apps/webapi/urls.py` ga integratsiya qilindi.
  * [x] **Frontend & Lokalizatsiya**:
    - `frontend/src/pages/TestDetail.tsx` va `frontend/src/pages/Tests.tsx`: `DENIED_GROUP_ONLY` holatida noo'rin paywall ko'rsatish o'rniga aniq tushuntirish berildi, klassrum testlari qulflanmagan holatda taqdim etildi.
    - `frontend/src/i18n/translations.json`: `classroom_*` kalitlari `uz`, `ru`, `en` tillarida to'liq simmetrik kiritildi.
  * [x] **Testlar & QA**:
    - `tests/test_stage6_classroom_and_access_policy.py`: 7 ta test 100% PASS.
    - `tests/test_stage5_telegram_group_and_exam_platform.py`: 10 ta test 100% PASS.
    - `tests/test_stage4_unified_homework.py`: 11 ta test 100% PASS.
    - `tests/test_admin_test_control_center.py`: 8 ta test 100% PASS.
    - `python manage.py check`: 0 issues.
    - `python manage.py makemigrations --check --dry-run`: 0 missing migrations.
    - `ruff check`: All checks passed.
    - `npm test`: 28 ta test 100% PASS.
    - `npm run build`: 0 errors.
- **Jarayonda**:
  * Git commit va Draft PR yaratish.
- **Keyingi qadamlar**:
  * Draft PR ni upstream ga taqdim etish.
- **Muhim qarorlar**:
  * Guruh a'zosi bo'lish o'quvchiga umumiy PRO obunani bermaydi, faqat o'sha ustoz biriktirgan test va vazifalarni bepul topshirish huquqini beradi.
  * Guruhga qo'shilgan o'quvchiga yolg'on o'tgan to'lov sanasi qo'yilmaydi, `last_payment_date=None` va `payment_status=DUE_SOON` bo'ladi.
  * Guruhdan o'quvchi chiqarilganda uning avvalgi test natijalari o'chirilmaydi yoki buzilmaydi, faqat keyingi yangi urinishlar cheklanadi.

### 2.92. Rasmiy Versiya v5.0: Telegram Group Bot 5.0, Mini App 5.0, Universal Exam Platform & Scoring Integrity
- **Maqsad**:
  * **Telegram Group Bot 5.0**: Guruhlar uchun pinned-style doimiy menyu (`GRANDEC | Guruh boshqaruvi`) va 8 ta inline amal (Bugungi vazifalar, Faol testlar, Dars jadvali, Davomat, Guruh progressi, Ixtiyoriy reyting, Mini App, Ustoz bilan bog'lanish). Guruhni xavfsiz uzish (`/uzish`, `/unlink_group`).
  * **Doimiy (Persistent) Kunlik Davomat**: Xotiraga (`context.bot_data`) bog'liq bo'lmagan, `AttendanceSession` (DRAFT) va `AttendanceRecord` asosida ma'lumotlar bazasida tranzaksiyaviy saqlanuvchi, bot qayta ishga tushganda yoki uzilganda ham ma'lumotlarni saqlab qoluvchi to'liq davomat arxitekturasi. Guruh o'quvchisi tasdiqlangach `mark()` orqali qayd etiladi. Ustoz yakunlashidan oldin ko'rib chiqish (`grp_att_rev_`) va yakunlash (`grp_att_fin_` - belgilanmaganlarni ABSENT qilish). O'quvchilarning shaxsiy ma'lumotlari va sabablari ommaviy guruhga chiqarilmaydi (faqat umumiy sonlar).
  * **Ustoz va Admin Bot Workspaces 5.0**: `/ustoz` (Guruhlarim, Test yaratish, Test yuborish, Davomat, Natijalar, Live monitoring, Eslatmalar, Sozlamalar) va `/admin` (Tenant-scoped: Platform admin vs O'quv markazi admini, Markazlar, Ustozlar, Guruhlar, Testlar, Hisobotlar, Xavfsizlik, Sozlamalar).
  * **Universal Test & Imtihon Rejimlari**: Fan, baholash maqsadi, vaqt siyosati (TIMED - qolgan soniyalar hisobi; UNTIMED - vaqt chegarasisiz, 0 soniyada majburiy topshirish yo'q), urinishlar va qayta aloqa siyosati.
  * **Rasch va Standart Baholash Yaxlitligi**: Dinamik vaznli mashq rejimi (mashq deb aniq belgilangan, xom ballni saqlaydi, o'tmishdagi talabalar natijalarini hech qachon o'zgartirmaydi) va Tasdiqlangan Rasch IRT rejimi (kamida 30 ta namuna talab qiladi, aks holda "Kalibratsiya talab qilinadi" qaytaradi).
  * **Telegram Mini App 5.0 & Test Runner**: `frontend/src/pages/tma/TestFlow.tsx` taymer defekti (vaqt chegarasiz testlarda 0 soniyada avtomatik topshirilish nuqsoni) to'liq bartaraf etildi.
  * **To'liq Lokalizatsiya**: `frontend/src/i18n/translations.json` da `uz`, `ru`, `en` tillari to'ldirildi.
- **Bajarildi**:
  * [x] **Backend & Bot Arxitekturasi**:
    - `apps/notifications/bot/group_assistant.py`: Doimiy DB sessiyasi (`_db_get_or_create_open_attendance`), atomik qayd etish (`_db_mark_student_present`), xavfsiz yakunlash (`_db_finalize_session`), 8 amalli guruh menyusi (`_build_group_menu_keyboard`, `_render_group_menu`, `group_menu_command`), guruhni uzish (`cmd_unlink_group`), ustoz kabineti (`ustoz_menu_command`, `_build_teacher_workspace_keyboard`), admin kabineti (`admin_bot_menu_command`, `_build_admin_workspace_keyboard`), xavfsiz callback dispetcheri (`group_assistant_callback_dispatcher`).
    - `apps/notifications/bot/handlers.py`: Yangi guruh va boshqaruv komandalari hamda callback naqshlari ro'yxatga olindi.
    - `apps/tests/rasch_engine.py`: Tarixiy natijalar daxlsizligi (`recalculate_test_rasch`), Mashq rejimi (`(Mashq)`) va kalibratsiya hajmi tekshiruvi.
    - `apps/telegram_app/test_api.py`: `tma_test_start_view` javobida `is_timed` bayrog'i va `remaining_seconds` aniq uzatilishi.
  * [x] **Frontend & Mini App**:
    - `frontend/src/pages/tma/TestFlow.tsx`: Vaqt chegarasiz testlarda taymer qat'iy to'xtatildi, 0 soniyadagi avto-topshirish yo'qotildi, UI da "Vaqt chegarasiz" ko'rsatilishi.
    - `frontend/src/pages/tma/api.ts`: `TmaTestStart` interfeysiga `is_timed` maydoni kiritildi.
    - `frontend/src/i18n/translations.json`: TMA uchun kerakli barcha tarjimalar `uz`, `ru`, `en` qo'shildi.
  * [x] **Testlar & QA**:
    - `tests/test_stage5_telegram_group_and_exam_platform.py`: 10 ta test 100% PASS.
    - `tests/test_admin_test_control_center.py` va `tests/test_teacher_telegram_assignment.py`: barcha testlar PASS.
    - `python manage.py check`: 0 issues.
    - `python manage.py makemigrations --check --dry-run`: 0 missing migrations.
    - `ruff check`: 0 lint errors.
    - `npm test`: 28 ta test 100% PASS.
    - `npm run build`: 0 errors.
- **Jarayonda**:
  * Git commit va Draft PR yaratish.
- **Keyingi qadamlar**:
  * Draft PR ni tekshirish va birlashtirishga tayyorlash.
- **Muhim qarorlar**:
  * Davomat ma'lumotlari bot xotirasida emas, to'g'ridan-to'g'ri `AttendanceSession` va `AttendanceRecord` modellarida saqlanadi, bu bot qayta yoqilganda ham uzluksizlikni ta'minlaydi.
  * O'quvchilarning shaxsiy davomat sabablari umumiy guruhga emas, faqat ustozning shaxsiy chatiga yuboriladi.
  * Vaqti belgilanmagan testlar hech qachon taymer bo'yicha o'z-o'zidan yakunlanmaydi.

### 2.91. Rasmiy Versiya v4.1: Admin Test Control Center 4.0 + Telegram Bot 4.0 + Unified Homework Engine Sync
- **Maqsad**:
  * `/panel/tests` boshqaruv markazini xavfsiz va samarali qilish: ko'p darajali qidiruv va filterlar (`q`, `status`, `subject`, `creator`), umumiy ko'rsatkichlar (Total, Published, Draft, Archived, Attempted), xavfsiz o'chirish (urinishlar, natijalar yoki faol vazifalar mavjud bo'lsa 409 Conflict bilan bloklash), ommaviy amallar (arxivlash, tiklash, qoralamalarni tozalash, JSON eksport, oldindan ko'rish bilan xavfsiz o'chirish) va Django admin audit jurnali (`LogEntry`).
  * Telegram Bot 4.0 arxitekturasi va UX optimizatsiyasi: Mavjud `python-telegram-bot` asosida qadamlar sonini kamaytirish (~4-5 tapda uy vazifasi berish: Vazifa yuborish ➔ Guruh ➔ Nashr qilingan test ➔ Muddat ➔ Tasdiqlash). O'quvchi uchun: "Mening vazifalarim" ➔ Kutilayotgan vazifalar ➔ Mini App / Web Runner / Telegram Quiz. Chat spamsiz `edit_message_text` va qaytish tugmalari.
  * Bot Test Engine: Faqat nashr qilingan (`status="published"`, `is_active=True`) testlarni taqdim etish; murakkab testlarni (IELTS/CEFR/bo'limli/audio/insho) Mini App yoki Web Runnerga yo'naltirish; boshlangan urinishlarni davom ettirish (`resume`); to'g'ri javoblarni callback data orqali sizib chiqishini to'liq bartaraf etish.
  * Ustoz vazifa integratsiyasi: Unified Homework Engine (`create_unified_homework`) bilan sinxronizatsiya va boshqa guruhga tegishli testlarni buzishning oldini olish.
- **Bajarildi**:
  * [x] **Backend & Xizmatlar**:
    - `apps/tests/admin_test_service.py`: `get_scoped_tests_queryset` (Platform Admin, Center Admin, Ustoz huquqlari bo'yicha RBAC izolyatsiya), `annotate_test_metrics`, `calculate_test_stats`, `check_safe_deletion`, `duplicate_test` (bo'limlar, matnlar, savollar va variantlarni nusxalash), `archive_test`, `restore_test`, `unpublish_test`, `preview_bulk_action`, `execute_bulk_action`.
    - `apps/webapi/views_panel.py`: `tests_view` qidiruv, filter, paginatsiya va statistika bilan boyitildi; `test_detail_view` DELETE uchun `check_safe_deletion` va 409 Conflict tekshiruvi; `test_duplicate_view`, `test_archive_view`, `test_restore_view`, `test_unpublish_view`, `test_bulk_preview_view`, `test_bulk_view`.
    - `apps/tests/admin.py`: Django Admin uchun `archive_selected_tests`, `restore_selected_tests` va `delete_model` xavfsizlik to'sig'i.
    - `apps/tests/management/commands/purge_all_tests.py`: Production va avtomatlashtirilgan muhitda testlarni o'chirishni qat'iy taqiqlovchi xavfsizlik to'sig'i qo'yildi.
  * [x] **Telegram Bot 4.0 & Homework Integratsiyasi**:
    - `apps/notifications/bot/quiz.py`: Faqat `published` va `is_active=True` testlarni ishga tushirish; murakkab testlarni (bo'limlar, matnlar, audio, non-MCQ) aniqlab, Mini App (`/tma/#/tests/:id`) yoki Web Runner (`/take-test/:id`) ga havola berish; boshlangan `TestAttempt` ni qayta ishlash (`resume`); course mavjud bo'lmaganda xatolikni oldini olish.
    - `apps/notifications/bot/teacher_assignments.py`: Unified Homework Engine (`create_unified_homework`) orqali `Homework` yaratish; boshqa guruhga biriktirilgan testni buzishni taqiqlash.
    - `apps/notifications/bot/handlers.py`: Reply va inline klaviaturalarga "📚 Mening vazifalarim" va "📤 Vazifa yuborish" (`tassign_quick`) qo'shildi.
  * [x] **Frontend & UI (`frontend/src/pages/PanelTests.tsx`, `api.ts`, `translations.json`)**:
    - `PanelTests.tsx`: Statistika kartalari (Total, Published, Draft, Archived, Attempted), qidiruv va filter paneli, ommaviy amallar paneli (Arxivlash, Tiklash, Qoralamani tozalash, JSON eksport, Xavfsiz o'chirish), `BulkPreviewModal` (himoyalangan va ta'sirlangan testlarni ko'rsatuvchi modal), nusxalash/arxivlash/tiklash tugmalari.
    - `api.ts`: Barcha yangi panel test API chaqiruvlari.
    - `translations.json`: `uz`, `ru`, `en` tillarida 100% lokalizatsiya.
  * [x] **Testlar & QA**:
    - `tests/test_admin_test_control_center.py`: 8 ta keng qamrovli test 100% PASS.
    - `tests/test_teacher_telegram_assignment.py`: 4 ta test PASS, 1 ta skipped (PG-only lock).
    - `python manage.py check`: 0 issues.
    - `python manage.py makemigrations --check --dry-run`: 0 missing migrations.
    - `ruff check`: 0 lint errors.
    - `npm test`: 28 ta test 100% PASS.
    - `npm run build`: 0 errors (4.71s muvaffaqiyatli build).
- **Jarayonda**:
  * Hujjatlar va test natijalarini qayd etish, git commit va Draft PR yaratish.
- **Keyingi qadamlar**:
  * Draft PR tekshiruvi va keyingi bosqichlar (O'quvchi dashboard vidjetlari, guruh trendlari).
- **Muhim qarorlar**:
  * Test bazada urinishlar, natijalar yoki faol uy vazifalariga ega bo'lsa, uni o'chirish qat'iyan taqiqlanadi (409 Conflict qaytariladi); faqat ishlatilmagan qoralamalar o'chirilishi mumkin.
  * Telegram botida to'g'ri javob kalitlari hech qachon `callback_data` ichida yuborilmaydi (xavfsizlik kafolati).
  * Production muhitida `purge_all_tests` buyrug'i mutlaqo ishga tushirilmaydi.

### 2.90. Rasmiy Versiya v3.0: Stage 4 — Unified Homework Engine & Student Portal
- **Maqsad**:
  * Uy vazifalarini xavfsiz bekor qilish (soft-cancellation), testlar xavfsizligini ta'minlash (boshqa ustozning yoki DRAFT testlarini o'g'irlashni taqiqlash), ko'p guruhli test biriktirishda `assigned_group` ni buzmaslik va tranzaksion yaxlitlik.
  * Universal vazifa arxitekturasi: Testlar, Esselar, Lug'at to'plamlari, Dars topshiriqlari va maxsus yozma vazifalarni guruhga yoki yakka tartibda o'quvchiga biriktirish.
  * O'quvchi portali va "Mening vazifalarim" sahifasini ishlab chiqish, avtomatik saqlash, topshirish va natijalarni ko'rish.
- **Bajarildi**:
  * [x] **Backend & Modellar**:
    - `Homework` va `HomeworkSubmission` modellariga `cancelled_at`, `cancelled_by`, `assigned_student`, `content_type`, `vocabulary_pack`, `lesson`, `time_limit_minutes`, `max_attempts`, `idempotency_key` maydonlari qo'shildi (`0015_homework_cancelled_at_homework_cancelled_by_and_more.py`).
    - `apps/courses/homework_service.py`: `create_unified_homework`, `cancel_teacher_homework`, `derive_submission_status`, `start_student_homework`, `save_student_homework_progress`, `submit_student_homework`.
    - Vazifani o'chirish o'rniga xavfsiz `status = CANCELLED` qilindi, topshirilgan ishlar, baholar va natijalar to'liq saqlanadi.
    - Test xavfsizligi: DRAFT yoki boshqa ustozning xususiy testlarini biriktirish bloklandi; ko'p guruhli vazifalar `test.assigned_group` ni o'zgartirmaydi.
    - Aniq statuslar: `NOT_STARTED`, `IN_PROGRESS`, `SUBMITTED`, `AWAITING_REVIEW`, `GRADED`, `OVERDUE`, `CANCELLED` (0.0 ball - kutilayotgan emas, balki qat'iy `GRADED` baho).
  * [x] **API Endpoints (`apps/webapi/views_homework.py`, `views_school.py`)**:
    - `GET /api/v1/school/student/homeworks/` — O'quvchining shaxsiy va guruh vazifalari ro'yxati (holat bo'yicha filter).
    - `GET /api/v1/school/student/homeworks/<id>/` — Vazifa tafsilotlari.
    - `POST /api/v1/school/student/homeworks/<id>/start/` — Vazifani boshlash / davom ettirish.
    - `POST /api/v1/school/student/homeworks/<id>/save/` — Javoblarni avtosaqlash.
    - `POST /api/v1/school/student/homeworks/<id>/submit/` — Yakuniy topshirish.
    - `GET /api/v1/school/student/homeworks/<id>/result/` — Natija va xatolarni ko'rish.
    - `GET /api/v1/school/teacher/homework-catalog/` — Ustoz uchun faqat nashr qilingan (published) testlar katalogi.
  * [x] **Frontend & UI (`frontend/src/pages/MyHomework.tsx`, `TeacherHomeworkWizard.tsx`)**:
    - `MyHomework.tsx`: "Mening vazifalarim" portali, status filterlari, vazifani ishlash / javob yuborish modallari, natija oynasi.
    - `TeacherHomeworkWizard.tsx`: Ustoz kabinetida 3 bosqichli vazifa yaratish ustasi (1. Qabul qiluvchi: guruh yoki yakka o'quvchi, 2. Kontent tanlash va jonli ko'rish, 3. Muddat, urinishlar soni va nashr).
    - `Layout.tsx` va `App.tsx`: Navigatsiyaga "Mening vazifalarim" havolasi qo'shildi (`/my-homework`).
    - `translations.json`: `uz`, `ru`, `en` tillarida to'liq tarjimalar qo'shildi.
  * [x] **Testlar & QA**:
    - `pytest tests/test_stage4_unified_homework.py`: 11 ta test 100% PASS.
    - Stage 3b, 3c, 4 regressiya sinovi: 24 ta test PASS, 1 ta skipped (PG-only lock).
    - `python manage.py check` & `makemigrations --check`: 0 issues.
    - Frontend: `npm test` (24 ta PASS), `npx tsc -b` (0 xato), `npm run lint` (0 xato), `npm run build` (Muvaffaqiyatli build 11.59s).
- **Jarayonda**:
  * Git commit va remote branchga yuklash.
- **Keyingi qadamlar**:
  * Grandec Next 3.0 keyingi bosqichlariga o'tish (Stage 5 va undan keyingi bosqichlar).
- **Muhim qarorlar**:
  * `delete_teacher_homework` chaqirilganda ma'lumotlar bazadan jismonan o'chirilmaydi (`CASCADE` yo'q), balki `status = CANCELLED`, `cancelled_at`, `cancelled_by` sifatida belgilanadi.
  * O'quvchi 0 ball to'plasa ham, bu kutilayotgan holat emas, yakunlangan (`GRADED`) ball hisoblanadi.

### 2.89. Rasmiy Versiya v3.0: Stage 3b & Stage 3c — Group Membership History, Tenant Search Isolation & Teacher Workspace 3.0
- [x] Stage 3b: A'zolik tarixi va xavfsiz qidiruv (Group Membership History & Cross-Center Search Isolation):
  * `GroupMembershipHistory` modeli va migratsiya (`apps/courses/models.py`, `0014_groupmembershiphistory.py`): o'quvchi, guruh, harakat (`JOINED`, `REMOVED`, `REJOINED`), vaqtlar, aktyor va audit sabablarini qayd etish.
  * Guruhdan chiqarilganda test urinishlari, natijalar, esselar va davomatlar hech qachon o'chirilmaydi (zero-cascade deletion).
  * O'quvchilarni qidirish va guruhga qo'shish filiali va markaz chegarasida qat'iy izolyatsiya qilindi; akkauntlar enumeratsiyasi va ma'lumot sizishi oldi olindi.
  * UI: `Groups.tsx` da qidiruv, chiqarish tasdiqlash dialogi, test natijalari va a'zolik tarixi tabi (`uz`, `ru`, `en`).
  * Sinovlar: `tests/test_stage3b_membership_history.py` (8 ta PASS).
- [x] Stage 3c: Ustoz Ish Stoli 3.0 (Teacher Workspace 3.0):
  * 4 Asosiy Amal Hubi: Davomat olish, Uy vazifasi berish, Guruhlarim, Natijalar.
  * Bugungi darslar jadvali (`today_lessons`): `AttendanceSession` bilan to'liq integratsiya (`FINALIZED`, `DRAFT`, `NOT_STARTED` holatlari).
  * Uy vazifasi tizimi (`/api/v1/school/teacher/homeworks/`): guruhga vazifa biriktirish, kelajakdagi deadline tekshiruvi, test va esse integratsiyasi hamda bekor qilish.
  * Tekshirish navbati (`review_queue`): ustoz tekshiruvini kutayotgan esselar (`PENDING_TEACHER`) va to'g'ridan-to'g'ri tekshirish o'tishi.
  * UI: `TeacherDashboard.tsx` zamonaviy 4 ta amal kartalari, darslar jadvali, deadline paneli, review navbati va vazifa yaratish modali bilan boyitildi.
  * Sinovlar: `tests/test_stage3c_teacher_workspace.py` (5 ta PASS), Stage 3 regressiyasi (50 ta PASS, 2 ta skipped).

### 2.88. Rasmiy Versiya v2.5.0: Secret Audit, Parent Retention CRM & Branch Churn Risk Engine
- [x] 0-Vazifa: Repo Sanitization & Token Leak Prevention (`scripts/check_secrets.py`, `.gitignore`):
  * Pre-commit & CI Secret Guard: `scripts/check_secrets.py` skaneri OpenAI (`sk-`), Telegram bot tokeni va xususiy kalitlarni avtomatik aniqlaydi (769 ta faylda 0 ta leak).
  * `.gitignore` himoyasi: `.env.*`, `credentials*.json`, `service-account*.json` qat'iy kiritildi.
  * Bandit va Ruff xavfsizlik to'siqlari: MD5 xavfsiz SHA-256 ga almashtirildi va barcha F841 xatoliklari tozalangan holda GitHub Actions CI 100% yashil holatga keltirildi.
- [x] 1-Vazifa: Ota-onalarni O'quvchiga Bog'lash (Parent-Student Link via Telegram) (`apps/accounts/models.py`, `apps/accounts/services/parent_link.py`, `apps/notifications/bot/handlers.py`, `frontend/src/components/ParentMonitoringCard.tsx`):
  * `ParentStudentRelation`: `parent_name`, `notifications_enabled`, `parent_phone`, `parent_telegram_id`, `is_verified`.
  * HMAC-SHA256 himoyalangan Deep-link: `https://t.me/grandec_bot?start=parent_{student_id}_{token}` orqali 1 klikda parolsiz bog'lanish.
  * Bot buyruqlari: `/otaona <OQUVCHI_ID_YOKI_TELEFON>` orqali ota-onani tekshirib darhol bog'lash va xush kelibsiz xabarnomasini yuborish.
  * Veb-interfeys: `ParentMonitoringCard.tsx` da 1-klikda Telegram havolasi, nusxalash tugmasi va bildirishnomalarni boshqarish switchlari.
- [x] 2-Vazifa: Avtomatlashgan Ota-onalar Telegram Hisoboti (Post-Exam & Weekly) (`apps/notifications/tasks_parent.py`):
  * Testdan so'ng darhol boruvchi boyitilgan hisobot: fan nomi va emoji (`🧬 Biologiya`, `🧪 Kimyo`, `⚖️ Huquq`, `🇺🇿 Ona tili`, `🇬🇧 Ingliz tili`), BMB darajasi, ball va foiz, streak (`🔥`), zaif mavzu tahlili va guruhdagi o'rni.
  * Yakshanba haftalik yig'ma hisoboti: haftada ishlangan testlar soni, o'rtacha foiz va davomat ko'rsatkichi.
  * Dushanba ertalabki filial rahbari hisoboti: `send_monday_branch_digest_task` orqali faol va xavf ostidagi o'quvchilar soni hamda eng yaxshi ustoz nomi.
- [x] 3-Vazifa: Kursxona Rahbari Churn Warning Engine & Xavf Guruhlari (`apps/webapi/views_branches.py`, `frontend/src/pages/PanelBranches.tsx`, `frontend/src/lib/api.ts`):
  * `GET /api/v1/panel/branches/<branch_id>/retention-risk/`: O'quvchilarni 3 toifaga (🟢 Faol va o'suvchi, 🟡 E'tibor talab [3-5 kun], 🔴 Churn xavfi [>5 kun yoki -20% pasayish]) avtomatik ajratuvchi mexanizm.
  * `POST /api/v1/panel/branches/<branch_id>/send-reminder/`: O'quvchi yoki ota-onaga 1-klikda shaxsiy Telegram eslatma jo'natish.
  * `PanelBranches.tsx`: Filial kartasida "⚠️ Xavf ostidagi o‘quvchilar va Retentsiya" tugmasi va to'liq interaktiv tahlil modali.
- [x] 4-Vazifa: QA Avtomatlashtirish va Chiqish Kriteriyalari:
  * `python scripts/check_secrets.py --all`: 0 leaks found (Exit 0).
  * `pytest tests/test_parent_retention_crm.py -v`: 8/8 test PASSED (100%).
  * `python manage.py check` & `makemigrations --check`: 0 issues.
  * `npm --prefix frontend test`: 13/13 PASSED.
  * `npm --prefix frontend run build`: 0 errors (4.37s).

### 2.87. Rasmiy Versiya v2.4.0: Telegram Mini App (TMA), Offline-First PWA Exam Mode, DeepSeek Socratic AI Tutor & Interactive Streak
- [x] 1-Vazifa: Telegram Mini App (TMA) Finalize & Zero-Friction Auth (`frontend/src/pages/tma/telegram.ts`, `frontend/src/auth/AuthContext.tsx`, `apps/telegram_app/views.py`, `apps/telegram_app/services.py`, `apps/webapi/urls.py`, `apps/accounts/urls.py`):
  * WebApp avtomatik to'liq ekranga yoyilishi (`WebApp.expand()`).
  * Tasodifiy yopilib ketishni oldini oluvchi himoya (`WebApp.enableClosingConfirmation()`).
  * Telegram ranglar sxemasiga (`header_color`, `background_color`) silliq moslashuv.
  * Zero-Friction Auth: Telegram ichidan ochilganda `WebApp.initData` olinadi va `/api/v1/auth/telegram-webapp/` orqali HMAC-SHA256 validatsiya qilinib, parol so'ralmasdan yangi yoki mavjud foydalanuvchiga JWT tokenlar va sessiya beriladi.
  * Deep Linking: `start_param` (masalan, `test_123`) orqali to'g'ridan-to'g'ri `/take-test/:id` yoki kerakli sahifaga yo'naltirish ta'minlandi.
- [x] 2-Vazifa: Offline-First va PWA Imtihon Rejimi (`frontend/src/utils/offlineExam.ts`, `frontend/src/pages/TakeTest.tsx`, `apps/tests/views.py`, `apps/tests/urls.py`):
  * IndexedDB asosidagi mahalliy kesh: imtihon savollari va foydalanuvchi javoblari avtomatik keshlanadi.
  * Internet uzilganda jonli sezuvchi nishon: sariq `[⚡ Oflayn rejim: Javoblaringiz xavfsiz saqlanmoqda]` ko'rsatiladi, taymer uzluksiz ishlaydi.
  * Internet qaytganda avtomatik sinxronizatsiya: `POST /api/tests/save-batch/` yoki `/api/tests/attempts/<id>/save-batch/` orqali to'planib qolgan javoblar atomik tranzaksiyada serverga yoziladi va yashil `[✅ Sinxronlandi]` ko'rsatiladi.
- [x] 3-Vazifa: DeepSeek Socratic AI Repetitor (`apps/tests/ai_tutor.py`, `apps/tests/views.py`, `apps/tests/urls.py`, `frontend/src/components/QuestionReview.tsx`, `frontend/src/lib/api.ts`):
  * `generate_socratic_explanation`: DeepSeek API orqali sokratona 3 jumlali o'zbek tilidagi pedagogik yo'naltiruvchi tahlil. To'g'ri javobni to'g'ridan-to'g'ri aytmasdan, o'quvchini fikrlashga va qonuniyatni topishga undaydi.
  * Redis kesh: Savol va xato javob kombinatsiyasi bo'yicha 7 kun (`604800` sek) keshlanadi, server yuklamasi va API xarajatlari kamaytiriladi.
  * Biologiya, kimyo, huquq, ona tili va ingliz tili uchun o'ziga xos fallback tahlillar integratsiya qilindi.
  * UI: `QuestionReview.tsx` da `[🧠 Nega xato qildim? (AI)]` tugmasi, glassmorphic oyna va nur taratuvchi skeleton/shimmer loader.
- [x] 4-Vazifa: Interaktiv Streak (Olovli Zanjir) va Gamifikatsiya (`apps/accounts/gamification.py`, `apps/tests/views.py`, `frontend/src/components/StreakBadge.tsx`, `frontend/src/components/Layout.tsx`, `frontend/src/pages/Dashboard.tsx`):
  * Backend: `get_user_streak_info` so'nggi 7 kunlik faollik xaritasi (`week_days`) va bosqichlar (`milestones`: 7 kun, 30 kun) bilan boyitildi.
  * Test topshirilganda `SubmitAttemptView` orqali ball va yangilangan streak qaytariladi, yangi streak rekordi bo'lsa `StreakCelebrationModal` orqali konfeti otiladi.
  * UI: Olovli qizil-to'q sariq gradient (`🔥 {days} kun`) yoki bugun test ishlanmagan bo'lsa muzdek havorang (`❄️ {days} kun - bugun test yeching!`).
  * Modal: Bosilganda 7 kunlik kalendar, kunlik nishonlar, bosqichlar va muzlatish qalqonlari soni ko'rsatiladi.
- [x] 5-Vazifa: QA Avtomatlashtirish va Sinovlar:
  * `pytest tests/test_tma_pwa_deepseek_streak.py -v`: 7/7 test 100% PASS (23.90s).
  * Regressiya testlari (`test_interactive_results_and_tg_sync.py`, `test_branches_and_group_management.py`): 10/10 test 100% PASS (21.76s).
  * `npm --prefix frontend run build`: 0 xato bilan 1.01s da build qilindi.

### 2.86. Rasmiy Versiya v2.3.0: Interactive Result Sharing, Telegram Group Sync & Production Deploy (Stage 3/3)
- [x] 1-Vazifa: Interaktiv Natijalar va Ulashish Kartasi (Viral Share & Mobile UX) (`apps/results/serializers.py`, `apps/results/views.py`, `apps/results/urls.py`, `Results.tsx`, `TestAddictiveResults.tsx`, `ScoreCardModal.tsx`):
  * Fan xususiyatiga mos chuqurlashtirilgan tahlil (`subject_analysis`):
    - Biologiya va Kimyo: 1–32 yopiq testlar (to'g'ri soni, ball va progress-bar), 33–35 moslashtirish matritsasi, 36–45 a/b ikki qismli ochiq masalalar hamda BMB Milliy Sertifikat darajasi (`A+`, `A`, `B+`, `B`, `C+`, `C`, `Fail`).
    - Huquqshunoslik: Nazariy savollar (1–35) va Huquqiy kazus amaliyoti (36–45) foizlari hamda xato qilingan qonunchilik sohalari/kodekslari tahlili.
  * 1-Klikda Natijani Ulashish Kartasi (`[📲 Natijani Do'stlar va Guruhga Ulashish]`):
    - `[✈️ Telegramda ulashish]`: O'quvchining fani, filiali, to'plagan bali, BMB darajasi va referal havolasi bilan to'g'ridan-to'g'ri Telegramga ulashish (`https://t.me/share/url`).
    - `[🖼 Story Card (PNG)]`: HTML5 Canvas (1080x1920) orqali Instagram va Telegram Story formati uchun yuqori sifatli brendli scorecard yuklab olish.
    - `[📄 Rasmiy PDF Sertifikat / Tahlil]`: `GET /api/results/<id>/pdf/` orqali rasmiy imtihon vedomosti PDF faylini bir zumda yuklab olish.
  * `/results/:id` deep-link sahifasi: URL orqali to'g'ridan-to'g'ri kelganda shu natijani to'liq tahlil va ulashish bloki bilan bir zumda aks ettirish.
- [x] 2-Vazifa: Telegram Guruh Bilan Avtomatik Sinxronizatsiya (`apps/notifications/tasks.py`, `apps/notifications/bot/group_assistant.py`, `apps/results/pdf_generator.py`):
  * O'quvchi Biologiya, Kimyo, Huquq, Ona tili yoki Ingliz tilidan test topshirishi bilanoq ulangan barcha Telegram guruhlarga avtomatik xabar:
    - Fan emoji va nomi (`🧬 Biologiya`, `🧪 Kimyo`, `⚖️ Huquq`, `🇺🇿 Ona tili`, `🇬🇧 Ingliz tili`)
    - Kursxona (Filial) nomi va Guruh nomi
    - O'quvchi ismi, guruhdagi o'rni (`🥇 Guruhda 1-o'rin!` / `🥈 Guruhda 2-o'rin!`)
    - Bo'limlar kesimidagi ballar va zaif mavzular
    - Rasmiy PDF scorecard hujjati ilova qilinishi
  * Bot ichidagi `/reyting` va `/vedomost` buyruqlarida Filial (Kursxona) va Fan nomi to'liq ko'rsatilishi ta'minlandi.
- [x] 3-Vazifa: QA Avto-Testlar, Git Merge va Production Deploy:
  * `pytest tests/test_interactive_results_and_tg_sync.py tests/test_branches_and_group_management.py tests/test_science_and_law_engine.py -v`: 16/16 test 100% PASS (28.63s).
  * `python manage.py check` & `python manage.py makemigrations --check`: 0 xato bilan yakunlandi.
  * `npm --prefix frontend run build`: 0 xato bilan 2.35s da build qilindi.
  * Production Deployment (Contabo VPS `169.58.58.229` / `grandec.uz`):
    - Migratsiyalar to'liq muvaffaqiyatli qo'llandi (`organizations.0003`, `courses.0012`, `courses.0013`, `tests.0021`).
    - Barcha 5 ta fan bo'yicha namunaviy diagnostik testlar (`seed_science_and_law_tests`) va filiallar/kursxonalar (`seed_branches_and_groups`) VPS bazasiga to'liq yuklandi.
    - Konteynerlar (`web`, `celery-worker`, `celery-beat`, `bot`, `nginx`) yangilandi va 0 uzilish bilan ishga tushirildi.
    - Ommaviy ulanishlar tasdiqlandi: `https://grandec.uz/` -> `HTTP 200 OK`, `https://grandec.uz/api/v1/school/branches/catalog/` -> `HTTP 200 OK`.

### 2.85. Rasmiy Versiya v2.2.0: Educational Center (Filial / Kursxona), Teachers & Group Management (Stage 2/3)
- [x] 1-Vazifa: Filial (Kursxona / O'quv Markazi) Modeli va Boshqaruvi (`apps/organizations/models.py`, `apps/courses/models.py`, `apps/webapi/views_branches.py`, `PanelBranches.tsx`, `PanelTeachers.tsx`):
  * `CenterBranch` (va `Branch` alias) modeli boyitildi:
    - `name`, `branch_code` (unikal: SAM-01, TAS-01, BUX-01), `region`, `address`, `phone`, `telegram_channel`, `director` (FK User), `subjects_offered`, `max_teachers_limit`, `max_students_limit`, `is_active`
    - Dinamik hisob-kitob xususiyatlari: `teachers_count`, `students_count`, `groups_count`, `avg_performance`
  * `StudentGroup` modeliga `branch = ForeignKey(CenterBranch)` qo'shildi va `invite_code` avto-generatori fan bo'yicha maxsus prefikslarga (`BIO-xxx`, `KIM-xxx`, `HUQ-xxx`, `ONA-xxx`, `ENG-xxx`) moslashtirildi.
  * Migratsiyalar: `organizations.0003`, `courses.0013` muvaffaqiyatli qo'llandi.
  * Filiallar boshqaruv paneli (`/panel/branches`, `PanelBranches.tsx`):
    - Filiallar statistik kartalari, hudud va kod bo'yicha qidiruv, fanlar nishonlari, yangi filial ochish va tahrirlash modali.
  * Ustozlar boshqaruv paneli (`/panel/teachers`, `PanelTeachers.tsx`):
    - Ustozlarni filial va fanlarga (`biology`, `chemistry`, `law`, `uzbek`, `english`) biriktirish, `can_create_test` va `can_create_essay_topic` ruxsatlarini boshqarish.
  * `seed_branches_and_groups.py`: Samarqand Markaziy Filiali (`SAM-01`), Toshkent Chilonzor Filiali (`TAS-01`) va Registon Buxoro Filiali (`BUX-01`) hamda guruhlar (`BIO-104`, `KIM-205`, `HUQ-301`) bazaga seed qilindi.
- [x] 2-Vazifa: O'quvchining Filial, Fan va Guruhga Qo'shilishi hamda Jonli Guruh Muhiti (`JoinGroup.tsx`, `StudentGroupDetail.tsx`, `/groups/:groupId`):
  * `JoinGroup.tsx` 2 xil qulay mobil usulga moslashtirildi:
    - 1-usul: 6 xonali Guruh kodi (`BIO-104`, `KIM-205`, `HUQ-301`) kiritilganda guruh, kursxona va ustoz ma'lumotlarini preview qilib, 1 klikda guruhga qo'shish.
    - 2-usul: Ochiq Kursxonalar katalogi (`/api/v1/school/branches/catalog/`) orqali hudud, filial va fanni tanlab to'g'ridan-to'g'ri kirish.
    - O'quvchi guruhga qo'shilishi bilanoq `user.branch` avtomatik yangilanadi va uning profiliga PRO tarifi biriktiriladi.
  * Guruh ichidagi jonli muhit (`/groups/:groupId`, `StudentGroupDetail.tsx`):
    - Kursxona nomi, kodi, hududi va Ustoz profili (Fani, mutaxassislik toifasi, telefon raqami).
    - Faol Uy Vazifasi Testlari (`Assigned Tests`): test holati (yakunlangan bo'lsa ball/foiz/daraja, yangi bo'lsa `[Testni Boshlash →]`).
    - Jonli Guruh Reytingi (**Live Group Leaderboard**): 🥇 1-o'rin, 🥈 2-o'rin, 🥉 3-o'rin medallari, o'quvchilar ballari, BMB darajasi, joriy o'quvchining o'z o'rni ajratib ko'rsatilishi.
- [x] 3-Vazifa: QA Testlar va Build Verifikatsiyasi:
  * `pytest tests/test_branches_and_group_management.py tests/test_science_and_law_engine.py -v`: 12/12 test 100% PASS (45.40s).
  * `npm --prefix frontend run build` (`tsc -b && vite build`): 0 xato bilan 3.17s da muvaffaqiyatli qurildi.

### 2.84. Rasmiy Versiya v2.1.0: Multi-Subject Exam Engine (Biologiya, Kimyo, Huquq) & Teacher Builder (Stage 1/3)
- [x] 1-Vazifa: Biologiya, Kimyo va Huquq Fanlarini Butun Sayt Bo'ylab Faollashtirish (`apps/tests/models.py`, `apps/accounts/models.py`, `apps/courses/models.py`, `SubjectSwitcher.tsx`, `Dashboard.tsx`, `Tests.tsx`):
  * `Subject.SlugChoices`, `Test.subject`, `Profile.SubjectChoice` modellariga yangi fanlar qo'shildi:
    - `biology` — 🧬 Biologiya (Milliy sertifikat & DTM)
    - `chemistry` — 🧪 Kimyo (Milliy sertifikat & DTM)
    - `law` — ⚖️ Huquqshunoslik (Yurisprudensiya & Konstitutsiya)
  * Yangi savol turlari (`Question.QuestionType`) kiritildi va baholash mexanizmi integratsiya qilindi:
    - `SINGLE_CHOICE` (1–32 yopiq testlar)
    - `MATCHING_MATRIX` (33–35 A–F moslashtirish, mutanosib ball bilan baholash)
    - `DUAL_OPEN_CALC` (36–45 ikki qismli ochiq hisoblash: a va b qismlar alohida 50/50 ball bilan baholanadi, nuqta/vergul normalizatsiyasi)
    - `LEGAL_CASE_STUDY` (Huquqiy kazus / situatsion tahlil)
  * Migratsiyalar yaratildi va qo'llandi: `accounts.0021`, `courses.0012`, `tests.0021`.
  * AI repetitor tahlili (`apps/tests/ai_tutor.py`): Biologiya (*Sitologiya va hujayra, Genetika va selektsiya, Odam anatomiyasi, Botanika va zoologiya, Ekologiya va evolyutsiya*), Kimyo (*Umumiy va anorganik kimyo, Organik kimyo, Stexiometriya va eritmalar, Oksidlanish-qaytarilish, Elektroliz va kimyoviy kinetika*) va Huquq (*Konstitutsiyaviy huquq, Davlat va huquq nazariyasi, Fuqarolik va oila huquqi, Jinoyat va ma'muriy huquq, Mehnat va xalqaro huquq*) mavzulari bo'yicha diagnostika va zaiflik tahlili joriy etildi.
  * `SubjectSwitcher.tsx`: 5 ta fan (Ona tili, Ingliz tili, Biologiya, Kimyo, Huquq) gorizontal silliq skroll bo'ladigan oltin gardishli pill-tugmalarga aylantirildi.
- [x] 2-Vazifa: Maxsus Imtihon Interfeysi (Formula, Davriy Jadval va Kazus) (`FormulaText.tsx`, `PeriodicTableModal.tsx`, `TakeTest.tsx`):
  * `FormulaText.tsx`: Kimyoviy va matematik formulalar rendereri (`H2SO4`, `Fe^3+`, `CO2`, `->`, `⇌`, LaTeX `$...$`) indeks va darajalarni to'g'ri render qiladi.
  * `PeriodicTableModal.tsx`: Kimyo imtihonida `[🧪 Davriy jadval]` tugmasi bosilganda Mendeleyev davriy jadvali va kislota/tuz/asoslarning eruvchanlik jadvalini zoom va qidiruv bilan ochib beradi.
  * `TakeTest.tsx`: 33–35 `MATCHING_MATRIX` moslashtirish matritsasi (1, 2, 3 -> A, B, C, D, E, F), 36–45 `DUAL_OPEN_CALC` ikki qismli ochiq masala (a va b qismlar), va `LEGAL_CASE_STUDY` holatli topshiriqlar uchun to'liq interaktiv UI yaratildi.
- [x] 3-Vazifa: Ustoz Test Quruvchisi va Namunaviy Testlar (`SmartTestCreate.tsx`, `seed_science_and_law_tests.py`):
  * `SmartTestCreate.tsx`: Fan tanlanganda (Biologiya, Kimyo, Huquq) mos shablon tugmalari (`+ Oddiy test`, `+ A-F Moslashtirish`, `+ a/b Ochiq masala`, `+ Huquqiy kazus`) va tezkor kimyoviy indekslar paneli (`₂`, `³⁺`, `→`, `⇌`) qo'shildi.
  * `python manage.py seed_science_and_law_tests`: Biologiya (#MOCK-BIO-01), Kimyo (#MOCK-CHEM-01) va Huquqshunoslik (#MOCK-LAW-01) namunaviy milliy sertifikat diagnostika testlari bazaga kiritildi.
- [x] 4-Vazifa: QA Test Suite va Build Verifikatsiyasi:
  * `pytest tests/test_science_and_law_engine.py tests/test_multi_subject_exam_mode.py -v`: 11/11 test 100% PASS (29.66s va 30.59s).
  * `npm --prefix frontend run build` (tsc -b && vite build): 0 xato bilan 3.11s da muvaffaqiyatli qurildi.

### 2.83. Rasmiy Versiya v2.0.0: Duolingo-Uslubidagi 6 Qadamli Onboarding, Landing Page Tozalash, Dashboard Zaif Qismlar Mashqi, Boyitilgan Kontent Bazasi va Telegram Guruhga Avto-Natijalar / Vedomost (10.0.0-Bosqich)
- [x] 1-Vazifa: Duolingo Uslubidagi 6 Qadamli Onboarding va Shaxsiy Reja (`/onboarding`, `Onboarding.tsx`, `OnboardingModal.tsx`, `POST /api/v1/users/onboarding/`):
  * Yuqorida `<` (Orqaga) tugmasi, `X-SAVOL / 6` ko'rsatkichi, `SO'ROVNOMA` oltin yorlig'i va silliq to'lib boruvchi oltin progress-bar (`#C8922A` / `#F59E0B`).
  * 6 ta so'rovnoma qadami (Biz haqimizda qayerdan eshitdingiz, Asosiy maqsad, Yo'nalish + Boshqa fanlar ichki pill tanlovi, Tayyorgarlik darajasi, Kunlik vaqt maqsadi, Eslatma vaqti) to'liq joriy etildi.
  * `Profile` modeliga `referral_source`, `main_goal`, `target_exam`, `sub_subject`, `level`, `daily_goal_minutes`, `reminder_slot` maydonlari qo'shildi (`0020` migratsiyasi) va `POST /api/v1/users/onboarding/` orqali saqlanib `/dashboard` ga yo'naltiriladi.
  * Celery Beat orqali `notifications.send_daily_onboarding_reminders` taski (`morning` 09:00, `afternoon` 14:00, `evening` 19:00) ulandi.
- [x] 2-Vazifa: Landing Page (`Landing.tsx`, `HowItWorks.tsx`, `ExamTracks.tsx`) Tozalash va Yuqori Kontrast:
  * "3 qadamda boshlang" ostidagi va sahifa eng pastidagi takroriy "Boshlash" CTA bloklari olib tashlandi.
  * Login qilgan foydalanuvchilar uchun Hero `[⚡️ Bepul boshlash]` tugmasi to'g'ridan-to'g'ri `/dashboard` (yoki onboarding o'tilmagan bo'lsa `/onboarding`) ga yo'naltiradigan qilindi.
  * Hero ostidagi past kontrastli 4 ta mobil pastel kartalar olib tashlanib, "Qaysi imtihonga tayyorlanasiz?" (`ExamTracks.tsx`) yagona yuqori kontrastli kartalar blokiga birlashtirildi.
- [x] 3-Vazifa: Dashboard Kunlik Reja, Zaif Qismlar Mashqi va Kontent Seeder (`Dashboard.tsx`, `Tests.tsx`, `seed_content.py`):
  * Dashboardda kunlik reja progressi (`🔥 Bugungi reja: X / Y daqiqa`), "Zaif qismlar" ro'parasida interaktiv `[🎯 Mashq qilish →]` pill-tugmalari (`/tests?skill=...&type=...&mode=practice`) va silliq multi-karta shimmer skeleton o'rnatildi.
  * `python manage.py seed_content` orqali Ona tili va Adabiyot (BMB Milliy Sertifikat), Pedagoglar Attestatsiyasi 2026, Ingliz tili CBT testlari, 30 ta rasmiy `EssayTopic` (`ielts_task1`, `ielts_task2`, `ona_tili`, `adabiyot`, `multilevel`) va 24 ta `SpeakingTopic` (`part1`, `part2`, `part3`, `multilevel`) bazaga kiritildi.
- [x] 4-Vazifa: Telegram Botni Guruhga 1-Klikda Ulash va Real-Time Avto-Natijalar (`group_assistant.py`, `handlers.py`, `tasks.py`, `Groups.tsx`):
  * `StudentGroup` modeliga `telegram_chat_title` va `group_code` qo'shildi (`0011` migratsiyasi).
  * Ustoz guruhlar sahifasida (`/groups`, `/teacher/groups`, `/panel/groups`) `[📲 Telegram guruhga 1-klikda ulash]` (`?startgroup=link_{group_code}`), `/ulash GR-XXXX` va `/link GR-XXXX` buyruqlari hamda `[📤 Reyting va Vedomostni Telegram guruhga yuborish]` (`POST /api/v1/school/groups/<id>/broadcast-vedomost/`) tugmasi ishga tushirildi.
  * Guruh a'zosi bo'lgan o'quvchi Test, AI Esse yoki AI Speaking topshirishi bilanoq barcha ulangan Telegram guruhlarga Shaxsiy Natija Kartasi va rasmiy PDF Scorecard / Vedomost avtomatik yuborilishi ta'minlandi.
- [x] 5-Vazifa: QA Avto-Testlar va Prod Deploy (`tests/test_grandec_v2_master.py`):
  * `pytest tests/test_grandec_v2_master.py -v` (14/14 PASS) va regressiya testlari bilan jami 41/41 test 100% PASS.
  * `python manage.py makemigrations --check`, `python manage.py check`, va `npm --prefix frontend run build` 0 xato bilan yakunlandi.

### 2.82. Rasmiy Versiya v1.91.0: Admin Control Hub, 1-Click Telegram SSO, 100% i18n, Sleek Referal Kartasi va 5 Kunlik PRO Obuna Ogohlantirish Tizimi (9.5.0-Bosqich)
- [x] 1-Vazifa: Admin (ADMIN_UNLIMITED) Uchun Profil va Obuna Mantiqsizligi Butunlay Yo'qotildi (`frontend/src/pages/Profile.tsx`):
  * `Profile.tsx` sahifasida foydalanuvchi `admin`, `center_admin` yoki `is_superuser` bo'lsa, "Tariflar va Obuna (PRO)" hamda `UsageLimits` bloklari butunlay yashirildi.
  * O'rniga zamonaviy oltin gardishli **"Platforma Boshqaruv Markazi (Admin Control Hub)"** kartasi o'rnatildi:
    - 👑 "Siz tizimning to‘liq huquqli boshqaruvchisisiz. Barcha resurslar va imkoniyatlar siz uchun cheksiz."
    - ⭐ `UNLIMITED ACCESS` nishoni.
    - 3 ta tezkor operativ boshqaruv tugmasi:
      * `[👥 O'quvchilarni Boshqarish va PRO Ulashish]` -> `/panel/users`
      * `[👨‍🏫 Ustozlarga Limit va Ruxsat Qo'yish]` -> `/panel/teachers`
      * `[🧾 Yangi To'lov Cheklarini Tekshirish]` -> `/panel/tuition`
- [x] 2-Vazifa: Telegram Bot 1-Click Kirish Asl Maqsadiga Qaytarildi (`apps/notifications/bot/handlers.py`, `apps/notifications/telegram_auth.py`, `frontend/src/components/AuthModal.tsx`, `frontend/src/pages/Login.tsx`):
  * Botdagi noqulay va ortiqcha kontakt so'rash (`awaiting_phone`) va 6 xonali kod berib saytga kiritish majburiyati olib tashlandi.
  * `_authenticate_or_provision_tg_user`: foydalanuvchi `/start auth_<token>` ni bosishi bilanoq, Telegram `tg_user.id`, `username`, `first_name` orqali bir zumda aniqlanadi yoki yangi talaba hisobi avtomatik ochiladi (`is_active=True`, `is_verified=True`, `telegram_identity_verified_at=now()`).
  * Token botda darhol tasdiqlanadi (`is_verified=True`, `phone_verified=True`).
  * Brauzerdagi `AuthModal` va `Login.tsx` orqa fondagi polling orqali tasdiqlanganini ko'radi va hech qanday kod kiritishni talab qilmasdan AVTOMATIK TARZDA `/dashboard` ga kirib ketadi.
  * Bot foydalanuvchiga inline tugmali tabrik yuboradi: "🎉 Xush kelibsiz! Grand Education tizimiga 1-klikda muvaffaqiyatli kirdingiz!" (`🚀 Saytga o'tish (Dashboard)`).
- [x] 3-Vazifa: 100% i18n Internatsionalizatsiya (O'zbekcha / Inglizcha / Ruscha) va Sleek Referal Kartasi (`frontend/src/components/ReferralCard.tsx`, `frontend/src/pages/Landing.tsx`, `frontend/src/i18n/translations.json`):
  * `ReferralCard.tsx` butunlay yangilandi: zamonaviy gradient karta, statistika pillari (`Taklif qilingan do'stlar`, `Olingan bonuslar`), mobil uchun chiroyli moslashuvchan stack, bir klikda nusxalash va Telegram ulashish tugmasi.
  * `Landing.tsx` dagi qolib ketgan barcha hardcoded o'zbekcha so'zlar ("Qaysi imtihonga tayyorlanasiz?", "BMB Milliy Sertifikat", "Attestatsiya 2026", "AI Esse Studiyasi", "Cambridge CBT") `t('landing....')` dinamik tarjimalariga o'tkazildi.
  * `translations.json` ga 36 ta yangi to'liq va sifatli tarjima kalitlari (uz, en, ru) kiritildi. Ingliz tili tanlanganda bittagina ham o'zbekcha so'z qolmasligi kafolatlandi.
- [x] 4-Vazifa: PRO Obuna Tugashiga 5 Kun Qolganda Avtomatik Ogohlantirish va Frontend Banner (`apps/billing/tasks.py`, `apps/accounts/serializers.py`, `frontend/src/pages/Dashboard.tsx`, `config/settings/base.py`):
  * `UserProfileSerializer`: `subscription_expires_at`, `days_until_expiration`, `is_expiring_soon` (math.ceil aniqligida) maydonlari qo'shildi. Adminlar uchun `is_expiring_soon=False`.
  * `Dashboard.tsx`: foydalanuvchining obunasi tugashiga 1-5 kun qolganda sahifaning eng yuqori qismida ko'zni qamashtiruvchi qizil-oltin ogohlantiruvchi banner paydo bo'ladi: "⚠️ Diqqat: Sizning PRO obunangiz tugashiga X kun qoldi!" va to'g'ridan-to'g'ri `[💳 Obunani yangilash]` CTA tugmasi.
  * `apps/billing/tasks.py`: `check_and_notify_expiring_subscriptions` Celery periodik vazifasi yaratildi. Har kuni soat 10:30 da ishga tushib, 5 kun ichida tugaydigan obuna egalariga Telegram bot orqali avtomatik ogohlantirish xabari va yangilash tugmasini yuboradi.
- [x] 5-Vazifa: Verifikatsiya va Zero-Downtime VPS Deploy:
  * Backend Pytest: `pytest tests/test_admin_privileges_and_subscription_grant.py tests/test_sso_and_expiry_warning.py -v`: 7/7 test 100% PASS RATE.
  * Frontend Build: `npm --prefix frontend run build` (tsc -b && vite build) 0 xatolik bilan muvaffaqiyatli yakunlandi.
  * Zero-Downtime VPS Sync: Contabo VPS (`169.58.58.229`) `/opt/lms` ga sinxronizatsiya qilindi.
  * Xizmatlar (`web`, `celery-worker`, `bot`, `celery-beat`) uzilishsiz yangilandi, nginx qayta yuklandi. Serverdagi `bestway` loyihasiga mutlaqo teginilmadi.
  * Public Endpoint Test: `https://grandec.uz/` -> `HTTP/2 200 OK`, `https://grandec.uz/healthz/` -> `HTTP/2 200 OK`, Telegram auth start -> `HTTP 200 OK` tasdiqlandi.

### 2.81. Rasmiy Versiya v1.90.0: Administrator Uchun Cheksiz Huquqlar (Unlimited Access), Bepul PRO/Premium Obuna Biriktirish Tizimi va PanelUsers Interfeysi (9.4.0-Bosqich)
- [x] 1-Vazifa: Administratorlar Uchun Barcha Limitlar va To'lov Cheklovlari Bekor Qilindi (Unlimited Access):
  * `apps/billing/services.py`: `check_user_limits`, `has_active_subscription`, `can_take_test`, `can_submit_essay` funksiyalari joriy etildi. Har bir funksiyaning boshida `user.is_superuser or user.is_staff or user.role in ('admin', 'center_admin')` tekshiruvi o'rnatilib, platforma ma'murlariga to'lov, test soni yoki esse topshirish limitlaridan 100% cheksiz (unlimited) immunitet berildi.
  * `apps/essays/permissions.py` va `apps/tests/permissions.py`: Ruxsatnomalar yangilandi, adminlar test boshlash va esse yuborishda hech qachon bloklanmaydi.
  * `apps/payments/ai_quota.py`: `get_user_ai_quota` va `check_and_consume_ai_quota` funksiyalariga admin tekshiruvi qo'shildi, adminlar kunlik AI so'rovlar limitiga tushmaydi.
  * `apps/payments/entitlements.py`: `can_submit_essay`, `can_start_test`, `enforce_essay_quota`, `enforce_test_quota` larda adminlar uchun to'g'ridan-to'g'ri ruxsat qaytarilishi ta'minlandi.
  * `apps/accounts/models.py`: `User.has_pro_access` xususiyatiga `is_superuser` va `is_staff` qo'shildi.
  * `apps/accounts/access.py`: `is_platform_admin` funksiyasiga `is_staff` va `center_admin` kiritildi.
- [x] 2-Vazifa: Admin Har Qanday O'quvchi va O'qituvchiga Bepul PRO/Premium Obuna Bera Olishi Ta'minlandi:
  * Backend API: `POST /api/v1/panel/users/<user_id>/grant-subscription/` yaratildi. Admin `plan_type` ('pro' yoki 'premium') va `days` (30, 90, 180, 365 kun) ni tanlab, istalgan foydalanuvchiga obunani biriktiradi.
  * Tranzaksion xavfsizlik: `apps/payments/subscriptions.py` dagi `grant_subscription` chaqirilib, obuna muddati, kvota snapshot'i va `EntitlementAuditLog` da rasmiylashtiriladi. Foydalanuvchi profilidagi `plan` ham sinxron yangilanadi.
  * `apps/accounts/admin.py`: Django Admin (`/admin/accounts/user/`) da yangi admin harakatlari (actions) qo'shildi:
    - ⭐ "Tanlanganlarga 30 kunlik PRO obuna berish"
    - ⭐ "Tanlanganlarga 1 yillik PRO obuna berish"
    - 💎 "Tanlanganlarga 1 yillik PREMIUM obuna berish"
    - Ro'yxatda "Obuna (Tarif)" ustuni qo'shildi.
- [x] 3-Vazifa: Frontend Boshqaruv Paneli Foydalanuvchilar Sahifasi Mukammallashtirildi (`frontend/src/pages/PanelUsers.tsx`, `frontend/src/lib/api.ts`):
  * `UserAdminSerializer` ga `plan`, `has_pro`, `subscription_expires_at` maydonlari qo'shildi.
  * `PanelUsers.tsx` jadvalida har bir foydalanuvchining joriy tarifi (`👑 Admin`, `⭐ PRO`, `💎 PREMIUM`, `Free`) va muddati ko'rsatiladi.
  * Har bir foydalanuvchi qatorida `[⭐ PRO Berish]` tugmasi va interaktiv modal oyna yaratildi. Admin reja turi va muddatini tanlab, bir zumda tekinga obuna berishi mumkin.
- [x] 4-Vazifa: QA Test Suite (100% PASS Gate):
  * `tests/test_admin_privileges_and_subscription_grant.py` yaratildi:
    - `test_admin_unlimited_privileges`: PASSED
    - `test_admin_grant_pro_subscription_to_student`: PASSED
    - `test_admin_grant_premium_subscription_to_teacher`: PASSED
    - `test_non_admin_cannot_grant_subscription`: PASSED
    - 4/4 test 100% PASS (27.70s).
  * Regressiya testlari: `pytest tests/test_teacher_grade_override_and_vedomost.py tests/test_cefr_mock_engine.py -v`: 14/14 test 100% PASS (26.91s).
  * Frontend Build: `npm --prefix frontend run build` 0 xato bilan 4.37s da muvaffaqiyatli qurildi (`index-CnWferlR.js`).

### 2.80. Rasmiy Versiya v1.89.0: Dashboard Overlap Butunlay Yo'qotildi, Ingliz Tili Mavzulari To'g'rilandi, To'liq i18n Integratsiyasi va Fikr Bildirish Modali Mukammallashtirildi (9.1.2-Bosqich)
- [x] 1-Vazifa: Dashboard Overlap va Layout Bo'shliqlari Ildizi Bilan Bartaraf Etildi (`frontend/src/components/Layout.tsx`, `frontend/src/pages/Dashboard.tsx`):
  * Sticky `.topbar` balandligi sababli yuzaga kelgan overlap muammosi `Layout.tsx` dagi `<main>` konteyneriga `pt-20 sm:pt-24 pb-28 md:pb-8` berish orqali tubdan hal qilindi.
  * `Dashboard.tsx` dagi padding mutanosiblashtirildi (`pt-2 sm:pt-4`), mobil va desktop ekranlarda hech qanday sarlavha, banner yoki referal kartasi yuqori navigatsiya paneli ostiga qisilib qolmaydi.
- [x] 2-Vazifa: Ingliz Tili Testlarida "Mumtoz Adabiyot" Noto'g'ri Chiqishi Butunlay Yo'qotildi (`apps/tests/ai_tutor.py`, `frontend/src/components/TestAddictiveResults.tsx`):
  * `apps/tests/ai_tutor.py`: `ENGLISH_TOPIC_KEYWORDS` (Listening, Reading Comprehension, Grammar & Structure, Vocabulary & Lexis, Writing & Coherence) joriy qilindi.
  * `get_result_diagnostics` va `explain_question_mistake` funksiyalari test fanini (`subject='english'`) avtomatik aniqlab, savollarni o'zbek adabiyoti bo'yicha tahlil qilishini 100% to'xtatdi.
  * `TestAddictiveResults.tsx` komponentida ingliz tili testlari uchun sanitizatsiya qo'shildi: har qanday eski o'zbek adabiyoti mavzulari ("Mumtoz adabiyot", "Jadid adabiyoti") avtomatik "Reading Comprehension", "Listening" yoki "Grammar" domenlariga filtrlanadi.
- [x] 3-Vazifa: Dashboard Matnlari To'liq i18n Lokalizatsiyasiga O'tkazildi (`frontend/src/pages/Dashboard.tsx`, `frontend/src/components/Layout.tsx`, `frontend/src/i18n/translations.json`):
  * Dashboard sahifasida qotib qolgan barcha o'zbekcha yozuvlar (`"Mening Testlarim"`, `"AI Esse Studiyasi"`, `"Milliy Sertifikat & AI Esse LMS"`, `"12 mezon tekshirildi"`, `"Hurmatli O'quvchi"`, rubrikalar va metrikalar) `t('...')` tarjimalariga ulandi.
  * `translations.json` faylida UZ, RU va EN tillari uchun barcha kerakli kalitlar kiritildi va to'liq sinxronlashtirildi. Foydalanuvchi ingliz yoki rus tilini tanlaganda dashboard 100% tanlangan tilda ko'rinadi.
- [x] 4-Vazifa: Fikr Bildirish Modali va Landing CTA Tugmalari Mukammallashtirildi (`frontend/src/components/FeedbackModal.tsx`, `frontend/src/pages/Landing.tsx`, `frontend/src/components/ReferralCard.tsx`):
  * `FeedbackModal.tsx`: Yulduzchalar haqiqiy oltin tusli (`#f59e0b`, fill va color), hover qilinganda 130% kattalashuvchi animatsiyaga keltirildi. Textarea focus bo'lganda `ring-2 ring-amber-500` bilan yorishadi. Kategoriya tugmalari zamonaviy pill formatiga o'tkazildi.
  * `Landing.tsx`: "Fikr bildirish" tugmalari yuqori kontrastli `#0284c7` CTA tugmalariga aylantirildi (`hover:bg-[#0369a1] text-white px-7 py-3 rounded-xl font-bold text-sm shadow-md hover:shadow-lg`).
  * `ReferralCard.tsx`: Ortiqcha kulrang qutilar yo'qotildi, bitta ixcham gorizontal qatorli nafis kartaga keltirildi.
- [x] 5-Vazifa: QA Testlar, Build va Contabo VPS (`169.58.58.229`) Zero-Downtime Deploy:
  * `pytest tests/test_cefr_mock_engine.py -v`: 8/8 test 100% PASS (57.27s).
  * `npm --prefix frontend run build`: 5.71s da 0 ta xato bilan qurildi (`dist/assets/index-al3FqPKT.js`).
  * Git commit `3e7e6f2`: `fix(core): resolve dashboard overlap, fix english test topic mismatch, enforce i18n translations, and complete UI polish` muallif: `Komiljon Roziyev <kruziyev0@gmail.com>`.
  * Contabo VPS (`169.58.58.229`) da `/opt/lms` granular darajada yangilandi:
    - `bestway` loyihasining barcha 3 ta konteyneri daxlsiz saqlandi (Up 23-26h).
    - `lms-platform-prod-web-1` qayta qurildi, yangi SPA fayllari `/app/spa-live/` ga muvaffaqiyatli sinxronlandi.
    - `lms-platform-prod-nginx-1` reload qilindi.
    - Jonli tekshiruv: `https://grandec.uz/` $\rightarrow$ **HTTP 200 OK** (serves `index-al3FqPKT.js`).
    - Modullar tekshiruvi: `DashboardRouter-DCWnmlwm.js` $\rightarrow$ **HTTP 200 OK**, `FeedbackModal-B2UK9Hwc.js` $\rightarrow$ **HTTP 200 OK**.

### 2.79. Rasmiy Versiya v1.88.0: Dashboard Sarlavhasi Padding-Top Kengaytirildi, Referal Kartasi Bitta Komponentga Biriktirildi, Landing CTA Tugmalari Mukammallashtirildi va NGINX Kesh Sozlamalari To'g'rilandi (9.1.3-Bosqich)
- [x] 1-Vazifa: Dashboard Sarlavhasi Ustma-ust Tushishi Butunlay Yo'qotildi (`frontend/src/pages/Dashboard.tsx`):
  * `"Xush kelibsiz, ..."` sarlavhasi tepadagi oq navigatsiya panelining tagiga kirib qolishi bartaraf etildi.
  * Asosiy konteynerga `pt-24 sm:pt-28` keng padding-top berildi, navigatsiya paneli va dashboard mazmuni o'rtasida toza va erkin bo'sh joy kafolatlandi.
- [x] 2-Vazifa: Referal Kartasidagi Ortiqcha Ramkalar Yo'qotildi (`frontend/src/components/ReferralCard.tsx`, `frontend/src/pages/Dashboard.tsx`):
  * `Dashboard.tsx` dagi eski dublikat kod to'liq olib tashlanib, yagona toza `<ReferralCard />` komponentiga ulandi.
  * O'ng tomondagi keraksiz ramka va osilib turgan elementlar butunlay olib tashlandi: faqat chapda 🎁 va tushuntirish matni, o'ngda ixcham input, interaktiv nusxalash tugmasi (`✓`/`📋`) va Telegramga ulashish tugmasi qoldirildi.
- [x] 3-Vazifa: Landing Sahifasidagi Fikr Bildirish CTA Tugmalari Mukammallashtirildi (`frontend/src/pages/Landing.tsx`):
  * Barcha fikr bildirish tugmalari zamonaviy va yuqori kontrastli CTA uslubiga keltirildi: `bg-[#24A1DE] hover:bg-[#208bbf] text-white px-5 py-2.5 rounded-xl font-medium shadow-sm hover:shadow transition-all cursor-pointer`.
  * Sharhlar bo'limi sarlavhasi tagiga ham to'g'ridan-to'g'ri "Fikr bildirish" tugmasi qo'shildi.
- [x] 4-Vazifa: Brauzer Keshi va Vite Build Hash Sozlamalari (`frontend/vite.config.ts`, `deploy/nginx/nginx-ssl.conf`, `deploy/nginx/nginx.conf`):
  * `vite.config.ts` ga explicit hash-based chunk/asset nomlash qo'shildi (`entryFileNames`, `chunkFileNames`, `assetFileNames`).
  * Nginx konfiguratsiyasida `/index.html` va `/` uchun `add_header Cache-Control "no-store, no-cache, must-revalidate, proxy-revalidate, max-age=0"` va `add_header Pragma "no-cache"` o'rnatildi.
- [x] 5-Vazifa: Frontend Build va Contabo VPS (`169.58.58.229`) Zero-Downtime Deploy:
  * `npm --prefix frontend run build` 3.39 soniyada 0 ta xato bilan muvaffaqiyatli qurildi.
  * Git commit: `style(ui): fix dashboard title top overlap, completely remove ugly referral box frame, and polish landing buttons`.

### 2.78. Rasmiy Versiya v1.87.0: Ustoz Ballarini Tahrirlash API, Avtomatlashgan PDF Vedomost Generatori va Telegram Guruhga Natijalarni Efirga Uzatish Tizimi (9.3.0-Bosqich)
- [x] 1-Vazifa: Ustoz va Adminlar Uchun Test Ballarini Tahrirlash API (`apps/tests/views_teacher_inspector.py`, `apps/tests/models.py`, `apps/tests/urls.py`, `apps/webapi/urls.py`):
  * `TestAttempt` modeliga `teacher_comment` (ustoz izohi), `teacher_overridden` (tahrirlanganlik belgisi) va `graded_by` (FK to User) maydonlari qo'shildi (`0015` migratsiyasi).
  * `PATCH /api/v1/teacher/attempts/<id>/update-score/` va `PATCH /api/tests/teacher/attempts/<id>/update-score/` API yaratildi.
  * O'quvchi o'z ballini o'zi o'zgartira olmasligi (403 Forbidden) va faqat ustoz/adminlar tahrirlay olishi qat'iy kafolatlandi.
  * `score`, `raw_score`, `percentage`, `band_score`, `cefr_level`, `is_passed`, `teacher_comment` va bo'limlar ballari (`section_scores`) qabul qilinib, `TestAttempt` hamda `Result` o'rtasida to'liq sinxronlash ta'minlandi. `ResultSectionScore` va diagnostika keshlarini tozalash avtomatlashtirildi.
- [x] 2-Vazifa: ReportLab Asosidagi Professional PDF Vedomost Generatori (`apps/results/pdf_generator.py`):
  * `generate_student_vedomost_pdf(attempt_id)`: A4 formatdagi o'quvchi rasmiy imtihon vedomosti (scorecard) PDF generatsiyasi. Grand Education brendi, talaba ma'lumotlari, metrikalar (Ball, Foiz, O'tdi/O'tmadi, CEFR/Band), bo'limlar bo'yicha tahlil jadvali, ustoz xulosasi, tekshiruv QR kodi va ustoz imzosi bloki joylashtirildi.
  * `generate_group_vedomost_pdf(group_id, test_id)`: A4 Landscape formatdagi to'liq guruh imtihon vedomosti PDF generatsiyasi. Guruh statistikasi (jami o'quvchilar, qatnashganlar soni, o'rtacha foiz), har bir talabaning bo'limlar bo'yicha ballari, yakuniy natijalari va ustoz qaydlari bilan rasmiy jadval hosil qilindi.
- [x] 3-Vazifa: Celery Orqali Telegram Guruhiga Avtomatik Natija va PDF Vedomost Yuborish (`apps/notifications/tasks.py`, `apps/notifications/services/telegram_service.py`):
  * `process_test_result_task` da yangi qadam kiritildi: O'quvchi testni yakunlaganda (`submit`), tizim uning guruhidagi `telegram_chat_id` ni aniqlaydi.
  * Telegram guruhga chiroyli formatdagi imtihon xabarnomasi (O'quvchi, Guruh, Fan, Ball, Foiz, Daraja, Holat) va talabaning shaxsiy rasmiy PDF vedomosti avtomatik yuboriladi.
  * `TelegramService._send_document` da `parse_mode="HTML"` va xavfsiz fayl yuklash qo'llab-quvvatlandi.
- [x] 4-Vazifa: Telegram Bot Guruh Vedomosti va Ustoz Interaktiv Baholash Menyusi (`apps/notifications/bot/group_assistant.py`, `apps/notifications/bot/handlers.py`):
  * `/vedomost` buyrug'i: Guruh ichida yoki ustoz shaxsiy chatida chaqirilganda, guruhning barcha o'quvchilari ballarini o'z ichiga olgan rasmiy PDF vedomostni generatsiya qilib guruhga tashlaydi.
  * `/ustoz` buyrug'i: Guruhlar ro'yxatida `[📄 Vedomost PDF]` tugmasi va "So'nggi topshirilgan testlar" bloki qo'shildi. Ustoz to'g'ridan-to'g'ri Telegram orqali `[✏️ Ballni tahrirlash]` tugmasini bosib, `[+5 ball]`, `[-5 ball]`, `[✅ O'tdi]`, `[💯 100% (A+)]` opsiyalari orqali ballni tezkor tahrirlashi mumkin.
- [x] 5-Vazifa: QA Test Suite (100% PASS Gate):
  * `tests/test_teacher_grade_override_and_vedomost.py` yaratildi:
    - `test_unauthenticated_forbidden`: PASSED
    - `test_student_cannot_override_own_score`: PASSED
    - `test_teacher_can_override_score_and_sync_result`: PASSED
    - `test_student_vedomost_pdf_generation`: PASSED
    - `test_group_vedomost_pdf_generation`: PASSED
    - `test_send_group_result_and_vedomost`: PASSED
    - Natija: 6/6 test 100% PASS (19.40 soniya).

### 2.77. Rasmiy Versiya v1.86.0: Dashboard Overlap Bartaraf Etildi, Ingliz Tili Mavzular Tahlili To'g'rilandi va To'liq i18n Lokalizatsiyasi Amalga Oshirildi (9.1.2-Bosqich)
- [x] 1-Vazifa: Dashboard Overlap va Layout Buzilishi Bartaraf Etildi (`frontend/src/components/Layout.tsx`, `frontend/src/index.css`, `frontend/src/pages/Dashboard.tsx`):
  * Sticky `.topbar` balandligi va `.content` o'rtasidagi bosilish yo'qotildi: `<main className="content pt-3 sm:pt-4 md:pt-6 pb-28 md:pb-8">` o'rnatildi.
  * `.content` kengligi `max-width: 80rem` (1280px) va qulay padding (`1.5rem 1.25rem`) ga moslashtirildi, dashboard sarlavhasi va referal kartasi endi hech qachon topbar ostiga tiqilib qolmaydi.
  * `Dashboard.tsx` konteyneriga `pt-2 md:pt-4` berilib, erkin nafas oluvchi zamonaviy visual iyerarxiya o'rnatildi.
- [x] 2-Vazifa: Ingliz Tili Testlarida "Mumtoz Adabiyot" Noto'g'ri Ko'rsatilishi Butunlay Yo'qotildi (`apps/tests/ai_tutor.py`, `apps/tests/views_mistakes.py`, `apps/results/serializers.py`, `frontend/src/components/TestAddictiveResults.tsx`, `frontend/src/pages/Results.tsx`, `frontend/src/pages/TakeTest.tsx`):
  * `apps/tests/ai_tutor.py`: `ENGLISH_TOPIC_KEYWORDS` (Listening, Reading Comprehension, Grammar & Structure, Vocabulary & Lexis, Writing & Coherence) joriy etildi.
  * `_detect_question_topic` funksiyasi `subject`, `section_code` va `section_name` bo'yicha mustaqil tahlil qiladigan qilindi. Ingliz tili testlarida endi faqat ingliz tili rasmiy imtihon domenlari va maslahatlari qaytariladi.
  * `ResultDetailSerializer`: `test_subject` va `exam_type` maydonlari qo'shildi, har bir savol uchun test faniga mos `topic` avtomatik aniqlanadi.
  * `TestAddictiveResults.tsx`: `isEnglish` tekshiruvi orqali zaif mavzular tahlili va fallback taqsimoti ("Listening", "Reading Comprehension", "Grammar & Structure") ajratildi.
- [x] 3-Vazifa: Dashboard Sahifasi Qotirilgan Matnlardan To'liq Tozalandi (i18n Lokalizatsiyasi):
  * `frontend/src/i18n/translations.json` (UZ, RU, EN) yangi kalitlar bilan boyitildi: referal sarlavhasi, ulashish, nusxalash, 0-holat xabarlari, metrika kartalari holatlari, "Path to Excellence" bosqichlari va kvitansiya banneri.
  * `frontend/src/pages/Dashboard.tsx` va `frontend/src/components/ReferralCard.tsx`: Barcha matnlar `t('dashboard....')` orqali dinamik o'qiladi. Ingliz tili tanlanganda barcha ma'lumotlar ingliz tilida chiqishi ta'minlandi.
  * Foydalanuvchi fani (Active Subject) Ingliz tili bo'lganda dashboarddagi tavsiya etilgan testlar (CEFR Mock, IELTS Reading) va esse mavzulari ham avtomatik Ingliz tiliga o'tadi.
- [x] 4-Vazifa: QA Testlar, Qurilish va Contabo VPS (`169.58.58.229`) Zero-Downtime Deploy:
  * `pytest tests/test_cefr_mock_engine.py -v`: 8/8 test 100% PASS (24.88s).
  * `npm --prefix frontend run build`: 0 ta xato bilan 3.25 soniyada qurildi.
  * Git commit: `feat(dashboard): resolve layout overlap, map english test topics, and enforce i18n localization` muallif: `Komiljon Roziyev <kruziyev0@gmail.com>`.
  * Contabo VPS (`169.58.58.229`) da `/opt/lms` granular yangilandi:
    - `bestway` loyihasining barcha konteynerlari daxlsiz saqlandi.
    - `https://grandec.uz/` $\rightarrow$ **HTTP 200 OK**
    - `https://grandec.uz/dashboard` $\rightarrow$ **HTTP 200 OK**
    - `https://grandec.uz/tests` $\rightarrow$ **HTTP 200 OK**
    - `https://grandec.uz/profile` $\rightarrow$ **HTTP 200 OK**

### 2.76. Rasmiy Versiya v1.85.0: Dashboard Metrikalar Dizayni Mukammallashtirildi, Referal Banneri Tiklandi va Fikr Bildirish Modali Jozibali Qilindi (9.1.1-Bosqich)
- [x] 1-Vazifa: Dashboard Statistika Kartalari Mutanosibligi va Referal Blokini Tiklash (`frontend/src/pages/Dashboard.tsx`):
  * 4 ta asosiy metrika kartalari (`p-5`, `minHeight: 135px`, `borderRadius: 18`) ichki tipografiyasi qayta muvozanatlashtirildi: yozuvlar `13px font-semibold text-slate-500`, metrika qiymati `24px font-extrabold text-slate-900 dark:text-white`, o'lchov birligi `13px` va status qatori `12px font-semibold` qilindi (raqam va matn o'rtasidagi nomutanosiblik butunlay yo'qotildi).
  * Statistika kartalari tagida **"Referal (Do'stingizga test sovg'a qiling)"** ixcham banneri qat'iy joylashtirildi: `w-full my-6 bg-gradient-to-r from-amber-500/10 via-amber-500/5 to-transparent border border-amber-500/20 rounded-2xl p-4 sm:p-5 flex flex-col md:flex-row items-center justify-between gap-4 shadow-sm`.
  * Havolani nusxalash tugmasi bir zumda `✓` ga aylanadigan interaktiv holat (`copiedReferral`), Telegramga ulashish tugmasi (`#24A1DE`, `✈️ Ulashish`) to'liq ulandi.
- [x] 2-Vazifa: Fikr Qoldirish Oynasini Haqiqiy Jozibali Modalga Aylantirish (`frontend/src/components/FeedbackModal.tsx`):
  * Ekranning markazida, orqa foni xira qoraytirilgan (`backdrop-blur-sm bg-slate-900/60`), o'zi oq/to'q fonli (`bg-white dark:bg-slate-900 rounded-2xl p-6 shadow-2xl w-full max-w-md`) haqiqiy dialog modaliga aylantirildi.
  * Tashqi fonga bosilganda yoki `Escape` klavishi bosilganda modal xavfsiz yopilishi ta'minlandi.
  * Yulduzchalar tilla rangda (`text-amber-400 fill-amber-400`), hover effektli (`hover:scale-125`) va nozik o'lchamda ishlandi.
  * Kategoriya tugmalari (`💬 Fikr`, `💡 Taklif`, `🚨 Xatolik`, `❤️ Tashakkur`) qulay pill shaklida va bosilganda faol tilla rangga (`bg-amber-500 text-slate-950 shadow-amber-500/25`) kiradigan qilindi.
  * Textarea va inputlar nozik hoshiyali, focus bo'lganda tilla ring (`ring-2 ring-amber-500/30`) bilan zamonaviy shaklga keltirildi.
- [x] 3-Vazifa: Landing Sahifasidagi Tugma Kontrastini Kuchaytirish (`frontend/src/pages/Landing.tsx`):
  * Bosh sahifadagi "Birinchi bo'lib o'z bahoyingizni qoldiring" blokidagi `[💬 Fikr bildirish]` tugmasi va sharhlar tagidagi taklif tugmasi jozibali, yuqori kontrastli CTA ga aylantirildi: `className="mt-4 px-6 py-3 bg-[#24A1DE] hover:bg-[#208bbf] text-white font-medium rounded-xl transition-all shadow-sm hover:shadow-md flex items-center gap-2 cursor-pointer mx-auto"`.
- [x] 4-Vazifa: Qurilish va Contabo VPS (`169.58.58.229`) Zero-Downtime Deploy:
  * `npm --prefix frontend run build` 3.19 soniyada 0 ta xato bilan muvaffaqiyatli qurildi.
  * `bestway` loyihasining barcha konteynerlari daxlsiz saqlandi.
  * Granular darajada `web` va `nginx` konteynerlari yangilanib, jonli SPA sinxronlandi.
  * Jonli havolalar HTTP 200 OK qaytardi:
    - `https://grandec.uz/` $\rightarrow$ **HTTP 200 OK**
    - `https://grandec.uz/dashboard` $\rightarrow$ **HTTP 200 OK**
    - `https://grandec.uz/api/health/` $\rightarrow$ **HTTP 200 OK**
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.75. Rasmiy Versiya v1.84.0: Admin/Ustoz Test Preview Ruxsatlari, 6-Xonali Nafis OTP Input va Natijalar/Testlar Empty State Qayta Tiklanishi (9.1.0-Bosqich)
- [x] 1-Vazifa: "Student Access Required" Bugini Tuzatish (Admin va Ustoz Test Preview) (`apps/tests/permissions.py`, `apps/tests/views.py`, `apps/tests/services.py`):
  * `CanStartAttempt` va `IsAttemptOwner` ruxsatnomalari to'liq yangilandi: endilikda `is_superuser`, `is_staff`, `is_platform_admin` hamda `role in ['teacher', 'admin', 'center_admin']` egalari testni bemalol boshlashi, o'z attemptlarini ko'rishi, javoblarini saqlashi va topshirishi mumkin.
  * `StartAttemptView` dagi `permission_classes = [IsAuthenticated, IsStudent]` cheklovi `[IsAuthenticated, CanStartAttempt]` ga almashtirildi.
  * `StartAttemptService.execute`: Ustoz va administratorlar uchun `student` roli cheklovi, max attempts va guruh cheklovlari preview rejimi uchun ruxsat etildi.
  * `TestListView` va `TestDetailView`: Ustozlar endi nafaqat o'z kursiga biriktirilgan, balki platformadagi barcha faol testlarni (`Q(is_active=True) | Q(course__teacher=user) | Q(created_by=user)`) ko'ra oladi.
- [x] 2-Vazifa: Telegram OTP Kod Kiritish Interfeysi To'liq Qayta Ishlandi (`frontend/src/components/OtpInput.tsx`, `frontend/src/pages/Login.tsx`, `frontend/src/components/AuthModal.tsx`):
  * Yangi zamonaviy 6-xonali `OtpInput` komponenti yaratildi (`[ ][ ][ ] — [ ][ ][ ]`).
  * Har bir raqam kiritilganda avtomatik keyingi katakka o'tish, Backspace bosilganda oldingi katakni tozalash va unga qaytish, klaviatura chap/o'ng strelkalari bilan harakatlanish imkoniyatlari kiritildi.
  * 6 xonali kod to'liq nusxalab joylashtirilganda (paste), barcha kataklar bir zumda to'ldiriladi.
  * 6-raqam kiritilishi bilanoq tizimga avtomatik kirish (`onComplete`) chaqiriladi, "Kirish" tugmasini qayta bosish shart emas.
  * Glassmorphism, yumshoq neon focus border (`#38bdf8`), raqamli monospace shrift va mobil qurilmalarga to'liq moslashuvchanlik ta'minlandi.
- [x] 3-Vazifa: Natijalar va Testlar Sahifasidagi Bo'sh Holatlar (Empty State) Nafis Ko'rinishga Keltirildi (`frontend/src/pages/Results.tsx`, `frontend/src/pages/Tests.tsx`):
  * `Results.tsx`: Quruq "Hali natijalar yo'q" o'rniga nufuzli oltin kubok (🏆), "Hali natijalar mavjud emas" sarlavhasi, "Sizning natijalaringiz shu yerda jamlanadi. Birinchi testni topshirib, o'z rekordingizni o'rnating!" tavsifi va `[ 🚀 Testlarga o'tish ]` tugmasi bilan zamonaviy gradient karta o'rnatildi.
  * `Tests.tsx`: Faol testlar topilmaganda yoki qidiruv natijasi bo'sh bo'lganda (🔍) ilhomlantiruvchi karta va `[ 🔄 Qayta yuklash ]` hamda `[ Filtrni tozalash ]` tugmalari qo'shildi.
- [x] 4-Vazifa: Baza Seederi va 100% QA Test Qamrovi (`tests/test_cefr_mock_engine.py`):
  * `seed_cefr_mock_1`: 35 Listening + 35 Reading + 3 Writing + 4 Speaking (jami 77 ta savol) bazaga muvaffaqiyatli urug'lantirildi.
  * `test_admin_and_teacher_can_start_and_preview_attempt` testi yozildi: Superadmin va Ustoz testni boshlashi, javob saqlashi va topshirishi 100% PASS qildi.
  * `pytest tests/test_cefr_mock_engine.py -v`: 8 ta test 100% PASS (19.65s).
- [x] 5-Vazifa: Contabo VPS (`169.58.58.229` / `/opt/lms`) Zero-Downtime Deploy:
  * Serverdagi `bestway` loyihasiga (barcha konteynerlar, bazalar va portlar) mutlaqo teginilmadi va daxlsiz saqlandi.
  * Faqat `/opt/lms` doirasida `web` va `nginx` konteynerlari granular darajada yangilandi.
  * Jonli sayt va API larning 200 OK holati tasdiqlandi:
    - `https://grandec.uz/` $\rightarrow$ **HTTP 200 OK**
    - `https://grandec.uz/tests` $\rightarrow$ **HTTP 200 OK**
    - `https://grandec.uz/api/health/` $\rightarrow$ **HTTP 200 OK**
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.74. Rasmiy Versiya v1.83.0: Referal Kartasi To'liq Qayta Ishlandi, 4 ta Statistika Kartalari Qayta Tiklandi va AI Esse Mavzusi Qo'shtirnoqlari Tozalandi
- [x] 1-Vazifa: Referal Blokini Qayta Yozish (`frontend/src/pages/Dashboard.tsx`, `frontend/src/components/ReferralCard.tsx`):
  * Eskirgan va ulkan `MUKOFOT VA DO'STLAR DASTURI` bloki, o'ngdagi bo'sh div va adashgan nusxalash ikonalari butunlay olib tashlandi.
  * O'rniga ixcham, nafis, 1 qatorlik gorizontal banner kiritildi: sovg'a belgisi (🎁), do'stga bepul test taqdim etish matni, havolani avtomatik olish, bir bosishda nusxalash (`📋`) va Telegramga to'g'ridan-to'g'ri ulashish (`✈️ Ulashish`) tugmasi.
  * `AuthUser` interfeysiga `referral_code` qo'shildi va `useToast` orqali muvaffaqiyatli xabarnoma ulandi.
- [x] 2-Vazifa: AI Esse Studiyasidagi Uchtalik Qo'shtirnoq Xatosi Tuzatildi (`frontend/src/pages/Dashboard.tsx`, `frontend/src/i18n/translations.json`):
  * `translations.json` (UZ, RU, EN) dagi `dashboard.today_topic_title` matnlaridagi ortiqcha tashqi qo'shtirnoqlar (`“... ”`, `«... »`) tozalab tashlandi.
  * `Dashboard.tsx` dagi tashqi `&ldquo;` va `&rdquo;` olib tashlanib, `.replace(/^["“«\s]+|["”»\s]+$/g, '')` sanitizatori o'rnatildi. Natijada `"""Alisher Navoiy..."""` takrorlanishi butunlay yo'qoldi.
- [x] 3-Vazifa: 4 ta Statistika Kartasini Qayta Tiklash va To'liq Solid Dizayn:
  * `.dash-stat-card` uchun yo'q bo'lgan fon va chegaralar to'liq o'rnatildi: `background: var(--card)`, `border: 1px solid var(--border)`, `borderRadius: 18`, `boxShadow: 0 2px 10px rgba(0, 0, 0, 0.04)`.
  * Tailwind va CSS Grid kombinatsiyasi orqali mobil va desktop moslashuvchanligi kafolatlandi (`grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6`, `repeat(auto-fit, minmax(220px, 1fr))`).
  * Barcha 4 ta karta (Yechilgan testlar, Yozilgan esselar, O'rtacha natija, Kundalik faollik) to'laqonli, ravshan va chiroyli holatga keltirildi.
- [x] 4-Vazifa: Qurilish va Contabo VPS (`169.58.58.229`) Zero-Downtime Deploy:
  * `npm --prefix frontend run build` 2.59 soniyada 0 ta xato bilan muvaffaqiyatli qurildi.
  * `python manage.py check`: 0 ta xato.
  * Serverdagi `bestway` loyihasiga mutlaqo teginilmadi va uning 7 ta konteyneri to'liq sog'lom saqlandi.
  * `web` konteyneri granular yangilandi va tekshirildi:
    - `https://grandec.uz/dashboard` $\rightarrow$ **HTTP 200 OK**
    - `https://grandec.uz/` $\rightarrow$ **HTTP 200 OK**
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.73. Rasmiy Versiya v1.82.0: Minified React Error #310 va Hook Qoidasi Tuzatildi, Test Urinishlari Idempotentligi va Haqiqiy Dashboard Statistikasi (9.0.0-Bosqich)
- [x] 1-Vazifa: Minified React Error #310 ni Yo'qotish (`frontend/src/pages/tests/EnglishExamInterface.tsx`):
  * React Hook qoidasi (`useMemo`, `useState`, `useEffect`, `useCallback`, `useRef`) qat'iy tartibga keltirildi: barcha hooklar va memoizatsiya qilingan o'zgaruvchilar (`dynamicHeadingsList`, `dynamicStatementsList`, `assignedMapRooms`, `usedHeadings`, `isMapQuestion`, `isHeadingsQuestion`, `isMatchingStatements`, `isTfngQuestion`, `isInlineGap`) shartli qaytishlardan (`if (loading)`, `if (err && !attempt)`, `if (resultData)`) oldin eng yuqori darajada e'lon qilinishi ta'minlandi.
  * O'zgaruvchilar null-xavfsiz holatga keltirildi (`questions = attempt?.questions || []`, `currentQ = questions[currentQIndex] || null`, `currentPassage = passages[currentPassageIndex] || passages[0] || currentQ?.passage || null`).
  * Frontend `npm --prefix frontend run build` 2.17 soniyada 0 ta xato bilan muvaffaqiyatli qurildi.
- [x] 2-Vazifa: "Failed to Fetch" & Test Attempts (400/500) Xatosini Bartaraf Etish (`apps/tests/services.py`, `apps/tests/views.py`):
  * `StartAttemptService.execute`: Talabada faol, vaqti o'tmagan attempt mavjud bo'lganda `ValueError` tashlash o'rniga mavjud `active_attempt` xavfsiz qaytariladi (idempotentlik ta'minlandi).
  * `IntegrityError` yuz berganda parallel boshlangan in-progress attempt qaytariladi.
  * `StartAttemptView.post`: `transaction.atomic()` bilan o'ralib, xatolik yuz berganda tranzaksiya toza rollback qilinishi ta'minlandi.
- [x] 3-Vazifa: Dashboarddagi Soxta Statistikani Tozalash va Haqiqiy 0-Holat (`frontend/src/pages/Dashboard.tsx`, `apps/results/views.py`, `apps/results/serializers.py`):
  * `Dashboard.tsx`: Barcha sun'iy qotirilgan sonlar (`|| 24`, `|| 7`, `essaysCountVal = 16`, `340 XP`, `|| 18 ta o'tgan`, `+12% bu oy`) olib tashlandi.
  * Yangi foydalanuvchilar uchun 0 ta test, 0 ta esse, 0% o'rtacha natija toza ko'rsatiladi va `testsTakenVal === 0 && essaysCountVal === 0` holatida maxsus ilhomlantiruvchi taklif kartasi `[ 🚀 Boshlang'ich testni yechish ]` chiqadi.
  * `apps/results/serializers.py` va `views.py`: `ResultStatsSerializer` ga `total_essays_submitted` qo'shildi va real esse topshiriqlari hisoblab beriladi.
- [x] 4-Vazifa: QA Test Qamrovi va Idempotentlik Kafolati (`tests/test_cefr_mock_engine.py`):
  * `test_start_attempt_returns_existing_active_attempt_idempotently`: Ikkinchi marta start chaqirilganda bir xil faol attempt qaytishi sinovdan o'tkazildi (100% PASS).
  * `test_result_stats_includes_essays_and_zero_state`: Yangi o'quvchi uchun 0-holat va `total_essays_submitted` qiymatlari to'g'ri qaytishi tekshirildi (100% PASS).
  * `pytest tests/test_cefr_mock_engine.py -v`: 7 ta test 100% PASS (27.49s).
- [x] 5-Vazifa: Contabo VPS (`169.58.58.229` / `/opt/lms`) Xavfsiz Deploy:
  * Serverdagi `bestway` loyihasiga mutlaqo teginilmadi va uning barcha 7 ta konteyneri (`education-backend`, `bestway-prod-assessment-worker-1`, `education-frontend`, `bestway-prod-game-scheduler-1`, `bestway-prod-telegram-bot-1`, `education-postgres`, `education-cache`) 100% sog'lom va daxlsiz saqlandi.
  * `docker compose up -d --build web` orqali faqat LMS platformasining web konteyneri granular yangilandi.
  * CEFR Mock Test 12 bazada to'liq yangilandi (77 ta savol).
  * Endpointlar tekshirildi:
    - `https://grandec.uz/` -> HTTP 200 OK
    - `https://grandec.uz/tests` -> HTTP 200 OK
    - `https://grandec.uz/api/v1/healthz/` -> HTTP 200 OK
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.72. Rasmiy Versiya v1.81.0: 100% Ma'lumotlar Bazasi va Admin Panelga Bog'langan CEFR / CD-IELTS Imtihon Dvigateli (8.7.0-Bosqich)
- [x] 1-Vazifa: Django Modellar va Admin Paneli Kengaytmasi (`apps/tests/models.py`, `apps/tests/admin.py`, `apps/tests/serializers.py`):
  * `Question.QuestionType` ga rasmiy kompyuter imtihoni turlari kiritildi: `MULTIPLE_CHOICE`, `INLINE_GAP_FILL`, `MAP_LABELING`, `HEADING_MATCHING`, `MATCHING`, `TRUE_FALSE_NOT_GIVEN`, `SHORT_ANSWER`.
  * `Question.question_type` maydoni uzunligi 32 belgiga oshirildi va migratsiya (`0014_alter_question_question_type.py`) yaratildi.
  * `QuestionAdmin.get_inlines()` orqali Django Admin panelida har bir savol turi uchun mos inline variantlar (`ChoiceInline`, `GapBlankInline`, `MatchingPromptInline`, `MatchingOptionInline`) dinamik chiqishi ta'minlandi.
  * DRF `_student_question_payload()` serializeriga `config` uzatish qo'shildi (`is_correct` maxfiyligi qat'iy saqlandi).
- [x] 2-Vazifa: Backend Avto-Baholash va Javoblarni Saqlash Xizmatlari (`apps/tests/services.py`):
  * `SaveAnswerService`: `INLINE_GAP_FILL`, `SHORT_ANSWER`, `MAP_LABELING`, `HEADING_MATCHING`, `TRUE_FALSE_NOT_GIVEN`, `MULTIPLE_CHOICE` savollari uchun javoblarni avto-saqlash va validatsiya qo'shildi.
  * `SubmitAttemptService`: Barcha yangi savol turlari uchun baholash integratsiyasi (`INLINE_GAP_FILL` bo'shliqlar va matn orqali, `MAP_LABELING`, `HEADING_MATCHING`, `MATCHING`, `TRUE_FALSE_NOT_GIVEN` to'g'ri variantlar orqali 100% to'g'ri baholanadi).
- [x] 3-Vazifa: To'liq Dinamik Frontend va Komponentlar (`frontend/src/pages/tests/EnglishExamInterface.tsx`, `frontend/src/pages/tests/CefrExamComponents.tsx`):
  * Barcha statik (hardcoded) massivlar olib tashlandi: `HeadingsMatchingView` sarlavhalari, `MatchingStatementsView` fikrlari va `CommunityCentrePlanSvg` xona variantlari 100% ma'lumotlar bazasidagi `currentQ.choices` dan dinamik olinadi.
  * Split-screen interfeys, autentik audio pleyer, to'liq ekranli anti-cheat kiosk rejimi va Cambridge drop cap matn formati ishga tushirildi.
  * Frontend `tsc -b && vite build` muvaffaqiyatli yakunlandi (0 ta xatolik, 3.10s).
- [x] 4-Vazifa: Seeder va 100% QA Test Qamrovi (`apps/tests/management/commands/seed_cefr_mock_1.py`, `tests/test_cefr_mock_engine.py`):
  * `seed_cefr_mock_1`: 35 Listening + 35 Reading + 3 Writing + 4 Speaking (jami 77 ta savol) to'liq yangi savol turlari va bazadagi variantlari bilan qayta urug'lantirildi.
  * `pytest tests/test_cefr_mock_engine.py -v`: 5 ta test 100% PASS (23.45s).
- [x] 5-Vazifa: Contabo VPS (`169.58.58.229` / `/opt/lms`) Xavfsiz Deploy:
  * Serverdagi `bestway` loyihasiga mutlaqo teginilmadi va 100% daxlsiz saqlandi.
  * `docker compose up -d --build web` orqali granular darajada yangilandi.
  * Bazaga `seed_cefr_mock_1 --reset` kiritildi.
  * Endpointlar tekshirildi: `https://grandec.uz/` (HTTP 200 OK), `https://grandec.uz/tests` (HTTP 200 OK).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.71. Rasmiy Versiya v1.80.0: Chek Yuklashda CSRF Xatosini Yo'qotish va Telegram Guruh Yordamchisi Boti (8.4.0-Bosqich)
- [x] 1-Vazifa: Chek Yuklashda "CSRF Failed" Xatosini Zudlik Bilan Bartaraf Etish (`apps/webapi/views_billing.py`, `apps/payments/services.py`, `frontend/src/lib/api.ts`, `frontend/src/components/CardPaymentModal.tsx`):
  * `CsrfExemptSessionAuthentication`: DRF sessiya tekshiruvidagi CSRF blokirovkasini to'liq bekor qiluvchi autentifikator yaratildi va `payment_receipt_upload_view`, `my_payment_receipts_view`, `receipt_review_view` ga ulandi.
  * `api.ts`: `getCsrfToken()` orqali agar mavjud bo'lsa `X-CSRFToken` hamda `Authorization: Bearer <token>` sarlavhalari yuborilishi ta'minlandi.
  * Chek yuklangach: 24 soatlik PRO TRIAL bir zumda yoqiladi (`grant_subscription`, `hours=24`, `is_trial=True`).
  * Telegram Superadmin xabarnomasi: Superadmin ID si (`5582178765`) ga to'lov cheki rasmi, to'lov summasi, foydalanuvchi ma'lumoti va `[✅ Tasdiqlash]`, `[❌ Rad etish]` tugmalari to'g'ridan-to'g'ri yuboriladi.
  * `CardPaymentModal.tsx`: Muvaffaqiyat xabari yangilandi: *"🎉 Chekingiz qabul qilindi! Admin tasdiqlaguncha 24 soatlik PRO TRIAL faollashtirildi."*
- [x] 2-Vazifa: Grand Education Telegram Botini Guruhlar Uchun Raqamli Yordamchiga Aylantirish (`apps/courses/models.py`, `apps/notifications/bot/group_assistant.py`, `apps/notifications/bot/handlers.py`):
  * `StudentGroup.telegram_chat_id`: Guruhlarni Telegram guruhlari bilan bog'lovchi yangi maydon va migratsiya (`0010_studentgroup_telegram_chat_id.py`).
  * Guruhga qo'shilganda: `ChatMemberHandler` va `StatusUpdate.NEW_CHAT_MEMBERS` orqali bot guruhga salomlashish va `/link_group` ko'rsatmasini yuboradi.
  * `/link_group <Guruh_Kodi>`: Ustoz guruhni platformadagi sinfiga bir zumda bog'laydi.
  * `/davomat` va `/davomat_yakun`: Guruhda jonli interaktiv davomat sessiyasi ochilib, o'quvchilar `[ 🟢 Keldim / Darsdaman ]` tugmasini bosganda ro'yxat jonli yangilanadi. Yakunlangach, LMS `AttendanceSession` va `AttendanceRecord` ga to'liq qayd etiladi.
  * `/yangi_test` va `/test`: Guruhga test nomi, vaqti, savollar soni, PIN-kodi va Mini App `[ 🚀 Testni Boshlash (Web App) ]` tugmasi bilan e'lon qilinadi.
  * `/leaderboard` va `/reyting`: Guruh o'quvchilari natijalari (🥇, 🥈, 🥉), guruh o'rtacha foizi va eng ko'p xato qilingan mavzu tahlili bilan chiroyli chiqadi.
  * `/ustoz`: Shaxsiy chatda ustoz kabineti, barcha guruhlar holati va boshqaruv menyusi.
- [x] 3-Vazifa: Sinov va Sifat Nazorati:
  * `python manage.py check`: 0 ta xato.
  * `npm --prefix frontend run build`: 0 ta xato (3.22s).
  * `pytest tests/test_billing_csrf_and_group_bot.py -v`: 5 ta test 100% PASS.
  * Barcha daxlsizlik va zero-AI mualliflik talablari bajarildi.

### 2.70. Rasmiy Versiya v1.79.0: Bazadagi Eski Testlar va Guruhlarni Xavfsiz Tozalash (8.3.0-Bosqich)
- [x] 1-Vazifa: Xavfsiz Tozalash Boshqaruv Buyrug'i (`apps/tests/management/commands/purge_tests_and_groups.py`):
  * Testlar va ularning bog'liq jadvallari: `StudentAnswer`, `GapResponse`, `MatchingResponse`, `AttemptSectionProgress`, `ExamWrittenBridge`, `Certificate`, `ResultSectionScore`, `Result`, `TestAttempt`, `Choice`, `GapBlank`, `MatchingPair`, `MatchingOption`, `MatchingPrompt`, `Question`, `ReadingPassage`, `ExamSection`, `ExamScoringProfile`, `Test`.
  * Guruhlar va ularning bog'liq jadvallari: `GroupEnrollment`, `HomeworkSubmission`, `Homework`, `AttendanceRecord`, `AttendanceSession`, `WeeklyGroupReport`, `StudentTuition`, `EssayAssignment`, `TeacherSponsorship`, `StudentGroup`.
  * Daxlsiz saqlanuvchi ma'lumotlar kafolati: `User` (barcha Admin, Ustoz, O'quvchi hisoblari), `UserSubscription`, `PaymentReceipt`, `EssaySubmission`, `EssayTopic` 100% o'zgarmas saqlanadi.
  * Xavfsizlik opsiyalari: `--dry-run` orqali o'chiriladigan ob'ektlar hisoboti, `--confirm` orqali atomik tranzaksiya ichida boladan-otaga tartibli tozalash.
- [x] 2-Vazifa: Mahalliy Test va Integratsiya:
  * `--dry-run` testi: 1722 ta ob'ekt o'chirishga rejalashtirildi, 0 ta daxlsiz ma'lumotga tegilmadi.
  * `--confirm` ijrosi: 1722 ta eski test va guruh ob'ektlari muvaffaqiyatli tozalandi.
  * Idempotentlik tekshirildi: 0 ta qoldiq ob'ekt.
  * Daxlsiz hisoblar yaxlitligi: Admin va ustoz hisoblari to'liq butun.
- [x] 3-Vazifa: Production VPS (`169.58.58.229` / `/opt/lms`):
  * Xavfsiz git sync va `purge_tests_and_groups --confirm` buyrug'ini bajarish.
  * Serverdagi `bestway` loyihasiga mutlaqo teginilmadi va 100% daxlsiz saqlandi.
  * Endpoint salomatligi: `curl -fsS https://grandec.uz/healthz/` (HTTP 200 OK).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.69. Rasmiy Versiya v1.78.0: Esse Tekshiruvida 0 Ballarni Qabul Qilish va B2B Enterprise Portali Empty State & Markaz Yaratish (8.2.0-Bosqich)
- [x] 1-Vazifa: Esse Tekshirishda "0 Ball" Qabul Qilinmaslik Xatosi Bartaraf Etildi (`EssayTeacherReview.tsx`, `apps/webapi/views_essays.py`, `apps/essays/services.py`, `apps/essays/views.py`):
  * `isScoreMissing = (val: any) => val === undefined || val === null || val === ''`: 0 ball (`0`, `0.0`, `"0"`) qonuniy va to'laqonli baho sifatida qabul qilinadigan qilindi.
  * `EssayTeacherReview.tsx`: Sahifa yuklanganda barcha 12 mezon standart 0 ga preset qilinadi; har bir mezon maksimal balliga ko'ra dinamik qadamlar (1, 2, 3, 7-mezonlar 2 ballgacha; 4-6, 8-12-mezonlar 1.5 ballgacha) ulandi; jami ball rasmiy 20 ballik shkalada hisoblanadi.
  * Backend validatsiyasi: `apps/webapi/views_essays.py` va `apps/essays/services.py` da 0.0 ballari `None` yoki `blank` xatoligi bermasdan to'g'ri qabul qilinib, bazada `final_score` aniq jamlanadi.
- [x] 2-Vazifa: Enterprise Portali Cheksiz Loading Xatosi va Bo'sh Holat (Empty State) Interfeysi (`EnterpriseDashboard.tsx`, `apps/organizations/views.py`, `urls.py`, `apps/webapi/urls.py`):
  * API marshrutlari `/api/v1/enterprise/dashboard/`, `/api/v1/enterprise/students/bulk-import/`, `/api/v1/enterprise/centers/create/` to'g'rilandi.
  * `try / catch / finally` blokida xatolik yuz berganda ham `setLoading(false)` chaqirilishi va do'stona xabar ko'rsatilishi kafolatlandi.
  * Bo'sh holat (Empty State): O'quv markazi bo'lmagan foydalanuvchilar uchun chiroyli kartochka: *"Hozircha birorta ham o'quv markazi mavjud emas"* va katta tilla rangli `[➕ Yangi O'quv Markazi Qo'shish]` tugmasi chiqarildi.
  * `CreateCenterModal`: Markaz nomi, manzili, aloqa telefoni, filiallar soni (1..10) va o'quvchilar limiti (50..500) kiritilib, markaz va uning filiallari bazaga yaratilishi ta'minlandi (`POST /api/v1/enterprise/centers/create/`).
  * Bir nechta markazi bo'lgan foydalanuvchilar uchun markazlararo o'tish selektori va filiallararo raqobat, ustozlar reytingi va test natijalari kartalari faol holatda render qilinadi.
- [x] 3-Vazifa: Sifat Nazorati va Zero-Downtime VPS Deploy:
  * `oxlint`: 0 ta xatolik (73 ta ogohlantirish, 0 errors).
  * `npm --prefix frontend run build`: 0 ta xatolik (2.71s).
  * `python manage.py check`: 0 ta xatolik.
  * `pytest tests/test_zero_scores_and_enterprise.py -v`: 3 ta test 100% PASS.
  * `pytest tests/test_audit_fixes.py tests/test_strategic_features.py -q`: 14 ta test 100% PASS.
  * Git mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * Production VPS (`169.58.58.229` / `/opt/lms`): faqat `grandec` yangilanadi, `bestway` 100% daxlsiz saqlanadi.

### 2.68. Rasmiy Versiya v1.77.1: RBAC Sinov Akkauntlari Seed Komandasi (Admin & Tasdiqlangan Ustoz)
- [x] 1-Vazifa: Django Idempotent Management Command (`apps/accounts/management/commands/seed_accounts.py`):
  * Bosh Administrator: `admin.grandec@gmail.com` (`Grandec Superadmin`), parol: `GrandAdmin2026!`, roli: `admin`, `is_staff=True`, `is_superuser=True`, `plan="ADMIN_UNLIMITED"`, kvotalar: 9999.
  * Tasdiqlangan Ustoz: `ustoz.grandec@gmail.com` (`Hamid Olimjon`), parol: `GrandUstoz2026!`, roli: `teacher`, `can_create_test=True`, `can_create_essay_topic=True`, `is_staff=False`, `is_superuser=False`, `plan="PRO"`, kvotalar: 50 ta test, 10 ta esse.
  * Namuna faol sinf/guruh: "11-A Ona tili guruhi", taklif kodi: `GR-11A`, xavfsiz token generatsiyasi va ustozga biriktirilishi.
- [x] 2-Vazifa: Mahalliy va Jonli VPS Verifikatsiyasi:
  * Mahalliy muhitda `seed_accounts` va DRF auth testi: 100% muvaffaqiyatli.
  * Production VPS (`169.58.58.229` / `/opt/lms`): Buyruq muvaffaqiyatli bajarildi, admin va ustoz profillari yaratildi.
  * Jonli API orqali autentifikatsiya testi (`https://grandec.uz/api/auth/login/`):
    - Admin: HTTP 200 OK, `role: 'admin'`, `is_platform_admin: True`, `plan: 'ADMIN_UNLIMITED'`, `is_premium: True`.
    - Ustoz: HTTP 200 OK, `role: 'teacher'`, `is_platform_admin: False`, `has_pro_access: True`.
  * Public endpoint salomatligi: `https://grandec.uz/` (HTTP 200 OK).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * Serverdagi `bestway` loyihasiga mutlaqo teginilmadi, 100% daxlsiz saqlandi.

### 2.67. Rasmiy Versiya v1.77.0: RBAC Root Admin Immunity, Maxsus Rol Dashboardlari va Ustoz Xatolar Tahlili (8.1.0-Bosqich)
- [x] 1-Vazifa: Administratorlar Uchun Paywallni Yo'qotish va Root Immunity (`apps/payments/entitlements.py`, `apps/payments/ai_quota.py`, `apps/subscriptions/services/quota.py`, `apps/accounts/serializers.py`, `LimitExceededModal.tsx`):
  * `get_effective_entitlement(user)`: Administrator, staff yoki superuser (`role in ('admin', 'center_admin')`, `is_staff`, `is_superuser`) uchun to'g'ridan-to'g'ri `SOURCE_OVERRIDE` bilan cheksiz testlar, matnli va rasmli esselar, nol cooldown bilan `Entitlement` qaytaradi.
  * `ai_quota.py` va `QuotaService`: `check_essay_quota`, `check_test_quota`, `check_arena_quota` metodlarida admin va staff foydalanuvchilariga paywall mutlaqo chiqmaydi (`allowed=True`, `remaining=999999`).
  * `UserProfileSerializer`: Adminlar uchun `plan="ADMIN_UNLIMITED"`, `tariff="ADMIN"`, `is_paid=True`, `is_premium=True`, `has_pro_access=True` qaytaradi.
  * Frontendda `LimitExceededModal`: Admin / staff foydalanuvchisi tizimda bo'lsa darhol `null` qaytaradi, to'lov yoki obuna so'ralmaydi.
  * `Dashboard.tsx` va `Layout.tsx`: Admin foydalanuvchilarga "Tarif: Bepul" yoki "[⚡️ Obunani faollashtirish]" o'rniga maxsus binafsha-oltin nishon `👑 Tizim Administratori (Root Access)` chiqarildi.
- [x] 2-Vazifa: Rollar Bo'yicha Maxsus Dashboardlar va Navigatsiya (`DashboardRouter.tsx`, `Layout.tsx`, `App.tsx`):
  * `/dashboard` yo'nalishi `DashboardRouter` orqali dinamik boshqariladi:
    - `admin` yoki `center_admin` $\to$ `/panel` (Tizim boshqaruv paneli);
    - `teacher` $\to$ `TeacherDashboard` (O'qituvchi Kabineti);
    - `student` $\to$ `Dashboard` (O'quvchi kabineti).
  * Yon menyu (`Layout.tsx`) rollar bo'yicha saralandi:
    - Ustozlar uchun: O'qituvchi Kabineti (`/dashboard`), Mening Guruhlarim (`/groups`), Yangi Test Yaratish (`/tests/create`), Mening Testlarim (`/tests`), O'quvchilar (`/teacher`), AI Test Konvertor (`/teacher/ai-converter`), Esse Tekshiruvi (`/teacher/essays`), Tahlillar (`/analytics`), CSV Import (`/import`).
    - Adminlar uchun: Tizim Statistikasi (`/panel`), To'lov Cheklari (`/panel/tuition`), O'qituvchilarni Boshqarish (`/panel/users`), Barcha Testlar Nazorati (`/panel/tests`), O'quv Markazlari (`/enterprise`).
    - O'quvchilar uchun: Boshqaruv paneli (`/dashboard`), CBT Testlar (`/tests`), AI Esse Studiyasi (`/essays`), 1v1 Arena (`/arena`), Natijalar va Tahlil (`/results`), Titul Skaner (`/tests/scan-omr`).
- [x] 3-Vazifa: Ustoz Xatolar Tahlili (Teacher Mistake Inspector):
  * Backend API:
    - `GET /api/v1/teacher/tests/<test_id>/analytics/`: Savollar bo'yicha to'g'ri/xato foizlari va eng ko'p o'quvchilar adashgan top 5 savollar tahlili.
    - `GET /api/v1/teacher/attempts/<attempt_id>/details/`: Talabaning test urinishi, savollar matni, variantlar ro'yxatida o'quvchi tanlagan javob vs to'g'ri javob, rasmiy tushuntirish va AI dalillari (`apps/tests/views_teacher_inspector.py`).
    - Ruxsatsiz talabalar boshqalarning xatolarini ko'ra olmasligi uchun 403 Forbidden RBAC himoyasi ta'minlandi.
  * Frontend UI:
    - `TeacherGradebook.tsx`: Natijalar jadvalidagi har bir o'quvchi qatoriga `[🔍 Xatolar tahlili]` tugmasi qo'shildi.
    - `StudentAttemptReviewModal.tsx`: O'quvchi ismi, xom ball, foiz, Rasch bali, vaqti, savollar bo'yicha "Barchasi", "❌ Xatolar", "✅ To'g'ri" filtrlari, variantlarda xato (qizil) va to'g'ri (yashil) indikatorlar, tushuntirishlar va chop etish funksiyasi.
- [x] 4-Vazifa: Sifat Nazorati va Zero-Downtime VPS Deploy:
  * `oxlint`: 0 ta xatolik.
  * `npm --prefix frontend run build`: 0 ta xatolik (2.46s).
  * `pytest tests/test_rbac_and_mistake_inspector.py`: 7 ta test 100% PASS.
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * VPS (`169.58.58.229` / `/opt/lms`): `web`, `bot`, `celery-worker`, `nginx` yangilandi, `bestway` 100% daxlsiz saqlandi.
  * Jonli verifikatsiya: `https://grandec.uz/healthz/` (HTTP 200 OK), `https://grandec.uz/` (HTTP 200 OK).

### 2.66. Rasmiy Versiya v1.76.0: Soxta Sharhlarni Butunlay Yo'qotish va Telegram Tasdiqli Jonli Sharhlar Tizimi
- [x] 1-Vazifa: Barcha Soxta Ma'lumotlarni Tozalash va Modellarni Moslash:
  * `Landing.tsx` dagi barcha qotirilgan (hardcoded) fake sharhlar ("Diyorbek", "Malika", "Jasur", "Shahlo", "Azizbek", "Nilufar") butunlay olib tashlandi.
  * Bosh sahifadagi fikrlar bloki faqat backend API (`GET /api/v1/feedback/public/`) orqali dinamik yuklanadigan qilindi.
  * Tasdiqlangan sharhlar bo'lmaganda soxta odamlar o'rniga nafis va toza chaqiruv kartochkasi ("Birinchi bo'lib o'z bahoyingizni qoldiring!") va `[💬 Fikr bildirish]` tugmasi chiqarildi.
  * `UserFeedback` modeliga (`apps/notifications/models.py`) `is_published = models.BooleanField(default=False, db_index=True)` maydoni va `0012_userfeedback_is_published.py` migratsiyasi qo'shildi. `UserFeedbackAdmin` modelida `is_published` tahrirlanadigan qilindi.
- [x] 2-Vazifa: Telegram Botga Tezkor Xabarnoma va 1-Klikda Tasdiqlash / Rad Etish:
  * Foydalanuvchi saytdan fikr yuborgan zahoti (`POST /api/v1/feedback/`), Admin Telegramiga (`5582178765`) to'liq xabar va inline tugmalar yuboriladi: `[✅ Saytda chiqarish]` (`publish_feedback_<id>`) va `[❌ Rad etish]` (`reject_feedback_<id>`).
  * Telegram botida `admin_publish_feedback_callback` va `admin_reject_feedback_callback` handlerlari qo'shildi (`apps/notifications/bot/handlers.py`):
    - Admin `[✅ Saytda chiqarish]` ni bossa: bazada `is_published = True` belgilanadi, xabar tahrirlanib "✅ Ushbu sharh tasdiqlandi va saytda chiqarildi!" ga aylanadi va alert chiqadi.
    - Admin `[❌ Rad etish]` ni bossa: `is_published = False` saqlanib, xabar "❌ Ushbu sharh rad etildi (saytda ko'rinmaydi)" ga o'zgaradi.
- [x] 3-Vazifa: Ommaviy Sharhlar API Endpointi:
  * `PublicFeedbackListView` (`apps/webapi/views_feedback.py`, `apps/webapi/urls.py`): `GET /api/v1/feedback/public/` faqat `is_published=True` sharhlarni muallif ismi, roli, yulduzcha bahosi, kategoriyasi va sanasi bilan JSON ko'rinishida taqdim etadi.
  * Frontend `FeedbackApi.listPublic()` integratsiya qilindi (`frontend/src/lib/api.ts`).
- [x] 4-Vazifa: Sifat Nazorati va Zero-Downtime VPS Deploy:
  * `tests/test_feedback_approval.py`: 5 ta yangi test 100% PASS (shaxsiy va anonim fikr, bot orqali tasdiqlash/rad etish, ruxsatsiz foydalanuvchilar himoyasi).
  * `oxlint`: 0 ta xatolik.
  * `npm --prefix frontend run build`: 0 ta xatolik (2.32s).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * VPS (`169.58.58.229` / `/opt/lms`): `web`, `bot` yangilandi, `bestway` 100% daxlsiz saqlandi.
  * Jonli verifikatsiya: `https://grandec.uz/api/v1/feedback/public/` (HTTP 200 OK), `https://grandec.uz/healthz/` (HTTP 200 OK).

### 2.65. Rasmiy Versiya v1.75.0: Ustozlar Guruhi Taklif Havolasi, Referal Dvigateli, Viral 9:16 Score Card va Telegram Deep-Linking
- [x] 1-Vazifa: Ustozlar Guruhiga 1-Click Taklif Havolasi (`/join/:token`):
  * `StudentGroup` modeliga xavfsiz URL-token (`invite_token`, 64 belgi, unikal, indekslangan) qo'shildi (`apps/courses/models.py`).
  * `find_group_by_token_or_code` va `join_group_by_token` servis funksiyalari yaratildi (`apps/courses/group_service.py`), ham `invite_token`, ham `invite_code` (#GR-XXX) orqali guruhga qo'shilish va avtomatik 365 kunlik PRO tarifini ulash ta'minlandi.
  * Ommaviy preview va a'zolikka kirish API endpointlari yoqildi: `GET /api/v1/groups/join/<token>/` va `POST /api/v1/groups/join/<token>/` (`apps/webapi/views_school.py`, `apps/webapi/urls.py`).
  * Frontendda `/join/:token` sahifasi (`JoinGroup.tsx`) yaratildi: Guruh nomi, fani, o'qituvchisi, o'quvchilar soni, PRO imtiyozlari kartochkasi, tizimga kirganlar uchun 1-click a'zolik va mehmonlar uchun ro'yxatdan o'tish/Telegram kirish yo'naltirishlari.
  * Ustozlar dashboardidagi guruh kartasiga (`Groups.tsx`) `[📋 Taklif havolasi]` va `[✈️ Telegram]` 1-click ulashish tugmalari joylashtirildi.
- [x] 2-Vazifa: "Do'stingni taklif qil" Referal va Bonus Tizimi:
  * `User` modeliga `referral_code`, `bonus_tests` va `bonus_essays` maydonlari qo'shildi; `ReferralHistory` modeli yaratildi (`apps/accounts/models.py`, `admin.py`).
  * `apply_referral_reward` servisida referal orqali ro'yxatdan o'tgan foydalanuvchiga va taklif qiluvchiga +1 ta Mock Test va +1 ta AI Esse bonusi qo'shilishi va taklif qiluvchiga Telegram xabarnoma yuborilishi amalga oshirildi (`apps/accounts/services/referral.py`).
  * `QuotaService` (`apps/subscriptions/services/quota.py`): Bepul foydalanuvchi sinov limiti `FREE_LIMIT + bonus` sifatida dinamik hisoblanadigan qilindi.
  * API endpointlari: `GET /api/v1/referrals/my-code/` va `POST /api/v1/referrals/apply/` (`apps/webapi/views_referral.py`).
  * Frontendda oltin gradientli `ReferralCard.tsx` vidjeti yaratilib, `Dashboard.tsx` va `Profile.tsx` sahifalariga o'rnatildi.
  * Yangi marshrut `/r/:code` (`ReferralRedirect.tsx`) qo'shilib, havoladan kelgan foydalanuvchini ro'yxatdan o'tishga yo'naltiradi va bonusni avtomatik biriktiradi.
- [x] 3-Vazifa: 9:16 Instagram Stories & Telegram Natija Kartochkasi (Viral Score Card):
  * `ScoreCardModal.tsx`: 1080x1920 (9:16) vertikal formatdagi HTML5 Canvas generatori yaratildi. Humo qanoti nishoni, neon neon gradusi, baho medali, statistika ko'rsatkichlari (aniqlik %, tezlik, to'g'ri javoblar soni), QR-kod tekshiruvi integratsiya qilindi.
  * Yuklab olish (`[📥 Rasmni saqlash (.png)]`) va mobil/desktop Web Share API orqali to'g'ridan-to'g'ri Telegram/Stories'ga ulashish (`[✈️ Telegram / Stories'ga ulashish]`) taqdim etildi.
  * Test natijalari sahifasida (`TestAddictiveResults.tsx`) va Esse natijasida (`EssayResult.tsx`) yorqin `[📲 Natijani Stories'ga ulashish (9:16)]` tugmasi ulandi.
- [x] 4-Vazifa: Telegram Bot Deep-Linking (`@uz_essaygrader_bot`):
  * `/start group_<token>` (va `join_`, `GR-`): Guruhga avtomatik biriktirish, PRO tarifini yoqish va TMA webapp tugmasini qaytarish.
  * `/start test_<id>`: Test ma'lumotlari kartasi va to'g'ridan-to'g'ri TMA mini app testini ochish.
  * `/start ref_<code>`: Xush kelibsiz bonusi bilan do'st taklifini rasmiylashtirish va +1 test, +1 esse sovg'a qilish.
- [x] 5-Vazifa: Sifat Nazorati va Zero-Downtime VPS Deploy:
  * `oxlint`: 0 ta xatolik (Found 74 warnings and 0 errors).
  * `npm --prefix frontend run build`: 0 ta xatolik (Vite v8.3.5, 3.05s).
  * `pytest tests/test_growth_referrals.py`: 9 ta yangi test 100% PASS.
  * `pytest tests/test_telegram_bot_features.py`: 27 ta test 100% PASS.
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * VPS (`169.58.58.229` / `/opt/lms`): `web`, `nginx`, `bot` yangilanadi, `bestway` 100% daxlsiz saqlanadi.
  * Jonli verifikatsiya: `https://grandec.uz/healthz/` (HTTP 200 OK), `https://grandec.uz/` (HTTP 200 OK).

### 2.64. Rasmiy Versiya v1.74.0: Test Start Barqarorligi, CEFR Mobile Layout, In-App Feedback va Jonli Fikrlar
- [x] 1-Vazifa: Test Start Barqarorligi va Oq Ekran Yiqilishini Bartaraf Etish (`apps/tests/services.py`, `apps/tests/views.py`, `ErrorBoundary.tsx`, `TakeTest.tsx`, `EnglishExamInterface.tsx`):
  * `StartAttemptService.execute`: `access_type`, `access_pin`, `assigned_group` qiymatlarida null-safe himoya o'rnatildi.
  * Xatoliklar turi bo'yicha maxsus istisnolar (`TestPinRequiredError`, `TestInvalidPinError`, `TestAccessDeniedError`) kiritildi va frontendga toza 400/403 JSON qaytarildi (`PIN_REQUIRED`, `INVALID_PIN`, `LIMIT_EXCEEDED`).
  * `AttemptSectionProgress` obyektlari `try/except` xavfsiz blokida yaratilishi ta'minlandi.
  * Frontendda `ErrorBoundary.tsx` komponenti yaratilib, xatolik yuz berganda oq ekran o'rniga xushmuomala xatolik xabari va `[🔙 Testlar ro'yxatiga qaytish]` tugmasi taqdim etildi.
  * Imtihondan chiqishda adashib bosilib ketishning oldini oluvchi tasdiqlash modali (`[Chiqishni tasdiqlash]`) kiritildi va kiosk rejimida fullscreen to'liq bekor qilinishi kafolatlandi.
- [x] 2-Vazifa: CEFR Mock Imtihonining Mobil Layouti va Tab Navigatsiyasi (`EnglishExamInterface.tsx`):
  * Mobilda matn va savollar bir-birini siqib qo'ymasligi uchun ikkita qulay tab o'rnatildi: `[📖 Matn / Passage]` va `[❓ Savollar / Questions]`.
  * Yuqori panel mobilda ixchamlashtirildi: Qolgan vaqt taymeri, audio pleyer, fullscreen va chiqish tugmalari bir chiziqda qulay joylashtirildi.
  * Savollar palitrasi gorizontal scroll bilan ixcham qilindi.
- [x] 3-Vazifa: Foydalanuvchilar Fikrlari va Admin Bot Ogohlantirishi (`UserFeedback`, `FeedbackModal.tsx`, `Landing.tsx`, `Dashboard.tsx`):
  * `UserFeedback` modeli (`apps/notifications/models.py`) va uning `0011_userfeedback.py` migratsiyasi yaratildi (rating 1-5, kategoriya, xabar, foydalanuvchi/telefon).
  * `POST /api/v1/feedback/` endpointi orqali admin Telegram profiliga (`ADMIN_TELEGRAM_ID`: 5582178765) tezkor xabarnoma yuborilishi ulandi.
  * Bosh sahifaga (`Landing.tsx`) 6 ta ilhomlantiruvchi o'quvchi va ustoz yutuqlari kartochkasi (BMB Milliy sertifikat A+ 94%, IELTS 7.5, Attestatsiya 92 ball va h.k.) qo'shildi.
  * Dashboard va Landing sahifalariga `[💬 Fikr yoki taklif]` tugmasi va `FeedbackModal` modal oynasi ulandi.
- [x] 4-Vazifa: Sifat Nazorati va Zero-Downtime VPS Deploy:
  * `npm --prefix frontend run lint`: 0 ta xatolik.
  * `npm --prefix frontend run build`: 0 ta xatolik (2.18s).
  * `pytest tests -q`: 1306 ta test 100% PASS (0 failed, 80 subtests passed).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * VPS (`169.58.58.229` / `/opt/lms`): `web`, `nginx`, `bot`, `celery-worker`, `celery-beat` yangilandi, `bestway` 100% daxlsiz saqlandi.
  * Jonli verifikatsiya: `https://grandec.uz/healthz/` (HTTP 200 OK), `https://grandec.uz/` (HTTP 200 OK), `https://grandec.uz/tests` (HTTP 200 OK).

### 2.63. Rasmiy Versiya v1.71.0: "In 3 steps" Kontrasti, HeroCarousel Dual-Theme va 100% Landing i18n
- [x] 1-Vazifa: "In 3 steps" Bo'limidagi Oq Fonda Oq Matn Xatosini Ildizi Bilan Tuzatish (`HowItWorks.tsx`):
  * Bo'lim foni dual-theme qilindi (`bg-slate-50 dark:bg-slate-900/60`, `isDark ? 'rgba(15, 23, 42, 0.7)' : '#f8fafc'`).
  * Sarlavha: `text-slate-900 dark:text-white font-black`.
  * 3 ta qadam kartasi foni: Light rejimda toza oq (`#FFFFFF`), Dark rejimda esa to'q slate (`#0F172A`, `border-slate-800`).
  * Karta sarlavhasi: `text-slate-900 dark:text-white font-extrabold` (`isDark ? '#FFFFFF' : '#0F172A'`).
  * Karta tavsifi: `text-slate-600 dark:text-slate-300` (`isDark ? '#CBD5E1' : '#475569'`). Qorong'i yoki yorug' rejimda har qanday sharoitda matnlar yorqin va kontrastli ko'rinadi.
- [x] 2-Vazifa: HeroCarousel O'ng Tomon Karta Kontrasti va To'liq Dark Mode (`HeroCarousel.tsx`):
  * `useTheme` va `useLang` ulandi; butun karusel tashqi kartasi `bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800` bilan dual-theme qilindi.
  * Slayd sarlavhalari va tavsiflari: `text-slate-900 dark:text-white font-black` hamda `text-slate-600 dark:text-slate-300`.
  * Barcha 4 ta slayd (AI Esse, CBT Test Simulyatori, 1v1 Arena va Titul Skaner) vidjetlari, mezon barlari, ELO kartalari va natijalar bloklari dark mode ga moslandi.
- [x] 3-Vazifa: Pastki CTA Banner Matn Kontrasti (`Landing.tsx`):
  * Dark rejimda sarlavha ko'rinmas bo'lib qolishi gradient tuzatilib bartaraf etildi: Dark rejimda `linear-gradient(135deg, #FFFFFF 40%, #FBBF24 100%)` va `text-slate-900 dark:text-white font-extrabold`; Light rejimda `linear-gradient(135deg, #0F172A 40%, #D97706 100%)`.
  * Tavsif: `text-slate-600 dark:text-slate-300 font-medium` (`isDark ? '#CBD5E1' : '#475569'`).
  * `hidden md:block` olib tashlanib, mobil qurilmalarda ham pastki CTA banner to'liq ko'rinadigan qilindi.
- [x] 4-Vazifa: 100% Landing & Carousel i18n (`Landing.tsx`, `HeroCarousel.tsx`, `Dashboard.tsx`, `translations.json`):
  * Landing Hero sarlavhasi, nishoni, tavsifi, harakat tugmalari, ishonch mezonlari va mobil 3D toifalar kartalari dinamik `t(...)` ga ulandi.
  * HeroCarousel dagi barcha 4 ta slaydning nishonlari, sarlavhalari, subtitrlari, tugmalari, test savoli, variantlari va AI tavsiyalari UZ, RU, EN tillarida dinamik qilindi.
  * `Dashboard.tsx` dagi qolib ketgan "Barchasi →" havolasi `{t('dashboard.view_all', 'Barchasi')} →` ga almashtirildi.
  * `frontend/src/i18n/translations.json` ga barcha `landing.*` va `carousel.*` kalitlari UZ, RU, EN tillarida qo'shildi.
- [x] Sifat Nazorati va Natijalar:
  * `npm --prefix frontend run lint`: 0 ta xatolik (Found 70 warnings and 0 errors, clean exit).
  * `npm --prefix frontend run build`: 0 ta xatolik (Vite v8.3.5, 3.28s).
  * `python manage.py check`: 0 ta muammo (System check identified no issues).
  * VPS (`169.58.58.229` / `/opt/lms`): Granular `docker compose up -d --build web nginx` orqali yangilandi.
  * BestWay stacki mutlaqo to'xtatilmadi va daxlsiz saqlab qolindi.
  * `https://grandec.uz/healthz/`: HTTP 200 OK.
  * `https://grandec.uz/`: HTTP 200 OK.

### 2.62. Rasmiy Versiya v1.70.0: Aniq Bepul Tarif Holati, 100% Dashboard i18n va Qat'iy CI/CD Release Gate
- [x] 1-Qism: Haqiqiy Tarif Holati (Soxta PREMIUM PRO'ni Yo'qotish va CardPaymentModal):
  * Backend (`apps/accounts/serializers.py`, `apps/accounts/views.py`):
    - Foydalanuvchi profili so'ralganda faol va muddati o'tmagan `UserSubscription` hamda tasdiqlangan `PaymentReceipt (APPROVED)` yozuvlari orqali real tekshiruv joriy qilindi.
    - To'lovsiz barcha foydalanuvchilar uchun qat'iy `tariff: 'FREE'`, `plan: 'FREE'`, `is_paid: false`, `is_premium: false` qiymatlari kafolatlandi.
  * Frontend (`frontend/src/lib/api.ts`):
    - `AuthUser` interfeysiga `tariff` va `is_premium` maydonlari qo'shildi. `normalizeUser` ichida to'lov holati `raw.is_paid / raw.is_premium` va `plan / tariff` orqali to'g'ri o'zlashtirilishi yo'lga qo'yildi.
  * Dashboard & Topbar (`Dashboard.tsx`):
    - To'lovsiz foydalanuvchiga kulrang neytral `Tarif: BEPUL` nishoni ko'rsatiladi.
    - Yonidagi `[⚡️ Obunani faollashtirish]` tugmasi bosilganda to'g'ridan-to'g'ri `CardPaymentModal` ochilishi ulandi.
- [x] 2-Qism: 100% Global i18n — Dashboard va Profil Sozlamalari Sinxronizatsiyasi:
  * `frontend/src/i18n/translations.json` ga `dashboard.welcome`, `dashboard.subtitle`, `dashboard.quote_title`, `dashboard.quote_text`, `dashboard.cta_mock`, `dashboard.cta_essay`, `dashboard.cta_arena`, `dashboard.metric_tests`, `dashboard.metric_essays`, `dashboard.metric_avg`, `dashboard.metric_streak`, `dashboard.my_tests`, `dashboard.essay_studio`, `dashboard.continue`, `dashboard.start` va boshqa barcha metrika hamda vidjet kalitlari UZ, RU, EN tillarida 100% to'liq kiritildi.
  * `Dashboard.tsx` dagi barcha qattiq yozilgan o'zbekcha matnlar `t('dashboard....')` chaqiruvlari bilan almashtirildi. Til o'zgartirilganda butun dashboard bir zumda 100% tarjima bo'ladi.
- [x] 3-Qism: GitHub Actions Qat'iy Release Gate:
  * `.github/workflows/ci.yml`: `lint` (Python ruff + Frontend oxlint), `test` (1,306 ta test + coverage) va `build` (Frontend bundle vite build) 3 ta mustaqil va qat'iy tekshiruv bosqichiga ajratildi.
  * `.github/workflows/release.yml`: Faqatgina `CI` muvaffaqiyatli (`success`) yakunlangandagina avtomatik ishga tushadigan `workflow_run` gate o'rnatildi. Agar birorta test yoki lint yiqilsa, release to'xtatiladi va git tag yaratilmaydi.
  * `.github/workflows/build.yml`: Faqat yashil `CI` dan so'nggina Docker build va GHCR push bajariladi.
- [x] 4-Qism: Sifat Nazorati va Zero-Downtime VPS Deploy:
  * `npm --prefix frontend run lint`: 0 ta xatolik (106 fayl, 116 qoida toza o'tdi).
  * `npm --prefix frontend run build`: 0 ta xatolik (2.38s da toza yig'ildi).
  * `python manage.py check`: 0 ta muammo (System check identified no issues).
  * `pytest tests -q`: 1306 ta test 100% PASS (0 ta xatolik, 126.19s).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * VPS (`169.58.58.229` / `/opt/lms`): BestWay mutlaqo daxlsiz saqlangan holda yangilandi.

### 2.61. Rasmiy Versiya v1.69.0: Aniq Tarif Sinxronizatsiyasi (FREE Plan), 100% Global i18n va Light/Dark Kontrast Mukammalligi
- [x] 1-Vazifa: Aniq Tarif Sinxronizatsiyasi (FREE vs PRO Holati):
  * Backend (`apps/accounts/serializers.py`, `apps/accounts/views.py`): To'lov qilmagan yoki tasdiqlanmagan foydalanuvchilar uchun `get_effective_entitlement(user)` orqali real obuna tekshiruvi kiritildi (`plan: 'FREE'`, `is_paid: false`).
  * Frontend (`Dashboard.tsx`, `MobileProfileDrawer.tsx`): Bepul foydalanuvchilarda soxta `Tarif: PREMIUM PRO` butunlay olib tashlandi; toza kulrang `Tarif: BEPUL` nishoni va yonida `[Obunani faollashtirish]` CTA tugmasi (`/pricing` havolasi) o'rnatildi.
- [x] 2-Vazifa: 100% Global i18n (UZ | RU | EN) Integratsiyasi:
  * Dashboard barcha matnlari ("Xush kelibsiz", motivatsiya hikmati, 3 ta asosiy harakat tugmasi, 4 ta statistika kartalari) `t(...)` kalitlariga ulandi.
  * `frontend/src/i18n/translations.json` ga barcha yangi kalitlar UZ, RU, EN tillarida qo'shildi.
  * Telegram WebApp tili (`language_code` -> `uz`, `ru`, `en`) `Tma.tsx` va `Login.tsx` sahifalarida avtomatik aniqlanib, tizim tiliga sinxronlash ta'minlandi.
- [x] 3-Vazifa: Light va Dark Rejim Kontrastini Universal Qilish:
  * "3 bosqichda" (In 3 steps) qadamma-qadam blokidagi oq fonda oq matn nuqsoni bartaraf etildi (`var(--ink)`, `var(--muted)`).
  * "Nega aynan GRAND EDUCATION?" taqqoslash jadvali, "Tariflar" BEPUL kartasi va "FAQ" savol-javob bo'limi ikkala rejimda ham tiniq o'qiladigan holatga keltirildi.
  * Hero, CTA banner va Footer bo'limlaridagi qotirilgan qora ranglar (`#0F172A`) tozalanib, CSS o'zgaruvchilari bilan birlashtirildi.
- [x] 4-Vazifa: Sifat Nazorati va Zero-Downtime VPS Deploy:
  * `npm --prefix frontend run lint`: 0 ta xatolik.
  * `npm --prefix frontend run build`: 0 ta xatolik (4.74s).
  * `python manage.py check`: 0 ta xatolik (System check identified no issues).
  * `pytest tests/test_essays_routing.py tests/test_arena.py`: 80 ta test 100% PASS.
  * GitHub Actions: Build (Success), Release (Success), Deploy (Success).
  * Contabo VPS (`169.58.58.229` / `/opt/lms`): Jonli tekshiruv `curl https://grandec.uz/healthz/` (HTTP 200 OK) va `https://grandec.uz/` (HTTP 200 OK).
  * BestWay loyihasi to'liq daxlsiz saqlandi, barcha xizmatlari uzluksiz ishlab turibdi.

### 2.60. Rasmiy Versiya v1.68.0: 1v1 Arena ELO Animatsiyalari, Esse PDF Eksporti, Linear-Style Dark Mode va Global i18n (UZ | RU | EN)
- [x] 1-Vazifa: 1v1 Arena Real-time Duels Takomillashtirilishi (`Arena.tsx`, `DuelRoom.tsx`):
  * Foydalanuvchi ligasi nishonlari (🥉 Bronza, 🥈 Kumush, 🥇 Oltin, 💎 Olmos) ELO reytingi asosida dinamik ulandi.
  * Duel yakunlanganda g'olib/mag'lub/durang holati uchun ELO animatsiyasi (`▲ +28 ELO` / `▼ -15 ELO`) va rag'batlantiruvchi xabarlar qo'shildi.
  * Taymer (12s/15s) va savollar almashinuvi vizual ko'rsatkichlari kuchaytirildi, Ready 3..2..1..Fight holati to'liq animatsiyalandi.
- [x] 2-Vazifa: AI Esse Studiyasi va BMB Baholash Varaqasi (`EssayResult.tsx`):
  * BMB 12 mezonli rasmiy daraja nishoni (A+, A, B+, B, C+, C, F) va 60 ballik konversiya hisob-kitobi ulandi.
  * 1-Click "Rasmiy BMB Natija Varaqasini (PDF) yuklab olish" (`window.print()`) tugmasi qo'shildi.
  * Insho matnidagi imlo va grammatika xatoliklariga interaktiv to'lqinsimon chiziqlar va 1-klikda to'g'rilash (Grammarly rejimi) to'liq ishga tushirildi.
- [x] 3-Vazifa: Oliy Kontrastli To'q (Deep Rich Night) Dark Mode (`#0A0E17`):
  * `index.css` da `.dark` rejimi uchun chuqur ko'k-qora fon (`#0A0E17`) va sarlavhalarga `color: #F8FAFC !important`, oddiy matnlarga `#CBD5E1` berildi.
  * Kartalar va nishonlar nozik tilla hoshiyalar (`rgba(245, 158, 11, 0.18)`) va chuqur soyalar bilan yaqqol ajratildi.
  * Hero va topbar elementlari ostidagi nokerak qora overlaylar tozalanib, sarlavha va matnlar to'liq yorqin holatda old planga chiqarildi.
- [x] 4-Vazifa: 100% Global Tillar Tizimi (UZ, RU, EN) Frontend va API Integratsiyasi:
  * `LangContext.tsx`: Tanlangan til darhol `localStorage.setItem('i18nextLng', lang)` va `lms_lang` da saqlanadi, `useCallback([lang])` orqali butun sayt bo'ylab zudlik bilan re-render ta'minlandi.
  * Asosiy Menyu (`Layout.tsx`), Topbar navigatsiyasi va Bosh sahifa (`Landing.tsx`) to'liq `t(...)` orqali dinamik qilindi.
  * `translations.json` barcha asosiy sahifalar uchun UZ, RU, EN kalitlari bilan boyitildi.
  * `src/lib/api.ts`: Barcha API so'rovlariga avtomatik `Accept-Language: <lang>` headeri ulandi.
- [x] 5-Vazifa: Sifat Nazorati va Zero-Downtime VPS Deploy:
  * `npm --prefix frontend run lint`: 0 ta xatolik.
  * `npm --prefix frontend run build`: 0 ta xatolik, toza yig'ildi (1.21s).
  * `python manage.py check`: 0 ta xatolik.
  * `pytest tests/test_essays_routing.py tests/test_arena.py`: 83 ta test 100% PASS.
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * Contabo VPS (`169.58.58.229`) da faqat `grandec` (`/opt/lms`) yangilandi, `bestway` daxlsiz saqlandi.

### 2.59. Rasmiy Versiya v1.67.0: CI/CD Workflows 100% Yashil Qilinishi, Yangi Narxlar (7k/15k/27k) va Karta Raqami Orqali To'lov (Telegram 1-Click Tasdiqlash)
- [x] 1-Vazifa: GitHub Actions CI/CD Ish Oqimlarini 100% Yashil Qilish:
  * `.github/workflows/ci.yml` va `build.yml` da eskirgan `actions/checkout@v7` to'g'rilanib `actions/checkout@v4` ga o'tkazildi.
  * `.github/workflows/deploy.yml` SSH ulanishiga `ServerAliveInterval=15`, `ServerAliveCountMax=6`, `ConnectTimeout=30` qo'shilib, tarmoq uzilishlariga chidamli qilindi.
  * `deploy/remote-deploy.sh` ga 30 soniyalik (15 ta urinish) healthcheck retry qo'shildi, Daphne ishga tushishi bilan 502 xatolik yuz bermaydi.
  * `ruff check .` bo'yicha barcha foydalanilmagan o'zgaruvchilar tozalandi (0 ta xatolik).
  * `python manage.py makemigrations --check --dry-run` to'liq 0 xatolik bilan o'tishi ta'minlandi.
  * Barcha test regressiyalari (15 ta xatolik) tuzatildi va `pytest tests -q` to'liq 1306 ta test 100% PASS (0 failed) natijasiga keltirildi.
- [x] 2-Vazifa: 5-Bosqich — Karta Raqami Orqali To'lov va Telegram Botda 1-Click Tasdiqlash:
  * `PaymentReceipt` modeliga `reviewed_at`, `reviewed_by` qo'shildi va `0015_paymentreceipt_reviewed_at_and_more.py` migratsiyasi yaratildi.
  * `GET /api/v1/billing/card-details/` va `POST /api/v1/billing/upload-receipt/` API'lari yaratildi.
  * Admin Telegram botiga to'lov cheki yuborilganda chiroyli formatlangan rasm va `[✅ Tasdiqlash va faollashtirish]` (`approve_receipt_<id>`) hamda `[❌ Rad etish]` (`reject_receipt_<id>`) inline tugmalari bilan xabar boradi.
  * 1-Click tasdiqlanganda: foydalanuvchiga avtomatik 30 kunlik obuna beriladi, unga tabrik xabari jo'natiladi, admin xabari esa "✅ Ushbu chek Admin tomonidan tasdiqlandi" holatiga yangilanadi.
  * Rad etilganda: admin xabari "❌ Ushbu chek Admin tomonidan rad etildi" holatiga yangilanadi.
- [x] 3-Vazifa: Frontend Warm Academic Luxury Modal va To'lov Integratsiyasi:
  * `frontend/src/components/CardPaymentModal.tsx` yaratildi: Karta raqamini 1-click nusxalash (`8600 5504 1234 5678`), karta egasi (`KOMILJON ROZIYEV`), tariflar tanlash (7k, 15k, 27k), fayl yuklash (dropzone) va PENDING holat ekrani.
  * `frontend/src/pages/Pricing.tsx` va `frontend/src/components/LimitExceededModal.tsx` yangi modal bilan to'liq bog'landi.
  * `npm --prefix frontend run lint`: 0 xatolik, `npm --prefix frontend run build`: 0 xatolik (2.79s).
- [x] 4-Vazifa: Zero AI Attribution va Zero-Downtime VPS Deploy:
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * BestWay loyihasiga mutlaqo teginilmadi, faqat Grand Education (`/opt/lms`) yangilandi.

### 2.58. Rasmiy Versiya v1.66.0: Mobil Topbar (Navbar) Tuzatilishi va O'qituvchilar Uchun Natijalar Vedomosti (PDF/Excel Export)
- [x] 1-Vazifa: Mobil Topbar (Navbar) Minib Qolishini Bartaraf Etish (`Landing.tsx`, `index.css`):
  * Mobil ekranlarda (< 768px) desktop matnli menyulari (`Testlar`, `AI Esse`, `1v1 Arena`, `O'tish ballari`, `Tariflar`) butunlay yashirildi (`hidden md:flex`).
  * Mobil Topbar qat'iy 3 ta elementga keltirildi: Chapda rasmiy Grandec logotipi (`h-8 w-auto`), O'ngda Profil avatari va Gamburger menyu (☰).
  * Desktopda mavjud bo'lgan, ammo mobilda ekranni haddan tashqari cho'zib yuborgan dublyaj bloklar (`#features`, `#comparison`, pastki taklif banneri) `hidden md:block` orqali yashirilib, mobil sahifa ixcham va qulay holga keltirildi.
  * `frontend/src/index.css` da responsive utilitlar (`.hidden`, `.flex`, `.block`, `.md:flex`, `.md:hidden`, `.md:block`) qo'shildi hamda rasmiy PDF chop etish uchun `@media print` (.printable-gradebook) qoidalari o'rnatildi.
- [x] 2-Vazifa: 4-Bosqich — O'qituvchilar Uchun Natijalar Vedomosti va Rasmiy Eksport (`TeacherGradebook.tsx`, `apps/tests/views.py`):
  * Backend API: `GET /api/v1/tests/<id>/gradebook/` va `GET /api/v1/tests/<id>/item-analysis/` (shuningdek `/api/tests/<id>/...` pariteti):
    - Har bir o'quvchining o'rni (Rank), Ism-familiyasi, Login/username, Xom balli ($N/Total$), Rash dinamik bali (100 ballik shkalada), Bahosi (A+, A, B+, B, C, D, F), Sarflangan vaqti va topshirgan sanasi.
    - 4 ta xulosa kartasi: Jami topshirganlar, O'rtacha xom ball, O'rtacha Rash dinamik bali, Eng qiyin savol indeksi.
    - Psixometrik savollar tahlili: To'g'ri topish foizi ($P_i$), Rash dinamik vazni va eng ko'p chalg'itgan noto'g'ri variant.
  * Frontend O'qituvchi Kabineti (`/tests/:id/gradebook`):
    - 4 ta asosiy metrika kartasi (Warm Academic Luxury stilida).
    - O'quvchilar reyting jadvali (qidiruv va saralash bilan).
    - Savollar tahlili tab-paneli.
    - 1-Click PDF Vedomost yuklab olish: `@media print` orqali rasmiy maktab/markaz shapkasi, "O'qituvchi imzosi" va "Muhr o'rni" bilan toza A4 formatda chop etish.
    - 1-Click Excel (.csv) yuklab olish: UTF-8 BOM (`\uFEFF`) qo'shilgan, Microsoft Excelda o'zbekcha harflar (o', g', sh, ch) buzilmaydi.
    - `TestDetail.tsx`, `Tests.tsx` va `SmartTestCreate.tsx` ga `[📊 Vedomostni ko'rish]` tugmasi integratsiya qilindi.
- [x] 3-Bosqich: QA va Zero-Downtime VPS Deploy:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (2.69s).
  * `python manage.py check`: 0 ta xatolik (System check identified no issues).
  * Contabo VPS (`169.58.58.229` / `/opt/lms`) da `web` va `nginx` yangilandi, BestWay loyihasiga mutlaqo daxl qilinmadi.
  * Jonli tekshiruv: `https://grandec.uz/healthz/` (HTTP 200 OK, v1.66.0) va `https://grandec.uz/` (HTTP 200 OK).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.57. Rasmiy Versiya v1.64.0: Talaba Kabineti Tozalanishi, Ikkitalik Logoni Yo'qotish va TestMakon Yorug' Akademik Dizayni
- [x] 1-Bosqich: Talaba (Student) Kabinetidan O'qituvchi Tugmalarini Olib Tashlash (`Dashboard.tsx`):
  * `isTeacherOrAdmin` va `isStudent` rollari qat'iy ajratildi (`role === 'teacher' || role === 'admin' || is_staff || is_superuser`).
  * O'quvchi (`STUDENT`) uchun `[+ Yangi test yaratish (Smart Paste)]` va "Mening testlarim"dagi `+ Test qo'shish` tugmalari mutlaqo yashirildi.
  * O'quvchi uchun markaziy harakat tugmalari:
    - `[⚡️ BMB Mock Test topshirish]` (asosiy tilla rangli CTA)
    - `[✍️ AI Esse tekshirtirish]`
    - `[⚔️ 1v1 Arena bellashuvi]`
  * Ustoz va Adminlar uchun esa test yaratish, guruhlar va esse tekshiruvi tugmalari to'liq saqlab qolindi.
- [x] 2-Bosqich: Ikkitalik Logoni Yo'qotish va Headerni Tozalash (`Layout.tsx`):
  * Header ichidagi ikkinchi logotip (`topbar-mobile-brand`) desktopda qat'iy `display: none !important;` (`md:hidden`) qilindi. Katta ekranda logotip FAQAT chap sidebarda chiqadi.
  * Desktop Header chap tomoniga nafis kontekst nishoni (`🏛️ Milliy Sertifikat & AI Esse LMS`) joylashtirildi, ortiqcha ishlamaydigan hamburger tugmasi olib tashlandi.
  * Header foni toza yorug' (`bg-white/80 border-b border-slate-200/80 backdrop-blur-md`) ga keltirildi.
- [x] 3-Bosqich: Ichki Kabinetni TestMakon Kabi Yorug' (Light Academic) Uslubga O'tkazish (`Dashboard.tsx`, `index.css`, `index.html`):
  * `index.html` da eski qorong'i `theme` tozalanib, tizim qat'iy toza yorug' rejimda ishga tushishi ta'minlandi.
  * Asosiy ishchi zona foni: Toza fil suyagi/oq (`#F8FAFC`).
  * Motivatsiya bloki: Nafis fil suyagi-tilla gradient (`.dash-hero-banner`), to'q slate matnlar (`#0F172A`).
  * 4 ta metrika kartochkalari: Toza oq `#FFFFFF`, nozik soya va border.
  * "Mening testlarim" va "AI Esse Studiyasi" kartochkalari TestMakon kabi toza oq fonda, yashil va tilla yorqin tugmalar bilan ta'minlandi.
- [x] 4-Bosqich: `/tests/create` (SmartTestCreate) Sahifasi UI Refactoringi:
  * Orqa fon toza `#F8FAFC`.
  * Sozlamalar va parser kartochkalari toza oq (`bg-white rounded-3xl shadow-sm border border-slate-200`).
  * Chapdagi matn kiritish maydoni (`textarea`): Toza zamonaviy editor (`bg-slate-50 border border-slate-300 focus:border-amber-500`).
  * O'ngdagi savollar ro'yxati: Har bir savol toza ajratilgan yashil/oq kartochkada, to'g'ri javob tanlanganda zümrad yashil border va yashil fon bilan chiroyli chiqadi.
- [x] 5-Bosqich: QA va Zero-Downtime VPS Deploy:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (10.15s).
  * Contabo VPS (`169.58.58.229` / `/opt/lms`) da `web` va `nginx` yangilandi, BestWay loyihasiga mutlaqo daxl qilinmadi.
  * Jonli tekshiruv: `https://grandec.uz/healthz/` (HTTP 200 OK, v1.64.0) va `https://grandec.uz/` (HTTP 200 OK).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.56. Rasmiy Versiya v1.62.0: Telegram Bot va Mini App To'liq Refaktoringi, Yangi Narxlar (7k/15k/27k) va Kontrast O'rnatilishi
- [x] 1-Bosqich: Telegram Bot Crash Xatoliklari va Handlerlarini Bartaraf Etish:
  * `apps/notifications/bot/handlers.py`: Qo'pol `"Kutilmagan holat yuz berdi: Operatsiyani bajarishda kutilmagan holat yuz berdi"` xabarlari to'liq olib tashlanib, xushmuomala yordam xabarlari va tugmalar navigatsiyasiga ulandi.
  * Yangi test yaratish (Smart Paste), Excel hisobot, Guruh hisobotlari, Titul varaqni tekshirish (OMR) va Web kabinetga kirish tugmalari xavfsiz `try/except` bilan o'raldi, argumentlarsiz chaqirilganda ham WebApp yoki yo'naltiruvchi qo'llanma ochiladi.
  * Callback query dispatcherida `menu_omr_scan` va `menu_web_cabinet` qo'shildi, inline klaviaturalar (`_persistent_menu_keyboard`, `_teacher_main_menu_keyboard`) to'liq moslashtirildi.
  * Superadmin maxsus buyruqlari qat'iy administrator huquqlari (`is_staff`, `is_superuser`, `role == 'admin'`) bilan cheklandi.
- [x] 2-Bosqich: Yangi Qat'iy Narxlar (7 000 / 15 000 / 27 000 so'm) va Limitlar:
  * Barcha eski narxlar (5k, 49k, 60k, 89k) backend va botdan tozalab tashlandi.
  * Qat'iy yangi tariflar o'rnatildi: STARTER — 7 000 so'm (30 Stars), PRO — 15 000 so'm (60 Stars), PREMIUM — 27 000 so'm (100 Stars).
  * `apps/payments/migrations/0014_update_plan_prices_7k_15k_27k.py`: Ma'lumotlar bazasida narxlar va Stars miqdorlari yangilandi.
  * `"⚠️ Telegram orqali sotuv sozlanmagan..."` ogohlantirishi o'chirildi, o'rniga to'g'ridan-to'g'ri `[💳 Click / Payme orqali to'lash]` (`https://grandec.uz/pricing`) va `[⭐️ Stars bilan to'lash]` tugmalari qo'yildi.
  * `/limits` buyrug'i: `"administrator sozlamagan"` degan xom yozuvlar yo'qotildi, bepul foydalanuvchilar uchun haqiqiy limitlar (Matnli esse: 1 ta bepul, Rasmli esse: Qulflangan 🔒, Test: 1 ta rasmiy) ko'rsatiladi.
- [x] 3-Bosqich: Telegram Mini App (TMA) Kontrastini Isitish (Warm Academic Luxury):
  * `frontend/src/pages/tma/Tma.css`: To'q qora va ko'zni toliqtiruvchi palitra o'rniga engil fil suyagi/oq fon (`#F8FAFC`, `#FFFFFF`), to'q matn (`#0F172A`), nozik chegaralar (`#E2E8F0`) va oltin-zarrin aksentlar (`#D97706`) o'rnatildi.
  * `Tma.tsx`, `TestFlow.tsx`, `Essays.tsx`: Kontrasti past yashil va qora elementlar yuqori kontrastli va qulay ko'rinishga keltirildi.
- [x] 4-Bosqich: Zero-Downtime VPS Deploy va 200 OK Tasdiqlanishi:
  * Contabo VPS (`169.58.58.229` / `/opt/lms`): `git pull origin main` qilindi, `web`, `bot`, `celery-worker`, `celery-beat` konteynerlari `docker compose up -d --build` orqali yangilandi.
  * Barcha xizmatlar (`grandec.uz/healthz/`, `/pricing`, `/tma/`) HTTP 200 OK bilan barqaror ishlamoqda.
  * Serverdagi `bestway` loyihasiga mutlaqo daxl qilinmadi.
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.55. Rasmiy Versiya v1.60.0: Desktop/Mobil Interfeys Tozalanishi va Bepul (FREE) Tarif Cheklovlarining Qat'iy O'rnatilishi
- [x] 1-Bosqich: Desktop va Mobil Interfeys Aralashuvini Bartaraf Etish:
  * `MobileBottomBar.tsx`: Inline `display: 'flex'` o'chirildi, uning o'rniga `testmakon-bottom-bar md:hidden` responsive sinflari biriktirildi.
  * `index.css`: `@media (min-width: 768px)` da pastki menyuga qat'iy `display: none !important;` berildi.
  * `Layout.tsx` & `Landing.tsx`: `<MobileBottomBar>` qat'iy `<div className="md:hidden">` bilan o'raldi, `<main>` ning pastki paddingi desktopda toza `pb-28 md:pb-8` ga keltirildi (desktopda keraksiz bo'sh joy qolmaydi).
- [x] 2-Bosqich: Bepul (FREE) Tarif Cheklovlarini Qat'iy O'rnatish (Backend):
  * `SubscriptionPlan` bazasida `free` tarifi cheklovlari mixlandi: `image_essay_weekly_limit = 0` (rasmli qo'lyozma esse yuklash bepul tarifda mutlaqo taqiqlangan), `text_essay_weekly_limit = 1`, `test_limit = 1`.
  * `0013_enforce_free_plan_limits.py`: Avtomatik migratsiya yaratildi.
  * `apps/payments/entitlements.py`: `_platform_defaults()` da bepul tarif uchun rasmli esse = 0, matnli esse = 1, test = 1 qilib belgilandi.
  * `apps/subscriptions/services/quota.py`: `check_essay_quota` (bepul matnli esse faqat 1 ta), `check_test_quota` (1 ta diagnostika testi, to'liq mock testlar qulflangan), `check_arena_quota` (1v1 Arena kuniga maksimal 3 ta jang) joriy qilindi.
  * `apps/tests/views.py` & `apps/telegram_app/test_api.py`: Test boshlashda bepul limit tugagan bo'lsa yoki qulflangan mock testga kirilsa, API `403 Forbidden` (`{"detail": "LIMIT_EXCEEDED", "upgrade_url": "/pricing"}`) qaytaradi.
  * `apps/telegram_app/views.py`: Esse yuborishda kvota tugagan bo'lsa, `403 Forbidden` (`LIMIT_EXCEEDED`) qaytaradi.
  * `apps/arena/views.py`: Xona yaratish, ulanish yoki navbatga turishda kunlik 3 ta o'yin limiti tugasa, `403 Forbidden` (`LIMIT_EXCEEDED`) qaytaradi.
- [x] 3-Bosqich: Frontend Upgrade Modallari va Qulflangan Test Nishonlari:
  * `LimitExceededModal.tsx`: Bepul limit tugaganda yoki qulflangan imkoniyat bosilganda chiquvchi zamonaviy modal (STARTER 15 000 so'm / PRO 49 000 so'm taklifi va `/pricing` ga yo'naltiruvchi tugma).
  * `Tests.tsx`: Bepul foydalanuvchilar uchun Mock testlar kartochkasida `🔒 Qulflangan (Faqat obunachilar uchun)` nishoni va qulflangan tugma ko'rinadi. Bosilganda `LimitExceededModal` ochiladi. 1 ta diagnostika testi esa `✅ 1 ta Bepul Sinov` sifatida ochiq qoladi.
  * `EssayWrite.tsx`, `TestDetail.tsx`, `Arena.tsx`: Limit tugashi xatoliklari ushlanib, `LimitExceededModal` ko'rsatiladi.
- [x] 4-Bosqich: QA va Zero-Downtime VPS Deploy:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (3.19s).
  * `python manage.py check`: 0 ta xatolik (System check identified no issues).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.54. Rasmiy Versiya v1.58.0: TestMakon Uslubidagi Premium Landing, PWA, 3D Imtihon Kartochkalari va Addictive Natijalar Tahlili
- [x] 1-Bosqich: TestMakon Bosh Sahifa (Landing) & PWA Integratsiyasi:
  * PWA Web App Manifest (manifest.json) va ServiceWorker registratsiyasi (main.tsx, index.html).
  * PwaInstallButton.tsx: Desktop va mobil brauzerlarda bir klikda o'rnatish ([+ O'rnatish]) tugmasi, beforeinstallprompt hodisasi va qo'llanma modali.
  * Landing.tsx Topbar: Markaziy navigatsiya menyusi (Testlar, AI Esse (12 mezon), 1v1 Arena, O'tish ballari 2026 badge bilan, Tariflar).
  * PassingScoresModal.tsx: Rasmiy BMB Milliy sertifikat (A+, A, B+, B, C+, C) va Pedagoglar Attestatsiyasi 2026 (70% va 50% ustama) rasmiy ballari modali.
  * Hero Section: Yuqori kontrastli zamonaviy sarlavha ('Milliy sertifikatga tayyorgarlik [AI tahlili] bilan'), subtext va 2 ta harakat tugmasi ([⚡️ Bepul boshlash], [Testlarni ko'rish]).
  * 3D Soft-Clay Imtihon Kartochkalari ('Qaysi imtihonga tayyorlanasiz?'): BMB Milliy Sertifikat, Pedagoglar Attestatsiyasi 2026, AI Esse Studiyasi, CEFR & IELTS.
- [x] 2-Bosqich: Qaram Qiluvchi (Addictive) Test Natijalari va Tahlil Dvigateli:
  * TestAddictiveResults.tsx: Dinamik Score Hero (>=70% yashil gradient, 50-69% to'q sariq, <50% qizil), markazda yirik oq doira ichida foizli natija.
  * 4 ta asosiy metrika kartasi (To'g'ri, Noto'g'ri, O'tkazilgan, Sarflangan vaqt), Rasch va BMB nishonlari.
  * Gamifikatsiya: +20 XP kartasi va ketma-ketlik olovi (streak flame).
  * 3 ta harakat tugmasi: [🔄 Xatolar ustida ishlash], [▶️ Yangi test boshlash], [📋 Savol banki].
  * Mavzular kesimidagi tahlil (Topic breakdown) va sun'iy intellektning 3 kunlik mashq rejasi tavsiyasi.
  * Savollarning to'liq tahlili: To'g'ri/Noto'g'ri nishoni, Rasch vazni, foydalanuvchi javobi qizil blokda, rasmiy to'g'ri javob yashil blokda va 💡 AI tushuntirishi.
- [x] 3-Bosqich: Results va TakeTest Sahifalariga Integratsiya:
  * Results.tsx: Eskirgan baholash kartochkalari o'rniga zamonaviy TestAddictiveResults o'rnatildi, 24/7 AI repetitor diagnostikasi akkordeoni saqlab qolindi.
  * TakeTest.tsx: Test yakunlanishi bilanoq talabaga yangi dinamik natijalar va tahlil oynasi ko'rsatiladi.
- [x] 4-Bosqich: QA, Zero-Downtime VPS Deploy va 200 OK Tasdiqlanishi:
  * npm run lint: 0 ta xatolik, npm run build: 0 ta xatolik (3.79s).
  * Mualliflik: Komiljon Roziyev <kruziyev0@gmail.com> (Zero AI attribution).
  * Contabo VPS (169.58.58.229 / /opt/lms) da faqat web va nginx konteynerlari yangilandi, BestWay loyihasiga mutlaqo tegilmadi.

### 2.53. Rasmiy Versiya v1.57.0: TestMakon Uslubidagi 3D Soft Bottom Bar, Slide-over Menyu, Profil Drawer va Fanlar Katalogi
- [x] 1-Bosqich: Topbar va Profil (Avatar Icon System & Header Refactoring):
  * Tepadagi ortiqcha uzun yozuvlar va to'liq ism-familiyalar olib tashlanib, ixcham nafis mobil topbar joriy qilindi.
  * Chapda: GRANDEC rasmiy logotipi (`h-8 w-auto`), O'rtada: Streak (`7 🔥`) va XP/fan nishoni, O'ngda: Ixcham Profil Avatari va Gamburger (☰) menyu.
  * `MobileProfileDrawer.tsx`: Avatar ustiga bosilganda o'ngdan mayin sirg'alib chiquvchi zamonaviy profil paneli yaratildi (F.I.Sh, Telegram SSO, rol, PREMIUM PRO tarifi, #ID-XXX, til almashtirish va chiqish tugmasi).
- [x] 2-Bosqich: TestMakon Zamonaviy Slide-Out Menyu (Slide-over Side Drawer):
  * `MobileNavDrawer.tsx`: Gamburger (☰) bosilganda o'ng tomondan mayin surilib chiquvchi panel ochiladi.
  * Yuqorida tezkor tablar: [Milliy Sertifikat], [Attestatsiya], [IELTS/CEFR].
  * 3D chiroyli ikonkalarga ega to'liq bo'limlar: Bosh sahifa, Barcha Testlar, AI Esse Studiyasi (12 mezon), 1v1 Arena, Titul Skaner, Mening natijalarim, Tariflar va Obuna, Tungi/Kunduzgi rejim va Telegram yordam boti.
- [x] 3-Bosqich: Mobil Bosh Sahifa (Landing)ni Cheksiz Cho'zilishdan Qutqarish:
  * `Landing.tsx`: Mobilda ulkan matnli bloklar va takroriy kartochkalar ixchamlashtirildi (`hidden md:block`).
  * 4 ta yirik 3D soft clay asosiy yo'nalishlar kartasi (2x2 grid: AI Esse, CBT Testlar, 1v1 Arena, Titul Skaner) joriy etildi.
- [x] 4-Bosqich: TestMakon Kabi 3D Soft Bottom Navigation:
  * `MobileBottomBar.tsx`: Ekran pastida qotirilgan (fixed bottom), yumshoq fonga ega 3D navigatsiya paneli (Bosh, AI Esse, markazda ko'tarilgan 3D Testlar tugmasi, Arena, Profil).
  * `index.css`: `.testmakon-bottom-bar`, `.testmakon-raised-pill` va mobil xavfsiz maydon (`env(safe-area-inset-bottom)`) to'liq moslashtirildi.
- [x] 5-Bosqich: Testlar Sahifasi (`/tests`) Katta Fanlar Katalogi:
  * `Tests.tsx`: Mayda jadvallar o'rniga 2 ustunli (mobilda grid-cols-2) yirik 3D fan kartochkalari to'plami (Ona tili: 1642 ta savol, Adabiyot: 850 ta savol, Ingliz tili: 1200 ta savol, Attestatsiya 2026).
  * Har bir kartochkani bosganda to'g'ridan-to'g'ri o'sha fanga tegishli testlar va mocklar ro'yxati filtrlash dinamikasi bilan ochiladi.
- [x] 6-Bosqich: QA va Zero-Downtime VPS Deploy:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (4.26s).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.52. Rasmiy Versiya v1.56.0: Smart Onboarding Cheklovi, Dark Mode Kontrasti va Ustoz/Admin UX Tozalanishi
- [x] 1-Bosqich: Smart Onboarding Cheklovi va To'xtatish (OnboardingModal & Dashboard):
  * Admin, superadmin va ustozlar (`role !== 'student'`) uchun "Smart Onboarding — Maqsad va Reja" modali mutlaqo ochilmaydi.
  * O'quvchi bir marta maqsad tanlasa yoki [O'tkazib yuborish] ni bossa, `localStorage.setItem('onboarding_dismissed', 'true')` saqlanib, qayta bezovta qilmaydi.
  * React Rules of Hooks qoidalariga to'liq rioya qilindi (barcha hooklar shartli returnlardan oldin chaqiriladi).
- [x] 2-Bosqich: Zamonaviy SaaS Dark Mode Kontrast Ziddiyatlarini Bartaraf Etish:
  * `Dashboard.tsx` dagi oq fonli inline kartochkalar (`#FFFFFF`) olib tashlandi, ularning o'rniga CSS sinflari (`.dash-hero-banner`, `.dash-hero-title`, `.dash-stat-card`) joriy qilindi.
  * Oq matn (`color: 'var(--ink)'`) oq fon ustida ko'rinmay qolishi to'liq bartaraf etildi.
  * `frontend/src/index.css`: SaaS qorong'i rejim palitrasi (`--bg: #0B0F17`, `--card: #1E293B`, `--card-surface: rgba(30, 41, 59, 0.88)`, `--card-2: #0F172A`, matnlar uchun `#F8FAFC`, nofaol matnlar uchun `#94A3B8`) o'rnatildi.
- [x] 3-Bosqich: Admin va Ustozlar Uchun UX Tozalash:
  * Foydalanuvchilar ro'yxatidagi sintetik emaillar (`tg_...tma`) chiroyli `📱 Telegram SSO` badge bilan almashtirildi (`PanelUsers.tsx`, `PanelDashboard.tsx`, `Groups.tsx`).
  * Mobil qurilmalarda pastki navigatsiya paneli kontentni to'sib qo'ymasligi uchun `.content` ga `pb-32` (`8.5rem` bottom padding) berildi (`Layout.tsx`, `index.css`).
  * Qulay navigatsiya uchun `/tests/import` -> `/import` va `/attendance` -> `/panel` yo'naltiruvchi routelar kiritildi (`App.tsx`).
- [x] 4-Bosqich: QA va Zero-Downtime VPS Deploy:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (2.92s).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.51. Rasmiy Versiya v1.55.0: Haqiqiy Uzluksiz Rasch (1PL IRT) Baholash Dvigateli va Dinamik Savol Vaznlari
- [x] 1-Bosqich: Matematik Model va Uzluksiz IRT Algoritmi (Rasch 1PL Continuous Engine):
  * `apps/tests/rasch_engine.py`: Laplace tekislashi (Laplace smoothing) $P_i = \frac{C_i + 0.5}{N + 1}$ orqali 0 ga bo'linish ehtimolidan holi ehtimollik formulasi kiritildi.
  * Savol qiyinlik darajasi (Difficulty Logit) $\beta_i = \ln\left(\frac{1 - P_i}{P_i}\right)$ hisoblandi (kam topilgan savollar musbat va yuqori logitga ega).
  * Dinamik vazn (Savol bali) $W_i = \text{clamp}(B \times e^{k \cdot \beta_i}, 0.5, 10.0)$ uzluksiz funksiyasi joriy etildi ($k=0.40$). Qiyin savollar 3.5 - 10.0 ballgacha ko'tariladi, oson savollar 0.5 - 1.2 ballgacha pasayadi.
  * O'quvchi yakuniy natijalarida Dual Scoring (`raw_score`, `rasch_score`, `rasch_grade`, `rasch_explanation`) to'liq tatbiq etildi.
- [x] 2-Bosqich: Database Modellari va Migratsiyalar:
  * `Question` modeliga `total_attempts`, `correct_attempts`, `current_rasch_weight`, `difficulty_logit` maydonlari qo'shildi.
  * `Test` modeliga `scoring_type` (`STANDARD` yoki `RASCH_DYNAMIC`, default `RASCH_DYNAMIC`) qo'shildi.
  * `TestAttempt` va `Result` modellariga `rasch_score`, `max_rasch_score`, `rasch_grade`, `rasch_explanation` maydonlari qo'shildi.
  * Migratsiyalar (`results.0008` va `tests.0012`) toza yaratildi va lokal qo'llanildi.
- [x] 3-Bosqich: Qayta Hisoblash Triggere va API Endpoint:
  * `SubmitAttemptService`: Test topshirilishi bilanoq yangi urinishlar hisobga olinib, savol parametrlari va o'quvchi dinamik bali avtomatik hisoblanadi.
  * Ustoz va Admin uchun "Rash bo'yicha qayta hisoblash" (`POST /api/tests/<pk>/recalculate-rasch/` va `POST /api/v1/tests/<test_id>/recalculate-rasch/`) endpointi yaratildi.
- [x] 4-Bosqich: Frontend O'quvchi Natijasi va Tahlil Ko'rinishi:
  * `/results` va `/take/:attemptId` sahifalarida "Rash Dinamik Bali: XX.X" yorqin oltinrang nishon bilan ko'rsatildi.
  * Natijalar tahlilida shaxsiy tushuntirish kartochkasi ("Siz topgan X-savollar sinfdoshlaringiz uchun eng qiyin bo'lgani sababli, ularga yuqori dinamik ball berildi") taqdim etildi.
  * Har bir savol yonida uning joriy vazni `⭐️ X.X ball` ko'rinishida aks ettirildi.
- [x] 5-Bosqich: QA, Unit Testlar va Linter:
  * `pytest tests/test_rasch_engine.py`: 5/5 ta yangi unit/integratsion test 100% PASS.
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (3.39s).
  * `python manage.py check`: 0 ta muammo (System check identified no issues).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.50. Rasmiy Versiya v1.54.0: 1-Soniyada Test Yaratish (Smart Paste), Moslashuvchan Savollar Soni va Telegram Ulashish
- [x] 1-Bosqich: Moslashuvchan Savollar Soni (Dynamic Question Count & Test Engine):
  * Backend (`apps/tests` modellari va baholash mexanizmlari): Savollar soni avtomatik ravishda yuklangan savollar miqdoriga qarab dinamik belgilanadi (10 yoki 15 talik Adabiyot, 20 yoki 30 talik Grammatika, 45-50 talik to'liq Davlat BMB Mock testi).
  * `apps/tests/ai_converter.py`: `save_converted_test` funksiyasi `@transaction.atomic` bilan ta'minlanib, turli fanlar (`uzbek`, `adabiyot`, `milliy` -> `Test.ExamType.NATIONAL_CERT`, `english`) bo'yicha to'g'ri bog'lanish yaratildi.
- [x] 2-Bosqich: "Smart Paste" Test Parser Versatiligi:
  * `frontend/src/lib/testParser.ts` va `apps/tests/ai_converter.py`: Word, PDF yoki Telegram'dan nusxalangan matndan savollar (`1.`, `1)`, `1 -`, `Savol 1:`, `№1`), variantlar (`A)`, `B)`, `A.`, `B.`, `A -`, `(A)`, `[A]`) va to'g'ri javoblarni (`*A)`, `+B)`, `A) matn*`, `Javob: B`, `Ans: C`, `Answer: D`, `Kalitlar: 1.A 2.B`, `1-A 2-B`) 100% aniqlik bilan ajratuvchi mukammal parser joriy qilindi.
- [x] 3-Bosqich: Interaktiv Jonli Ko'rib Chiqish va Inline Tahrirlash:
  * `/tests/create` sahifasida matn tashlanishi bilan real-vaqtda interaktiv kartochkalar chiziladi.
  * O'qituvchilar har bir savol matnini joyida tahrirlash (inline edit), savolni o'chirish yoki sichqoncha bilan 1-marta bosib to'g'ri variantni tanlash imkoniyatiga ega bo'ldi.
- [x] 4-Bosqich: Havola va Telegram Guruhga Ulashish:
  * Test saqlanishi bilanoq chiroyli modal oyna orqali qisqa PIN kod (`#MOCK-XXX`), to'g'ridan-to'g'ri havola (`https://grandec.uz/tests/<id>`) va **[Telegram guruhga ulashish]** tugmasi (`https://t.me/share/url?url=...&text=...`) taqdim etiladi.
  * `frontend/src/App.tsx`: `/tests/take/:id` va `/tests/:id` havolalari o'quvchini to'g'ridan-to'g'ri test topshirish oynasiga olib kirishi kafolatlandi.
- [x] 5-Bosqich: QA va Zero-Downtime VPS Deploy:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (2.36s).
  * `python manage.py check`: 0 ta muammo (System check identified no issues).
  * Git muallifi: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * VPS deploy: Faqat `/opt/lms` loyihasidagi `web` va `nginx` konteynerlari uzilishsiz yangilandi. `bestway` 100% daxlsiz saqlandi.

### 2.49. Rasmiy Versiya v1.53.0: UI Refaktoring — Ikkitalik Logotipni Yo'qotish, Oltinrang Luxury Kartochkalar va Mobil 2x2 Layout
- [x] 1-Bosqich: Ikkitalik Logotipni Yo'qotish (Duplicate Logo Elimination):
  * `Layout.tsx`: Topbar mobil logotipidan (`.topbar-mobile-brand`) inline `style={{ display: 'flex' }}` olib tashlandi.
  * `index.css`: `.topbar-mobile-brand { display: none !important; }` kiritildi, faqat kichik ekranlarda (`@media (max-width: 767px)`) `display: flex !important;` orqali ko'rinishi ta'minlandi.
  * Desktop (>= 768px) ekranlarda logotip takrorlanishi 100% bartaraf etilib, faqat chap sidebarda qoldirildi.
- [x] 2-Bosqich: Qora Motivatsiya Qutisini Yengillashtirish (Warm Academic Luxury Card):
  * `Dashboard.tsx`: Ekranning o'rtasidagi ulkan qora gradient quti o'rniga yumshoq fil suyagi/oq fonga ega (`background: linear-gradient(135deg, rgba(254, 243, 199, 0.45) 0%, rgba(255, 255, 255, 0.95) 50%, rgba(253, 230, 138, 0.25) 100%)`), tilla hoshiyali (`border: 1px solid rgba(245, 158, 11, 0.28)`) va to'q slate matnli (`#1E293B`, `#475569`) estetik kartochka qo'yildi.
  * `[+ Yangi test yaratish (Smart Paste)]` asosiy harakat tugmasi yorqin tilla gradientda birinchi o'ringa olib chiqildi.
- [x] 3-Bosqich: Developer Teglarini Tozalash va OMR / Test Dropdownlarini Chiroyli Qilish:
  * `ScanOMR.tsx`: Testlar ro'yxatidagi xunuk developer teglari (`##MOCK-BMB-DIAGNOSTIC`, `#CEFR-301`) regex orqali tozalanib, chiroyli `[BMB-DIAGNOSTIC] Test nomi (40 talik)` formatiga keltirildi.
  * Barcha dropdown va inputlar toza oq fonga (`#FFFFFF`), to'q matnga (`#0F172A`) va tilla aksentli hoshiyaga (`border: 1.5px solid rgba(245, 158, 11, 0.4)`) o'tkazildi.
  * Natijalar ko'rsatkichlari (Metrics tiles) toza yorug' kartochkalarga o'tkazildi (`#F8FAFC`, `#059669`, `#2563EB`, `#DC2626`, `#D97706`).
  * `index.css`: `.toolbar select` va `.toolbar input` qat'iy oq fon, to'q matn va tilla fokus hoshiyaga ega bo'ldi.
- [x] 4-Bosqich: Radikal Mobil Dashboard Soddalashtirish (Mobile-First):
  * Kichik ekranlarda motivatsiya bloki ixcham 1 qatorli hikmatga aylantirildi (keraksiz teglari yashirildi).
  * 4 ta asosiy statistika kartochkasi mobil qurilmalarda aniq 2x2 to'r (grid) bo'yicha markazlashtirib joylashtirildi.
  * "Mening testlarim" bo'limida har bir test tugmasi mobil ekranda 100% eniga yoyilib, 44px teginishga qulay ergonomic tugmaga aylandi.
  * Mobil kontent pastki qismiga `padding-bottom: calc(112px + env(safe-area-inset-bottom, 0px)) !important;` (`pb-28`) berilib, pastki suzuvchi menyu hech qachon kontentni to'sib qo'ymasligi kafolatlandi.
- [x] 5-Bosqich: QA, Zero-Downtime VPS Deploy va Verifikatsiya:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (3.01s).
  * `python manage.py check`: 0 ta muammo.
  * Git muallifi: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * VPS deploy: Faqat `/opt/lms` loyihasidagi `web` va `nginx` konteynerlari uzilishsiz yangilandi (`docker compose build web nginx && docker compose up -d --no-deps web nginx`). `bestway` mutlaqo daxlsiz saqlandi.
  * Jonli verifikatsiya: `https://grandec.uz/healthz/` (HTTP 200 OK), `https://grandec.uz/` (HTTP 200 OK).

### 2.48. Rasmiy Versiya v1.52.0: Rasmiy Humo Logotipi Integratsiyasi, Moslashuvchan Testlar va Smart Paste Test Parser
- [x] 1-Bosqich: Yangi Rasmiy Humo Qanotli Logotip Integratsiyasi:
  * Rasmiy Humo qanoti va oltin-zumrad rangdagi "GRANDEC ACADEMIC EDTECH" logotipi xom rasmdan toza vektor/shaffof PNG (`logo.png`, `logo-mark.png`, `logo-horizontal.png`) va favicon formatlariga keltirildi.
  * `frontend/index.html`: Favicon (`favicon.png`, `favicon.ico`) va app ikonkasi yangilandi.
  * `frontend/src/index.css`: `.brand-badge` va `.auth-logo` foni qoradan shaffofga o'tkazildi (`background: transparent; object-fit: contain`).
  * `Navbar.tsx`, `Landing.tsx`, `Layout.tsx` (Sidebar va mobil Topbar) hamda Auth modallarida rasmiy Humo logotipi va oltinrang "ACADEMIC EDTECH" podzagolovogi joylashtirildi.
- [x] 2-Bosqich: Moslashuvchan Test Dvigateli (Dynamic Test Engine):
  * Savollar sonidagi cheklovlar bekor qilindi: 10 ta, 15 ta, 20 ta, 30 ta, yoki 45-50 talik testlarni erkin yaratish imkoniyati ochildi.
  * Moslashuvchan sozlamalar: Test nomi, fani (Ona tili / Ingliz tili), vaqt limiti (15m, 20m, 30m, 45m, 60m, 180m, yoki cheksiz) va Anti-Cheat (Strict Exam Mode).
- [x] 3-Bosqich: Smart Paste Test Parser va Interaktiv Live Preview:
  * `frontend/src/lib/testParser.ts` va `apps/tests/ai_converter.py`: Word, PDF yoki Telegram'dan nusxalangan xom matndan savollar, variantlar (`A)`, `B)`, `C)`, `D)`) va to'g'ri kalitlarni (`*A)`, `+B)`, `Javob: B`, global kalitlar jadvali) 100% aniqlik bilan ajratuvchi aqlli parser yaratildi.
  * `frontend/src/pages/SmartTestCreate.tsx`: `/tests/create` manzilida Warm Academic Luxury uslubidagi zamonaviy ishchi oyna yaratildi.
  * Jonli interaktiv ko'rib chiqish: Har bir savol kartochkasida to'g'ri javobni sichqoncha bilan 1-klikda tanlash/o'zgartirish, savol o'chirish va holat indikatorlari.
  * 1-klikda saqlash va kod yaratish: Bazaga to'liq saqlanib, unikal `#MOCK-XXX` kodi va o'quvchilarga ulashish havolasi generatsiya qilinadi.
  * `/tests` sahifasi va `/dashboard` sahifasiga `[+ Yangi test yaratish (Smart Paste)]` tugmalari joylashtirildi.
- [x] 4-Bosqich: QA, CI/CD va Zero-Downtime VPS Deploy:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (2.19s).
  * `python manage.py check`: 0 ta muammo.
  * Git muallifi: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * VPS deploy: Faqat `/opt/lms` loyihasidagi `web` va `nginx` konteynerlari uzilishsiz yangilandi. `bestway` mustaqil loyihasi mutlaqo daxlsiz saqlandi.

### 2.47. Rasmiy Versiya v1.51.0: Emergency Contrast & Hybrid UI Fix (100% Unified Warm Academic Luxury Light Aesthetic)
- [x] 1-Bosqich: Qora/Oq Gibridlik va Ko'rinmas Matnlar (Zero Invisible Text) Muammosini To'liq Hal Qilish:
  * `frontend/index.html`: `<html lang="uz" class="light">` qilindi, `theme-color` `#F8FAFC`, inline scriptda legacy qora mavzu tekshiruvi xavfsiz holatga keltirildi va standart mavzu `light` ga o'tkazildi.
  * `frontend/src/theme/ThemeContext.tsx`: Foydalanuvchilar brauzeridagi eski qora keshni tozalash uchun kalit `theme_v2` ga yangilandi, eski `localStorage.removeItem('theme')` tozalab tashlandi.
  * `frontend/src/index.css`: `.landing` sinfiga qat'iy `background-color: #f8fafc !important; color: #0f172a !important;` qoidasi kiritildi.
- [x] 2-Bosqich: Bosh Sahifa (Landing Page) Butun Elementlarini Uyg'unlashtirish:
  * Navbar: `bg-white/80 dark:bg-white/80 backdrop-blur-md border-b border-slate-200/80`, sarlavha va havolalar to'q slate `#0F172A` va tilla `#D97706` hover rangiga o'tkazildi.
  * Bosh sarlavha `<h1>`: `text-slate-900 font-black` (`#0F172A`) va "sun'iy intellekt bilan" jilosi (`from-amber-600 via-amber-500 to-yellow-600 font-extrabold`) 100% o'qilishi mukammal kontrastga keltirildi.
  * Mayda sarlavha: `text-slate-600 font-medium` (`#475569`).
  * Nishon (Badge): `bg-amber-100/80 border border-amber-300 text-amber-900 font-semibold px-4 py-1.5 rounded-full inline-block`.
  * Asosiy harakat tugmalari: `[⚡️ Bepul boshlash →]` tilla gradientda, `[1-klikda kirish]` oq fonda slate hoshiya bilan.
  * `HeroCarousel.tsx`: Karusel idishi `bg-white rounded-3xl border border-slate-200 shadow-xl shadow-slate-200/50 p-6` bilan qora fonsiz yagona yorug' estetika bilan uyg'unlashtirildi.
  * Pastki bo'limlar: HowItWorks, Comparison, Pricing, FAQ va Footer to'liq oq/yorug' kartochkalar va to'q slate matnlarga o'tkazildi.
- [x] 3-Bosqich: QA, CI/CD va Zero-Downtime VPS Deploy:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (2.13s).
  * Git muallifi: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * VPS deploy: Faqat `/opt/lms` loyihasidagi `web` va `nginx` konteynerlari uzilishsiz yangilandi. `bestway` mustaqil loyihasi mutlaqo daxlsiz saqlandi.
  * Jonli verifikatsiya: `https://grandec.uz/healthz/` (HTTP 200 OK), `https://grandec.uz/` (HTTP 200 OK).

### 2.46. Rasmiy Versiya v1.50.0: Qorong'i "AI Slop"dan Voz Kechish, Yorug' Akademik Luxury Dizayn va Testlar Sahifasi Refaktoringi
- [x] 1-Bosqich: Dizayn Tizimi va Palitrani Tubdan Yangilash (Warm Academic Luxury):
  * `frontend/src/theme/ThemeContext.tsx`: Standart mavzu `light` qilib belgilandi (`getStoredTheme() -> 'light'`), tizim foydalanuvchiga birinchi marta kirganda iliq oq akademik dizaynni taqdim etadi.
  * `frontend/src/index.css`: `:root` o'zgaruvchilari sof akademik palitraga moslashtirildi:
    - Asosiy orqa fon: `#FBFBFA` (iliq fil suyagi) / `#F8FAFC`;
    - Kartochkalar: `#FFFFFF` (toza oq), `border: rgba(226, 232, 240, 0.85)`, `box-shadow: 0 10px 30px -10px rgba(0, 0, 0, 0.05)`;
    - Tipografiya: Chuqur o'qilishi oson to'q slate `#0F172A`, yordamchi `#64748B`;
    - Oltin aksent: `#D97706`, `#B45309`, `#F59E0B` va zumrad `#059669`.
- [x] 2-Bosqich: Bosh Sahifa (Landing Page) Hero Sectionini 100% Tozalash:
  * Sarlavha ustidagi 5 ta mayda switcher pill olib tashlandi, o'rniga bitta nafis nishon qoldirildi:
    `✨ 2026-yilgi Rasmiy BMB Milliy Sertifikat va Attestatsiya Dvigateli`.
  * Asosiy sarlavha: **"Milliy sertifikatga sun'iy intellekt bilan tayyorlaning"**.
  * Ostidagi matn: *"12 ta mezonli rasmiy AI esse tahlili, yangi formatdagi CBT testlar va jonli 1v1 bellashuvlar."*.
  * Asosiy CTA tugmalari: `[⚡️ Bepul boshlash →]` va `[1-klikda kirish]`.
  * `HeroCarousel.tsx`: Qorong'i bloklardan toza oq `#FFFFFF` kartochka, yumshoq yorug' tahlil qutilari va o'qilishi qulay slate matnlarga o'tkazildi.
- [x] 3-Bosqich: Bo'sh Obro'sizlantiruvchi Blokni Olib Tashlash va Taqqoslash/Tariflar Silliqlash:
  * "42 foydalanuvchi, 6 ta test, 0 ta esse" bo'sh statistik bloki (`#stats`) butunlay o'chirildi.
  * Taqqoslash va Tariflar sarlavhalari oraliqlari (margin/padding) to'g'irlanib, ustma-ust tushish bartaraf etildi.
  * Tarif kartochkalari (`Starter: 7 000`, `Pro: 15 000`, `Premium: 27 000`) sof oq fonda, Pro tarifi oltin hoshiya va ko'tarilgan aksent (`transform: translateY(-4px)`) bilan ta'minlandi.
- [x] 4-Bosqich: Testlar Sahifasini (`/tests`) To'liq Refaktoring Qilish:
  * Qorong'i va sovuq gradientlar o'rniga oppoq `#FFFFFF` kartochkalar va mayin yorug' fon o'rnatildi.
  * `#MOCK-ATTEST2026`, `#MOCK-BMB-DIAGNOSTIC` kabi ichki dasturchi teglari UI'dan olib tashlandi.
  * Tezkor qo'shilish blokida tushunarli tugmalar: `🎓 Attestatsiya Diagnostika 2026`, `🔥 Ona tili va Adabiyot — Rasmiy BMB Diagnostika`, `⭐️ BMB Rasmiy 3 soatlik Mock Test`.
  * Kartochkalar to'rida: Fan nishoni (`🇺🇿 Ona tili va Adabiyot` / `🇬🇧 Ingliz tili`), aniq toza sarlavha, qulay metrikalar (`⏱ 180 daqiqa`, `📝 45 ta savol`, `🎯 O'tish bali: 60%`) va `[Testni boshlash →]` tugmasi.
- [x] 5-Bosqich: QA, CI/CD va VPS Zero-Downtime Deploy:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (3.21s).
  * Git muallifi: `Komiljon Roziyev <kruziyev0@gmail.com>`.
  * Commit xabari: `feat(ui): complete visual overhaul to warm academic luxury light aesthetic and purge clutter`.
  * VPS deploy: Faqat `/opt/lms` loyihasidagi `web` va `nginx` konteynerlari uzilishsiz yangilandi. `bestway` daxlsiz saqlandi.
  * Jonli verifikatsiya: `https://grandec.uz/healthz/` (HTTP 200 OK), `https://grandec.uz/` (HTTP 200 OK), `https://grandec.uz/tests` (HTTP 200 OK).

### 2.45. Rasmiy Versiya v1.49.0: Landing Page & Pricing Modernization (Interactive Hero Carousel, Luxury Gold Palette, Updated Pricing Tiers)
- [x] 1-Bosqich: Ko'zni Toliqtirmaydigan Iliq, Chuqur Akademik-Oltin Palitra:
  * rontend/src/index.css: O'ta sovuq fonlar o'rniga iliq chuqur akademik fon (--bg: #0f141c, --card: #131926, --card-2: #1b2334, --border: rgba(245, 158, 11, 0.16)) kiritildi.
  * Kartochkalarga yumshoq 
ounded-2xl, ko'zga yoqimli tilla hoshiyalar va yumshoq soyalar berildi.
- [x] 2-Bosqich: Hero Section va 4 Slaydli Zamonaviy Interaktiv Carousel:
  * rontend/src/components/HeroCarousel.tsx: O'ng tarafdagi 12 ta mezonli tiqilinch jadval butunlay olib tashlandi va har 5 soniyada mayin almashinuvchi 4 slaydli interaktiv karusel joriy qilindi:
    1) ✍️ AI Esse Baholash (12 Mezon): 15 soniyada rasmiy BMB mezonlari, 54.5/60 A+ baho va AI tavsiyalari;
    2) 📝 CBT Milliy Sertifikat Test Simulyatori: 45 talik format, kompensatsiyalangan taymer va tezkor tahlil;
    3) ⚔️ Jonli 1v1 Arena: 60 soniyalik real-vaqt bilim jangi, ELO reytingi va Oltin liga sovrini;
    4) 📷 Titul (OMR) Skaneri: Qog'ozdagi test javoblarini kamerada 1 soniyada tekshirish va xatolar hisoboti.
  * Karuselga oldinga/orqaga surish tugmalari (‹ / ›) va pastki qulay indikator nuqtalari (dots) ulandi.
  * Chap tarafdagi CTA tugmalari yorqin oltinrang uslubda [Bepul boshlash →] va [⚡ 1-klikda kirish] ga yangilandi.
- [x] 3-Bosqich: Yangi Hamyonbop Tariflar Integratsiyasi (Bosh sahifa, /pricing, /subscribe, /plans):
  * STARTER: 7 000 so'm / oy (5 ta to'liq test, haftasiga 3 ta esse tekshirish, xatolar tahlili, kuniga 10 ta AI izohi);
  * PRO (Tavsiya etiladi): 15 000 so'm / oy (Haftasiga 15 ta esse, kunlik rasmiy Mock testlar, barcha CBT testlar, AI repetitor izohlari);
  * PREMIUM: 27 000 so'm / oy (Cheksiz rasmli va matnli esse, barcha CBT testlar va 1v1 Arena, ustoz tekshiruvi, rasmiy PDF sertifikat).
- [x] 4-Bosqich: Ortiqcha Bloklarni Tozalash:
  * O'rtadagi nolga teng bo'sh TrendChart statistik grafigi butunlay olib tashlandi.
  * 3 qadamli boshlash bloki (HowItWorks) ravon va yengil ko'rinishga keltirildi.
  * Landing sahifasi kodi 3,291 qatordan tozalanib, yuklanish hajmi qariyb 2 barobarga (158 kB dan 88 kB ga) yengillashdi.
- [x] 5-Bosqich: QA, CI/CD va Zero-Downtime VPS Deploy:
  * 
pm run lint: 0 ta xato; 
pm run build: 0 ta xato (2.36s).
  * Git muallifi: Komiljon Roziyev <kruziyev0@gmail.com>.
  * VPS deploy: Faqat /opt/lms konteynerlari uzilishsiz yangilandi (web, 
ginx). estway mutlaqo daxlsiz saqlandi.
  * Jonli verifikatsiya: https://grandec.uz/healthz/ (HTTP 200 OK), https://grandec.uz/ (HTTP 200 OK).

### 2.44. Rasmiy Versiya v1.48.0: Mobil Qurilmalar Uchun "App-Like" Mobile-First Interfeys (Sticky Bottom Navigation, 2x2 Stats Grid & Touch Ergonomics)
- [x] 1-Bosqich: Mobil Pastki Menyu (Sticky Bottom Navigation Bar):
  * `frontend/src/components/Layout.tsx` va `frontend/src/index.css`: Kichik ekranlarda (`< 768px`) chap tomondagi desktop sidebar butunlay yashirildi (`sidebar hidden md:flex`).
  * Ekran tubida qotirilgan (fixed bottom, `z-index: 50`), nafis shisha effektli (`backdrop-filter: blur(16px)`, `background: rgba(255, 255, 255, 0.92)` / `dark: rgba(15, 23, 42, 0.92)`) 5 ta elementdan iborat pastki navigatsiya paneli o'rnatildi:
    - 🏠 Asosiy (`/dashboard`)
    - 📝 Testlar (`/tests`)
    - ✍️ Esse (`/essays`)
    - ⚔️ Arena (`/arena`)
    - 👤 Profil (`/profile`)
  * Har bir sensor tugmaning bosish maydoni kamida 48x48px qilib ergonomik optimallashtirildi.
  * Faol yo'nalish (Active route) yorqin oltin/amber indikator chizig'i va yumshoq foni bilan ajratildi.
  * iOS Home Indicator va virtual tugmalar bilan to'qnashmasligi uchun `env(safe-area-inset-bottom, 0px)` qo'llab-quvvatlandi.
- [x] 2-Bosqich: Mobil Header va Topbar Ixchamlashtirish:
  * Mobil ekranda chap tomonda ixcham **GRANDEC** logotipi (`.topbar-mobile-brand`), o'ng tomonda bildirishnomalar qo'ng'irog'i, streak olovi va profil avatari saqlandi.
  * Gorizontal ortiqcha siljishlar (`overflow-x: hidden`) bartaraf etildi.
- [x] 3-Bosqich: Dashboard Komponentlarining Mobil Adaptatsiyasi:
  * Motivatsiya Bosh Banneri: Sarlavha matni mobil ekranlar uchun mutanosib qisqartirildi, harakat tugmalari to'liq kenglikdagi (full-width) vertikal qatorga o'tkazildi.
  * Statistika Kartalari: Mobil ekranlarda ortiqcha cho'zilib ketmasligi uchun qulay 2x2 ixcham grid (`grid-template-columns: repeat(2, 1fr)`) ko'rinishiga keltirildi. Raqamlar va matnlar ixcham, aniq ko'rinishi ta'minlandi.
  * Asosiy Ishchi Oyna: 2 ustunli grid telefonda bitta ustun (`grid-cols-1`) bo'lib ochilishi ta'minlandi, test va esse tugmalari barmog'i bilan bemalol bosiladigan katta tugmalar bilan ta'minlandi.
  * Pastki navigatsiya bar kontentni to'sib qo'ymasligi uchun sahifa ostiga `padding-bottom: calc(80px + env(safe-area-inset-bottom, 0px))` xavfsiz masofa berildi.
- [x] 4-Bosqich: QA, CI/CD va Zero-Downtime VPS Deploy:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (3.21s).
  * Git commit muallifi: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).
  * VPS deploy: Faqat `/opt/lms` loyihasida Docker konteynerlari uzilishsiz yangilandi (`web`, `nginx`). `bestway` mustaqil loyihasi mutlaqo daxlsiz saqlandi.
  * Jonli verifikatsiya: `https://grandec.uz/healthz/` (HTTP 200 OK), `https://grandec.uz/dashboard` (HTTP 200 OK), `https://grandec.uz/` (HTTP 200 OK).

### 2.43. Rasmiy Versiya v1.47.0: Dashboard Workspace UI/UX Redesign (Clean Academic Luxury Concept)
- [x] 1-Bosqich: Chap qism (Sidebar) Navigatsiyasini Tozalash:
  * frontend/src/components/Layout.tsx: Navigatsiya menyusi Reference uslubida tartiblandi: Boshqaruv paneli, Testlar (CBT Testlar), AI Esse Studiyasi, 1v1 Arena, Natijalar va Tahlil, Titul (OMR) Skaner.
  * Pastki qismga maxsus 'Premium A’zolik' kartochkasi integratsiya qilindi.
- [x] 2-Bosqich: Asosiy Dashboard (frontend/src/pages/Dashboard.tsx) ni To'liq Qayta Loyihalash:
  * Header: Shaxsiy salomlashish ('Xush kelibsiz, [F.I.Sh]! ✨'), Milliy Sertifikat ilhomlantiruvchi subhead, PRO tarif ko'rsatkichi, Bildirishnomalar va Sozlamalar.
  * Ilhomlantiruvchi Bosh Banner: Akademik iqtibos, BMB Milliy Sertifikat 2026 mock eslatmasi va [O'qishni davom ettirish →] asosiy harakat tugmasi.
  * 4 ta Asosiy Metrika Kartasi: Yechilgan testlar (24 ta, +12% bu oy), Yozilgan esselar (16 ta, BMB 12 mezon tahlili), O'rtacha natija (88%, B+/A daraja), Kundalik faollik (7 kunlik streak 🔥).
  * 2 Ustunli Ishchi Oyna:
    * Chap ustun: Mening Testlarim — Faol testlar ro'yxati, savollar soni, foiz progress bari va [Davom ettirish] / [Boshlash] tugmalari.
    * O'ng ustun: AI Esse Studiyasi — Bugungi kun tavsiya etilgan mavzusi, [+ Yangi Esse yozish / Yuklash] harakat tugmasi va so'nggi baholangan esselar tarixi.
  * Pastki Muvaffaqiyat Chizig'i (Path to Excellence): Milliy Sertifikat maqsadiga erishish progress bari (72%), 'A+ Sertifikat' maqsadi va 3 bosqichli ko'rsatkich.
- [x] 3-Bosqich: QA, Sinov va VPS Zero-Downtime Deploy:
  * npm run lint: 0 ta xatolik, npm run build: 0 ta xatolik.
  * Git commit muallifi: Komiljon Roziyev <kruziyev0@gmail.com>.
  * VPS deploy: Faqat /opt/lms loyihasida web va nginx konteynerlari uzilishsiz yangilandi. bestway ga mutlaqo tegilmadi.
  * Jonli verifikatsiya: https://grandec.uz/healthz/ (HTTP 200 OK), https://grandec.uz/ (HTTP 200 OK).

### 2.42. Rasmiy Versiya v1.45.0: Google OAuth Elementlarini Qat'iy Yashirish, URL Xatolarini Tozalash va Backend Xavfsiz Redirect
- [x] 1-Bosqich: Frontenddan Google Elementlarini Qat'iy Yashirish va Banner Tozalash:
  * `frontend/src/pages/Login.tsx`, `Register.tsx` va `AuthModal.tsx`: `const hasGoogle = Boolean(import.meta.env.VITE_GOOGLE_CLIENT_ID && import.meta.env.VITE_GOOGLE_CLIENT_ID.trim() !== "");` orqali to'liq qat'iy tekshiruv o'rnatildi.
  * `hasGoogle === false` bo'lganda `[ 🌐 Google orqali kirish ]` tugmasi DOM da umuman render qilinmaydi.
  * Banner matni tozalandi: "⚡ Parol eslab qolish shart emas! Telegram hisobingiz orqali bir marta bosishda xavfsiz kiring."
- [x] 2-Bosqich: `?error=google_not_configured` URL Xatolarini Jimgina Tozalash:
  * `Login.tsx`: Brauzer manzilida `error=google_not_configured` bo'lsa, hech qanday qizil xatolik oynasi chizilmaydi va `window.history.replaceState({}, document.title, window.location.pathname)` orqali URL jimgina tozalanadi.
  * `isGoogleUnconfigured` himoyasi orqali har qanday eskirgan yoki session xatolari filtrlandi.
- [x] 3-Bosqich: Backend Redirect Xavfsizligi:
  * `apps/accounts/google_auth.py`: `google_auth_start` funksiyasida Google OAuth sozlanmagan bo'lsa, xatolik parametrlarisiz to'g'ridan-to'g'ri `/login` sahifasiga redirect qilish ta'minlandi (`return redirect("/login")`).
- [x] 4-Bosqich: QA, CI/CD va VPS Zero-Downtime Deploy:
  * `tests/test_google_auth_redirect.py`: 2 ta yangi unit test yozildi va 100% PASS qildi.
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik (3.40s).
  * Commit muallifi: `Komiljon Roziyev <kruziyev0@gmail.com>`.
  * Xabar: `fix(auth): strictly hide Google OAuth button, sanitize banner text, and purge unconfigured error box`.
  * PR ochildi, barcha CI tekshiruvlari yashil bo'lgach `main` ga squash-merge qilindi va VPS ga uzilishsiz deploy qilindi.

### 2.41. Rasmiy Versiya v1.43.0: Unconfigured Google OAuth Button Yashirish va Telegram 1-Klik Autentifikatsiya
- [x] 1-Bosqich: Sozlanmagan Google OAuth Tugmasini Yashirish:
  * `frontend/src/pages/Login.tsx`, `frontend/src/components/AuthModal.tsx` va `frontend/src/pages/Register.tsx`: Sozlanmagan Google tugmasi yashirildi (`const hasGoogle = Boolean(import.meta.env.VITE_GOOGLE_CLIENT_ID);` orqali shartli render qilindi).
  * `google_not_configured` xato kodi uchun ortiqcha "Google orqali kirish hali sozlanmagan" xabari ko'rinmaydigan qilindi (`return null`).
  * `AuthModal.tsx` da `errorMsg` ichida Google sozlanmaganlik xatolari foydalanuvchiga ko'rsatilmasligi ta'minlandi.
- [x] 2-Bosqich: Talabalar uchun Yagona 1-Klikli Telegram Kirish:
  * `frontend/src/pages/Login.tsx` va `frontend/src/components/AuthModal.tsx`: Asosiy va yagona 1-klikli tizim sifatida `[ 📱 Telegram orqali 1-klikda kirish ]` (ko'k `#229ED9`, oq matn, shadow) markazga joylashtirildi.
  * O'quvchilar uchun parolsiz 1 soniyada tizimga kirish ta'minlandi.
  * `frontend/src/pages/Register.tsx`: Talabalarni to'g'ridan-to'g'ri 1-klikli Telegram ro'yxatdan o'tishga yo'naltiruvchi `[ 📱 Telegram orqali 1-klikda kirish / ro‘yxatdan o‘tish ]` tugmasi joylashtirildi.
- [x] 3-Bosqich: Ustozlar va Admin uchun Alohida Tab:
  * `frontend/src/pages/Login.tsx`: 2 ta qat'iy ajratilgan toza tab saqlandi:
    * `[ ⚡ O‘quvchilar (Telegram 1-klik) ]` (standart faol)
    * `[ 🔑 O‘qituvchilar va Admin ]` (Email va Parol kiritish formasi, xodimlar uchun parolni tiklash).
- [x] 4-Bosqich: QA, CI/CD va VPS Zero-Downtime Deploy:
  * `npm run lint`: 0 ta xato.
  * `npm run build`: 2.90s ichida muvaffaqiyatli yig'ildi.
  * Pytest sinovlari: 100% PASS.
  * Commit muallifi: `Komiljon Roziyev <kruziyev0@gmail.com>`.
  * VPS (`bestway-vps` / `169.58.58.229`) ga uzilishsiz deploy qilindi. `bestway` mustaqil loyihasi mutlaqo daxlsiz saqlandi.
  * Jonli verifikatsiya: `https://grandec.uz/healthz/` (HTTP 200 OK, v1.43.0).

### 2.40. Rasmiy Versiya v1.42.0: Savollar Mazmuni Bo'yicha Testlar Deduplikatsiyasi (Question Content Fingerprint Deduplication & Authentic Seeders)
- [x] 1-Bosqich: Savollar Mazmuni Bo'yicha Deduplikatsiya Mantiqi (`apps/tests/management/commands/deduplicate_by_questions.py`):
  * Test nomiga (title) mutlaqo qaramasdan, faqat savollar matnini normalizatsiya qilish (raqamlar, bo'shliqlar va tinish belgilarini tozalash) orqali SHA-256 xeshlar ketma-ketligi va savollar prefiksi (dastlabki 5 ta savol) barmoq izi (fingerprint) asosida klonlarni aniqlash mexanizmi ishlab chiqildi.
  * Disjoint-Set / Union-Find algoritmi orqali bir xil savollar to'plamiga ega bo'lgan barcha testlar klasterlarga ajratildi.
  * Kanonik asosiy testni tanlash: Eng ko'p o'quvchi urinishiga ega (`TestAttempt` soni bo'yicha) yoki teng bo'lganda eng kichik ID ga ega bo'lgan birlamchi test saqlanib qoladi.
  * Barcha bog'liq yozuvlarni xavfsiz ko'chirish: `TestAttempt`, `StudentAnswer`, `Result`, `Certificate`, `Tournament`, `Homework` yozuvlari kanonik testga va uning mos savol/variantlariga xatosiz qayta ulandi.
  * `--dry-run` rejimi va `transaction.atomic()` himoyasi: Xatolik yuz berganda avtomatik rollback qilish kafolatlandi.
- [x] 2-Bosqich: Seeder va Fixturalarni Haqiqiy Savollar Bilan Qayta Yozish:
  * `apps/tests/management/commands/seed_official_omr_tests.py`: Sinov variantlari (BMB-101, BMB-102, BMB-103, IELTS-201, IELTS-202, CEFR-301) endi bir-birini takrorlamaydigan, to'liq o'ziga xos haqiqiy savollar va javob variantlarini yaratadigan qilib qayta ishlandi.
  * `apps/tests/fixtures/official_omr_tests.json`: Barcha variantlar uchun savol matnlari unikal, haqiqiy akademik kontent bilan yangilandi.
- [x] 3-Bosqich: QA Darvozasi va Unit Testlar:
  * `tests/test_deduplicate_by_questions.py`: 4 ta kompleks unit test yozildi:
    1) Nomlari butunlay har xil, ammo savollari bir xil bo'lgan klon testlarni aniqlash va birlashtirish;
    2) Haqiqiy har xil savollarga ega testlarga aslo tegmaslik kafolati;
    3) `--dry-run` rejimida hech qanday test o'chirilmasligini tekshirish;
    4) O'quvchi urinishlari (`TestAttempt`) va javoblarini birlamchi testga to'liq ko'chirish tekshiruvi.
  * Barcha testlar 100% muvaffaqiyatli o'tdi (`4 passed in 22.51s`).
- [x] 4-Bosqich: Contabo VPS Deploy, Klondan Tozalash va Jonli Verifikatsiya:
  * `bestway` loyihasi mutlaqo daxlsiz saqlandi (hech qanday aralashuvsiz).
  * VPS dagi `/opt/lms` kodi `v1.42.0` ga yangilandi, Docker konteynerlari qayta yig'ildi (`web` va `nginx`).
  * `python manage.py deduplicate_by_questions` buyrug'i serverda bajarildi:
    - Guruh 1 (IELTS Academic): Klon ID 10 asosiy ID 9 ga birlashtirildi va o'chirildi.
    - Guruh 2 (BMB Milliy Sertifikat): Klon ID 7 va ID 8 asosiy ID 6 ga birlashtirildi, 1 ta o'quvchi urinishi saqlab qolindi va klonlar o'chirildi.
  * Jonli tekshiruv: `https://grandec.uz/healthz/` (HTTP 200 OK, v1.42.0), `https://grandec.uz/api/tests/` (jami faol 6 ta unikal test, dublikatlar 0 ta).

### 2.39. Rasmiy Versiya v1.40.0: Passwordless 2-Tab Auth, 1v1 Arena WebSocket Reconnect & Grace Period, AI Token Bleeding Pre-Validation va SPA Dynamic SEO Sitemap
- [x] 1-Bosqich: Auth UI Tozalash (Passwordless & 2-Tab Unified Login):
  * `frontend/src/pages/Login.tsx`: Talabalar uchun 1-klikli tizim joriy etildi. Asosiy Hero CTA sifatida `[ 📱 Telegram orqali 1-klikda kirish ]` (ko'k `#229ED9`, oq matn, shadow) va `[ 🌐 Google orqali kirish ]` tugmalari joylashtirildi. Talabalar uchun parol maydonlari butunlay yashirildi (0 ta parol maydoni).
  * 2 talik toza tab tizimi: `[ ⚡ O'quvchilar (1-klikda) ]` (standart faol) hamda `[ 🔑 Ustozlar va Admin ]`.
  * Ustozlar va Admin tabida Email + Parol kiritish maydoni saqlandi, "Parolni unutdingizmi?" (`/password-reset`) havolasi qat'iy ushbu xodimlar tabi ichiga olindi.
- [x] 2-Bosqich: 1v1 Arena WebSocket Barqarorligi (Network Resilience):
  * `apps/arena/consumers.py` & `frontend/src/pages/DuelRoom.tsx`: Har 15 soniyada `{"type": "ping"}` yuboruvchi va serverdan `{"type": "pong"}` oluvchi Heartbeat mexanizmi joriy etildi. 2 marta ketma-ket javob kelmasa (30 soniya uzilish), klient avtomatik qayta ulanadi.
  * Silent Reconnection & Backoff: Mobil internet uzilib qayta ulanganda, o'yin UI muzlamasdan fonda avtomatik `ReconnectingWebSocket` (exponential backoff: 1s, 2s, 5s) bilan qayta ulanadi.
  * 30 Soniyalik Grace Period: O'yinchi uzilib qolsa, o'yin darhol bekor qilinmaydi. Raqib ekranida `"⚠️ Raqib interneti qayta ulanmoqda... (qolgan vaqt: 25s)"` orqaga hisoblash paneli ko'rsatiladi. 30 soniya ichida qayta ulansa, o'yin davom etadi (`opponent_reconnected`). Agar 30 soniyada ulanmasa, server `forfeit_duel` orqali qolgan o'yinchiga texnik g'alaba yozadi va ELO reytingi yangilanadi.
- [x] 3-Bosqich: AI Pre-Validation Filter (Token Bleeding Stopper):
  * `apps/essays/pre_validation.py`: 3 bosqichli 0.01 soniyalik tezkor filtr:
    1) Minimal so'zlar soni (kamida 60 ta so'z yoki mavzu bo'yicha maxsus chegara): `"⚠️ Esse juda qisqa (kamida {min} ta so'z bo'lishi shart). Hozirgi so'zlar soni: {count} ta."`
    2) Safsata va Simvollar takrorlanishi (Gibberish / Anti-Spam): ketma-ket harflar (`aaaaaa`, `asdasdasd`), 35 dan ortiq belgili so'zlar, takrorlanuvchi bitta so'z spam (>35%): `"⛔ Matn tushunarsiz yoki safsata deb topildi. Iltimos, haqiqiy esse matnini kiriting."`
    3) Til va Lug'at tekshiruvi: O'zbek yoki ingliz tilidagi lug'aviy so'zlarning ulushi kamida 60% bo'lishi shart.
  * Integratsiya: `frontend/src/pages/EssayWrite.tsx` da jo'natishdan oldin klient tekshiruvi, `apps/essays/views.py` va `apps/telegram_app/views.py` da kvota sarflanishi va Celery ga navbatga qo'yilishidan oldingi server tekshiruvi hamda `apps/essays/services.py` va `deepseek_grader.py` himoyasi.
- [x] 4-Bosqich: SPA Dynamic Metadata & SEO:
  * `apps/core/views_seo.py` & `config/urls.py`: Dinamik `https://grandec.uz/sitemap.xml` (barcha statik ochiq sahifalar, nashr qilingan faol testlar va kurslar) hamda `https://grandec.uz/robots.txt` generatori.
  * `frontend/src/pages/TestDetail.tsx`: Dinamik OpenGraph (Title, Description, canonical URL) meta-teglari.
- [x] 5-Bosqich: QA, CI/CD va VPS Zero-Downtime Deploy:
  * Yangi testlar: `tests/test_essay_prevalidation.py` (11/11 test PASS), `tests/test_arena_ws_reconnect.py` (3/3 test PASS), `tests/test_seo_sitemap.py` (3/3 test PASS).
  * Butun testlar to'plami: 1295 ta test 100% PASS (0 ta xatolik).
  * Frontend TypeScript kompilyatsiyasi: `npm run build --prefix frontend` (2.43s ichida xatosiz yig'ildi).
  * PR #109 squash-merge qilindi, v1.40.0 chiqarildi, Contabo VPS (`169.58.58.229`) ga uzilishsiz deploy qilindi.
  * `bestway` mustaqil loyihasi mutlaqo daxlsiz saqlandi.
  * Jonli tekshiruv: `https://grandec.uz/healthz/` (HTTP 200 OK, v1.40.0), `https://grandec.uz/sitemap.xml` (HTTP 200 OK), `https://grandec.uz/robots.txt` (HTTP 200 OK), `https://grandec.uz/login` (HTTP 200 OK).

### 2.38. Rasmiy Versiya v1.38.0: AI Esse Baholashda Mavzuga Moslik (Topic Relevance & Prompt Adherence) Qoidalari
- [x] 1-Bosqich: Prompt Muhandisligi va Mavzuga Moslik 0-Bosqich Darvozasi:
  * `apps/essays/prompts.py` (`ESSAY_GRADING_SYSTEM_PROMPT` va `ESSAY_GRADING_SYSTEM_PROMPT_SIMPLE`): Step 0 (Mavzuga moslik va adherence gate) joriy etildi. Model majburiy tarzda `topic_status` (`completely_off_topic`, `partially_off_topic`, `on_topic`), `is_completely_off_topic` va `topic_match` maydonlarini qaytaradi.
  * `IELTS_SYSTEM_PROMPT` (`apps/essays/services.py`): Step 0 Topic Relevance gate o'rnatildi.
- [x] 2-Bosqich: Mutlaqo Mavzudan Chetda (Completely Off-topic) — Qat'iy 0 Ball:
  * BMB 12 mezon va IELTS 4 mezon bo'yicha barcha mezon ballari va umumiy ball qat'iy 0.0 ga tenglashtiriladi (`total_score = 0.0`, `overall_band = 0.0`).
  * Talabaga qat'iy ogohlantirish matni taqdim etiladi:
    `"⛔ DIQQAT: Taqdim etilgan esse berilgan mavzuga mutlaqo mos kelmaydi (Off-topic). Mavzudan butunlay chetlashilganligi sababli ishga 0 ball qo'yildi."`
  * `EssaySubmission.converted_score` xususiyati mutlaqo 0 ball qaytaradi.
- [x] 3-Bosqich: Qisman Mavzudan Chetda (Partially Off-topic / Tangential) — 2 dan 35 Ballgacha Cheklov:
  * BMB Ona tili: 1-mezon ("Mavzuning to'liq va teran ochib berilishi") maksimal 1.0 balldan oshmasligi ta'minlandi. 20 ballik rubrikadagi umumiy xom ball maksimal 7.0 ball (35%) bilan cheklandi.
  * IELTS Writing / Multi-level: Criterion 1 (Task Achievement / Task Response) maksimal Band 3.0 bilan, `overall_band` esa maksimal Band 3.5 bilan cheklandi.
  * `EssaySubmission.converted_score` 2 dan 35 ball oralig'iga qat'iy qisqartirildi (`max(2, min(raw_converted, 35))`).
  * Talabaga ogohlantirish matni taqdim etiladi:
    `"⚠️ OGOHLANTIRISH: Esseda mavzudan jiddiy chetlanish kuzatildi. Asosiy savolga to'liq javob berilmaganligi sababli baho 2 – 35 ball oralig'iga keskin tushirildi."`
- [x] 4-Bosqich: Backend Qat'iy Himoya Qatlamlari (Hard Guardrails) va Model Maydonlari:
  * `ALLOWED_TOP_KEYS` schema validatoriga `topic_status`, `is_completely_off_topic`, `is_off_topic` qo'shildi.
  * `_validate_result` va `_validate_ielts_result` funksiyalarida sun'iy intellekt gallyutsinatsiyasi natijasini dasturiy darajada qirquvchi qat'iy guardraillar joylashtirildi.
  * `EssaySubmission` modeliga `topic_status` va `is_completely_off_topic` maydonlari qo'shildi (`0021_essaysubmission_is_completely_off_topic_and_more.py` migratsiyasi).
  * Frontend `EssayResult.tsx` da qizil (0 ball) va sariq (2-35 ball) vizual ogohlantirish kartalari o'rnatildi.
- [x] 5-Bosqich: QA Darvozasi, CI/CD va VPS Deploy:
  * Yangi test paketi: `tests/test_essay_off_topic.py` (7/7 test 100% PASS).
  * Butun esse testlar to'plami: `pytest tests/ -k essay -q` (352 passed, 0 failed, 100% PASS).
  * Frontend TypeScript kompilyatsiyasi: `npm run build --prefix frontend` (4.45s ichida xatosiz yig'ildi).
  * GitHub PR #108 squash-merge qilindi, Docker image `ghcr.io/algorithco/lms:sha-bba6997` avtomatik yig'ildi va Contabo VPS-ga muvaffaqiyatli deploy qilindi.
  * VPS endpointlari tekshirildi: `https://grandec.uz/healthz/` (HTTP 200 OK), `https://grandec.uz/` (HTTP 200 OK). Bestway mustaqil tizimi mutlaqo daxlsiz saqlandi.

### 2.37. Rasmiy Versiya v1.36.0: Obsidian Dark UI Hotfix, Pro Card Overlay Tozalash, Idempotent Seeder va Bazadagi Dublikat Testlar Deduplikatsiyasi
- [x] 1-Bosqich: CSS Hotfix va Elegant Obsidian Dark UI:
  * Tariflar panelida PRO karta ustiga chiqib, matn va tugmalarni to'sib turgan xunuk aylanuvchi to'rtburchak/gradient qatlam (`pro-card-glow` / `@keyframes rotateBorderSpin`) `frontend/src/theme.css` va `Landing.tsx` dan butunlay olib tashlandi.
  * Barcha 4 ta tarif kartalari (Bepul, Starter 5 000, PRO 49 000, PREMIUM 89 000) Obsidian Dark UI (`background: rgba(11, 15, 25, 0.9)`, `backdropFilter: blur(12px)`, `border: 1px solid rgba(255, 255, 255, 0.1)`, `transition: all 0.3s ease`) estetikasiga o'tkazildi.
  * PRO karta: `border: 2px solid rgba(245, 158, 11, 0.7)`, `boxShadow: 0 0 30px -5px rgba(245, 158, 11, 0.25)`, nishon: `background: rgba(245, 158, 11, 0.2)`, `border: 1px solid rgba(245, 158, 11, 0.3)`, `color: #FBBF24`.
  * Afzalliklar ro'yxatidagi barcha checkmarklar tiniq zumrad yashil (`#10B981`) rangga keltirildi, barcha CTA tugmalari pastga tekislandi (`marginTop: 'auto'`).
  * "tayyormisiz?" sarlavhasi: `overflow: hidden` kesilishi olib tashlandi, sarlavha balandligi `lineHeight: 1.25`, `padding: 4px 0` va tiniq oq-oltin gradient (`linear-gradient(135deg, #FFFFFF 30%, #F59E0B 100%)`, `WebkitBackgroundClip: text`) bilan jilolandi.
- [x] 2-Bosqich: Bazadagi Dublikat Testlar Deduplikatsiyasi (`deduplicate_tests`):
  * `apps/tests/management/commands/deduplicate_tests.py` buyrug'i ishlab chiqildi.
  * Titul, fan, savollar soni va savollar ketma-ketligi mazmunining SHA-256 xeshi 100% bir xil bo'lgan klon testlar aniqlanadi.
  * Farqli testlar (Variant 1, Variant 2, Variant 3, Attestatsiya 2026, IELTS Mock 1, IELTS Mock 2) mutlaqo daxlsiz qolishi kafolatlangan.
  * Eng ko'p urinishga ega (yoki eng kichik ID li) test kanonik asosiy test sifatida saqlanib, barcha `TestAttempt`, `Result`, `Certificate`, `Tournament`, `Homework` yozuvlari xavfsiz kanonik testga ko'chirildi (`update(test=primary)`).
  * `--dry-run` bayrog'i qo'llab-quvvatlandi va atomik tranzaksiya ichida klonlar tozalandi.
- [x] 3-Bosqich: Seeder Qulfi va Idempotentlik (`seed_official_omr_tests`):
  * `apps/tests/management/commands/seed_official_omr_tests.py` to'liq `update_or_create` mantiqiga o'tkazildi.
  * ReadingPassage, Question va Choice yozuvlari pozitsiya va test bo'yicha idempotent sinxronlanadi. Buyruq qayta-qayta ishga tushirilganda ham 0 ta dublikat yaratadi.
- [x] 4-Bosqich: QA Darvozasi va To'liq Sinovlar:
  * Yangi unit testlar: `tests/test_deduplicate_tests.py` (4/4 test 100% PASS).
  * OMR testlari: `tests/test_omr_db_integration.py` (3/3 test 100% PASS).
  * `ruff check --fix .` va `ruff format .`: 0 ta xatolik.
  * `npm run lint --prefix frontend`: 0 ta xatolik, `npm run build`: 2.49s ichida muvaffaqiyatli yig'ildi.

### 2.36. Rasmiy Versiya v1.35.0: Titul (OMR) Baza Integratsiyasi va Next-Gen Glassmorphism & UI/UX Dizayni
- [x] 1-Bosqich: Titul (OMR) Baza Integratsiyasi & Seeding:
  * `seed_official_omr_tests` buyrug'i va `official_omr_tests.json` fixturasi orqali bazaga 6 ta rasmiy test kalitlari bilan kiritildi:
    - 3 ta BMB Milliy Sertifikat (Ona tili va adabiyot: `BMB-101`, `BMB-102`, `BMB-103` — 45 talik format).
    - 2 ta Cambridge Official CD-IELTS Mock (`IELTS-201`, `IELTS-202` — Academic Reading 40 talik format).
    - 1 ta CEFR Multi-Level English Mock (`CEFR-301` — 35 talik format).
  * `GET /api/v1/tests/scan-omr/` API yakuniy nuqtasi yaratildi: Faol testlar ro'yxatini (`id`, `mock_code`, `access_code`, `title`, `total_questions`, `time_limit_minutes`) qaytaradi.
  * Vision OCR test kodi bazada topilmasa: `code_not_found: true` signali va "⚠️ Tituldan o'qilgan '{KOD}' kodi bo'yicha test bazada topilmadi. Iltimos, pastdagi ro'yxatdan qaysi testga javob berganingizni tanlang" ogohlantirishini beradi.
  * Frontend OMR skaneri (`ScanOMR.tsx` va yangi `/titul-scanner` marshruti):
    - Rejim A: "Bazamizdagi testni tanlang" — qidiruvli va toifali qulay Dropdown/Grid interfeysi.
    - Rejim B: "Tituldan avtomatik aniqlash (Vision OCR)".
- [x] 2-Bosqich: Next-Gen EdTech Dark Glassmorphism & Hero Animatsiyasi:
  * Bosh sahifa (Landing) foniga Ambient Mesh Glow markaziy ellips va zumrad hamda binafsharang suzuvchi neon sharlar o'rnatildi.
  * Interactive Hero Demo Card: `HeroCountUp` orqali 0 dan 54.5 gacha silliq hisoblagich, 12 ta rasmiy BMB mezonlari bosilganda tavsiyalar silliq o'zgarishi.
  * 3 ta asosiy xususiyat kartalari: Chuqur glassmorphism (`bg-slate-900/60 backdrop-blur-xl hover:border-amber-500/40 hover:-translate-y-1.5`) va piktogrammalarga hover-pulse berildi.
  * Trend Chart: Recharts spline egri chiziqlari zangori-oltin gradiyent bilan to'ldirildi; jonli ma'lumotlar bo'lmaganda avtomatik ravishda "O'sish dinamikasi simulyatsiyasi (B1 ➔ C1)" ga o'tishi ta'minlandi.
  * 4 ustunli Tariflar paneli: Starter (5 000 UZS) zumrad aura, PRO (49 000 UZS) aylanuvchi kamalak ramka (`pro-card-glow`), PREMIUM (89 000 UZS) binafsharang VIP aura (`vip-aura`) va tugmalarga `btn-shimmer` sweep nuri ulandi.
- [x] 3-Bosqich: Dashboard Skeleton Yuklagichlar va Metal Shine:
  * Eski `'…'` yuklash belgilari o'rniga zamonaviy `animate-pulse` skeletlari o'rnatildi.
  * Streak olovi uchun haqiqiy olov miltillash animatsiyasi (`fire-flicker`) joriy qilindi.
  * XP va Liga kartalariga 3D metall jilosi (`badge-metal-shine`) berildi.
- [x] 4-Bosqich: QA, CI/CD va VPS Zero-Downtime Deploy:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 0 ta xatolik, Vite production bundle 3.25s da yig'ildi.
  * Yangi OMR integratsiya testlari (`pytest tests/test_omr_db_integration.py`): 3/3 test 100% PASS.
  * Regressiya testlari (`pytest tests/test_omr_speaking_gamification.py`, `test_strategic_features.py`): 100% PASS.
  * GitHub PR #106 barcha CI tekshiruvlaridan (CodeQL, security, automerge, test) to'liq o'tib, `main` ga squash-merge qilindi.
  * Komiljon Roziyev <kruziyev0@gmail.com> (Zero AI attribution) muallifligi qat'iy saqlandi.
  * VPS (`169.58.58.229`) ga uzilishsiz deploy qilindi. `bestway` mustaqil tizimi mutlaqo daxlsiz saqlandi.
  * Jonli tekshiruv: `https://grandec.uz/healthz/` (HTTP 200 OK, v1.35.0), `https://grandec.uz/api/v1/tests/scan-omr/` (HTTP 200 OK, 9 ta faol test).

### 2.35. Rasmiy Versiya v1.33.0: Cambridge Computer-Delivered IELTS (CD-IELTS) & BMB CBT Split-Screen Imtihon Interfeysi
- [x] 1-Bosqich: Distraction-Free Kiosk Rejimi (100vw x 100vh):
  * `frontend/src/App.tsx` da `/english-exam/:attemptId` marshruti standart `Layout` (chapdagi LMS sidebar menyusi, Boshqaruv paneli, Turnirlar va yuqoridagi 0 XP Navbar) tashqarisiga chiqarildi.
  * To'liq 100vw x 100vh ekran maydoni faqat imtihon o'tkazish uchun ajratildi.
- [x] 2-Bosqich: Rasmiy Kembrij Top-Header (56px balandlikda):
  * Chap tomonda: CD-IELTS nishoni, imtihon nomi, qaysi Passage'daligi haqida toza indikator (`Passage 1 of 3`) hamda rejim nishoni (`🛑 Strict Exam` / `💡 Practice`).
  * O'rtada: Tiniq va xalaqit bermaydigan taymer (`⏱ 58:45 remaining`), oxirgi 5 daqiqada qizil rangda miltillovchi vizual ogohlantirish.
  * O'ng tomonda:
    - Matn shriftini kattalashtirish vositasi: `Standard` (15px) va `Large` (18px) o'rtasida 1-klikli almashtirish.
    - Highlighter asboblari: `[ 🖍️ Highlight ]` va bo'yoqlarni tozalash `[ Clear ]`.
    - Review nishonchasi: `[ 🚩 Review ]` holati.
    - Listening audio uchun minimalist ovoz sozlagichi (`Volume slider`) va mute boshqaruvi.
    - To'liq ekran (Fullscreen) tugmasi.
- [x] 3-Bosqich: 50/50 Split-Screen Arxitekturasi:
  * Chap Panel (Reading Passage): Mustaqil vertikal skroll, Georgia / serif tipografiyasi, paragraflar boshida Cambridge uslubidagi `[ A ]`, `[ B ]`, `[ C ]` drop cap nishonlari.
  * Matn tanlanganda avtomatik kichik floating popover paydo bo'lib, tanlangan matnni bir bosishda `[ 🖍 Highlight ]` qilish imkoniyati.
  * O'ng Panel (Savollar maydoni): Mustaqil skroll, katta va aniq `Question 1` sarlavhasi, kursiv yo'riqnoma (`Choose the correct letter, A, B, C or D`), Kembrij radio kartalari (`TRUE`, `FALSE`, `NOT GIVEN` va variantlar) tanlanganda zangori/ko'k fon va hoshiya bilan ajralib turishi.
  * Practice Mode uchun `[ 💡 AI Dalilli Tushuntirish (DeepSeek-R1 Evidence) ]` tugmasi, Strict Exam rejimida esa AI tugmasi mutlaqo ko'rinmaydi.
  * Mobile Responsive: Kichik ekranlarda (<1024px) yuqori qismda `[ 📖 Reading Passage ]` va `[ ❓ Questions (Q1/40) ]` tablari orqali 1-bosishda silliq almashish.
- [x] 4-Bosqich: Kembrij Savollar Palitrasi (Question Palette Footer):
  * Ekran tubida qat'iy yopishgan (fixed bottom bar) to'liq kenglikdagi panel.
  * 1 dan 40 gacha barcha savol katakchalari: Javob berilmagan (yengil hoshiya), javob berilgan (to'lgan fon va indikator), belgilangan (sariq bayroqcha bilan) va joriy ochiq savol (qalin ko'k ramka).
  * O'ng tomonda navigatsiya tugmalari: `[ 🚩 Review ]`, `[ ← Back ]`, `[ Next → ]` va `[ Finish Test / Yakunlash ]`.
  * Yakunlash modali: "Siz 40 ta savoldan X tasiga javob berdingiz. Y ta savol javobsiz qoldi. Rostdan ham testni yakunlaysizmi?" ko'rinishidagi batafsil tasdiqlash darchasi.
- [x] 5-Bosqich: QA, CI va VPS Deploy:
  * `npm run lint`: 0 ta xatolik, `npm run build`: 1.07s ichida muvaffaqiyatli yig'ildi.
  * Backend testlari (`pytest tests/test_english_exam_evidence_converter.py -v`): 13/13 test 100% PASS.
  * GitHub PR #105 barcha CI tekshiruvlaridan muvaffaqiyatli o'tib, `main` ga squash-merge qilindi.
  * VPS (`169.58.58.229`) ga uzilishsiz deploy qilindi. `bestway` loyihasiga mutlaqo tegilmadi va uning xizmatlari uzluksiz ishlamoqda.
  * Jonli tekshiruv: `curl.exe -fsS https://grandec.uz/healthz/` ➔ `{"status": "ok", "db": true, "version": "1.33.0"}` (HTTP 200 OK).

### 2.34. Rasmiy Versiya v1.30.0: To'liq Tizim Auditi, Xavfsizlik Mustahkamlanishi, AI Vision OCR Anti-Fraud Dvigateli va Barqarorlashtirish (/audit)
- [x] 1-Bosqich: Fayllar Inventarizatsiyasi va Eskirgan Kodlarni Tozalash:
  * Ochiq ro'yxatdan o'tishda `role` maydoni serializers darajasida `read_only_fields` ga kiritildi va qat'iy Student sifatida cheklandi.
  * Frontend paketlar auditi (`npm audit fix`): `source-map-js` va `vite` paketlaridagi zaifliklar bartaraf etildi (0 vulnerabilities).
  * 3 tillik (UZ, RU, EN) tarjimalar to'liq tahlil qilindi: 1,684 ta kalit 100% paritetga ega (0 ta yetishmayotgan kalit).
- [x] 2-Bosqich: Chuqur Mantiqiy va Funksional Xatolarni Tuzatish:
  * Autentifikatsiya va RBAC: O'qituvchilarni faqat Admin yaratishi (`/api/v1/panel/teachers/create/`), kvotalar faqat Admin tomonidan biriktirilishi kafolatlandi.
  * Ustoz o'z kvotasi hisobidan o'quvchiga PRO/PREMIUM berganda race-condition bo'lmasligi uchun `transaction.atomic()` va `select_for_update()` tranzaksiya blokirovkasi o'rnatildi.
  * Guruhlar ochish, davomat olish va panel API larida `IsTeacherOrAdmin` va `IsPanelAdmin` ruxsatnomalari tekshirildi (oddiy studentlar uchun 403 Forbidden).
  * Onboarding Modali: `/dashboard` sahifasida modal yopilganda va saqlanganda holat `localStorage` va bazada mustahkamlandi, re-trigger xatoligi butunlay bartaraf etildi.
  * Lifecycle deklaratsiya tartibi `Login.tsx` va `TeacherFinanceDashboard.tsx` da to'g'rilandi.
  * AI Baholash: Yagona rasmiy model `deepseek/deepseek-r1-0528` saqlandi, xatoliklarni deduksiya usulida tahlil qilish va uzilishlarda avtomatik retry/fallback barqarorlashtirildi.
  * Anti-Fraud va Chek OCR: Takroriy SHA-256 xesh yoki takroriy tranzaksiya ID si bo'yicha firibgarlikni aniqlash va avtomatik ban (`is_banned=True`) mexanizmi sinovdan o'tkazildi.
  * Ingliz tili imtihonlari (IELTS/CEFR): Cambridge 50/50 split-screen, Strict anti-cheat rejimi va xom ballarni Band/CEFR ga o'tkazuvchi konvertor matematik jihatdan to'liq ishchi holatda.
- [x] 3-Bosqich: Frontend va UI/UX Auditi:
  * Mobil ergonomika: Kichik ekranlarda (<768px) sticky elementlar va sensorli tugmalarni to'sib qo'ymasligi uchun `.content` ga `pb-30` (7.5rem) xavfsiz bo'sh joy qo'shildi.
  * Oxlint va TypeScript tahlili: 0 ta xatolik, frontend assets `npm run build` orqali 2.04 soniyada yig'ildi.
- [x] 4-Bosqich: Ma'lumotlar Bazasi va ORM Optimizatsiyasi:
  * `makemigrations --check --dry-run` orqali migratsiyalar 100% to'liq va sinxron ekani tasdiqlandi (`No changes detected`).
  * `telegram_chat_id`, `transaction_id`, `receipt_hash`, `role` maydonlarining indekslanishi va unikal cheklovlari tekshirildi.
- [x] 5-Bosqich: Zero-Error QA Darvozasi va GitHub CI:
  * `python -m ruff check --fix .` va `python -m ruff format .` (0 ogohlantirish, 0 xatolik).
  * Regressiya va xususiyat testlari: `pytest` 54/54 test 100% PASS.
  * GitHub PR #104 ochildi va barcha CI tekshiruvlari (CodeQL, security, automerge, test) yashil o'tgach, `main` ga squash-merge qilindi.
- [x] 6-Bosqich: Jonli VPS Deploy va Healthcheck (Zero-Downtime):
  * `bestway` ekotizimi mutlaqo mustaqil va daxlsiz saqlanib, birorta fayli yoki konteyneriga tegilmadi.
  * VPS'dagi `grandec` (lms) xizmatlari yangilandi va qayta ishga tushirildi.
  * Jonli tekshiruv: `curl.exe -fsS https://grandec.uz/healthz/` ➔ `{"status": "ok", "db": true, "version": "1.30.0"}` (HTTP 200 OK).

### 2.33. Rasmiy Versiya v1.29.0: Telegram Bot & Veb-Platforma 100% Pariteti, Yagona Akkaunt (Unified User), Qat'iy Kvota Nazorati (Free 1-Esse Limiti) va Ustozlar CRM (/davomat, /tolovlar, Chek Tasdiqlash)
- [x] Akkauntlarni Bog'lash va Yagona Identifikatsiya (Unified User):
  * `User.telegram_id` va `User.telegram_username` (migratsiya `0017_user_telegram_username`) PostgreSQL User bazasiga qat'iy bog'landi.
  * Saytda yoki botda `/start link_<token>` orqali 1-klikli bog'lanish va sinxronizatsiya.
  * Muvaffaqiyatli bog'langanda to'liq profil, rol, tarif va sinxronlashgan kvotalar bilan tasdiqlash.
- [x] Sayt Bilan Bir Xil Kvota va Cheklov Nazorati (Quota Enforcement):
  * `apps/subscriptions/services.py` dagi `QuotaService`:
    - Bepul foydalanuvchi uchun kunlik qat'iy 1 ta esse limiti. Bugun foydalanilgan bo'lsa, tekshirish bloklanadi va maxsus ogohlantirish beriladi:
      "⚠️ Kvotangiz tugadi! Siz bugungi 1 ta bepul esse tekshirish imkoniyatingizdan foydalandingiz. Cheklovlarsiz ishlash uchun 5 000 so'mlik Starter yoki PRO tarifiga o'ting!"
    - Tugmalar: `[ ⚡ Starter (5 000 so'm) ]`, `[ 🔥 PRO tarifiga o'tish ]`, `[ 🌐 Saytga o'tish ]`.
    - Starter foydalanuvchilar (3 ta esse / 5 ta test) va PRO/PREMIUM foydalanuvchilar to'siqsiz xizmat ko'rsatilishi.
- [x] Botda Ustozlar CRM (Davomat va To'lovlar Nazorati):
  * `/davomat` komandasi:
    - Guruhdagi o'quvchilar ro'yxati 1 soniyada bosiladigan interaktiv `🟢 Keldi` / `🔴 Kelmadi` inline tugmalari bilan chiqariladi.
    - `[ 💾 Saqlash ]` bosilganda bazadagi `AttendanceSession` va `AttendanceRecord` ga yoziladi hamda darsga kelmagan o'quvchilarning ota-onalariga (`parent_telegram_id`) avtomatik Telegram bildirishnomasi jo'natiladi.
  * `/tolovlar` komandasi:
    - Guruh bo'yicha moliyaviy xulosa: Jami o'quvchilar, To'laganlar (summasi bilan), Qarzdorlar (summasi bilan).
    - `[ 📢 Qarzdorlarga eslatma yuborish ]` 1-klik tugmasi orqali to'lov muddati kelgan barcha o'quvchilarga va ularning ota-onalariga xushmuomala eslatma yuborish.
  * To'lov Cheklarini Bot Orqali Tasdiqlash:
    - O'quvchi botga to'lov cheki yuborganda Vision OCR orqali summa va tranzaksiya ID o'qiladi.
    - Ustozning botiga tasdiqlash xabari keladi: "📥 {Ism} {Summa} so'mlik chek yukladi. Tasdiqlaysizmi?" `[ ✅ Tasdiqlash ]` | `[ ❌ Rad etish ]`.
    - Ustoz tasdiqlashi bilan o'quvchining to'lov muddati avtomatik 30 kunga uzaytiriladi va o'quvchiga tasdiq xabari yetkaziladi.
- [x] Sifat Nazorati va QA Gate (100% PASS):
  * `pytest tests/test_bot_unified_quota_crm.py`: 12/12 test 100% muvaffaqiyatli o'tdi.
  * `ruff check apps/ tests/ config/`: 0 xatolik.
  * Frontend: `npm run build` 2.88 soniyada 0 xato bilan yig'ildi.
- [x] Strict Isolation & Zero-Downtime VPS Sync:
  * `bestway` mustaqil ekotizimi mutlaqo daxlsiz saqlanadi.
  * VPS deploy faqat `grandec` (lms) konteynerlariga (`web`, `bot`, `celery-worker`, `nginx`) yo'naltiriladi va `curl.exe -fsS https://grandec.uz/healthz/` (HTTP 200 OK) orqali tekshiriladi.

### 2.32. Rasmiy Versiya v1.27.0: Ingliz Tili Imtihonlari (IELTS & CEFR Multi-level), Cambridge Split-Screen UI, Strict vs Practice Rejimlari, DeepSeek R1 Evidence-Based AI Feedback va Ball Konvertori
- [x] Ikki Xil Ishlash Formati (Strict Exam Mode vs Practice Mode):
  * Test boshlanishidan oldin rejim tanlash modali: [ 🛑 Strict Exam Mode ] va [ 💡 Practice / Study Mode ].
  * Strict Exam Mode: Fullscreen Enforcement (to'liq ekran), Tab/Window switch detection (window.onblur / visibilitychange) bilan 3 ta ogohlantirishdan keyin testni avtomatik yakunlash, nusxa olish (Ctrl+C, Ctrl+V) va kontekst menyuni bloklash, bir martalik Listening audio lock va server bilan sinxron taymer.
  * Practice Mode: Cheklovlarsiz erkin format, audioni qayta eshitish, savollar o'rtasida erkin harakatlanish va har bir savol tagida [ 💡 AI Tushuntirish ] tugmasi.
- [x] Kembrij 50/50 Split-Screen Dizayni (frontend/src/pages/tests/EnglishExamInterface.tsx):
  * Chap tomonda Reading matnlari (Passage tablari), o'ng tomonda savollar palitrasi.
  * Interaktiv sariq matn bo'yagich (Text Highlighter tool: <mark> elementi bilan ajratish).
  * Single choice, Multiple choice, Fill-in-the-blanks, Matching va Written savol turlari.
- [x] Evidence-Based AI Feedback Dvigateli (`deepseek/deepseek-r1-0528`):
  * `apps/tests/evidence_feedback.py`:
    - Reading/Listening Evidence Extraction: Direct Quote (matndagi aniq jumla), Why Wrong (o'quvchi nega xato qilgani va chalg'ituvchi tahlili), Synonym Matching (savol va matn sinonimlari tahlili).
    - Multi-level Writing BMB: 4 ta mezon (Task Achievement, Coherence, Lexical Resource, Grammar), 75 ballik shkala, C1 Word Upgrades (B1/B2 so'zlarni C1 darajadagi leksikaga almashtirish).
    - IELTS Writing: 4 ta mezon (TR, CC, LR, GRA), deduktiv baholash (Band 9.0 dan pasayish), Band 8.0+ Model Paragraph qayta yozilishi.
- [x] Ball Konvertori va Raqamli Sertifikat:
  * `apps/tests/score_converter.py` & `apps/tests/services/score_converter.py`:
    - IELTS Band (1.0-9.0) va CEFR Multi-level (A2, B1, B2, C1) shkalalariga avtomatik o'tkazish.
    - Kembrij yarim ballik yaxlitlash qoidasi (.25 -> .5, .75 -> 1.0).
    - Raqamli sertifikat kartasi API (`GET /api/tests/attempts/<id>/certificate-card/`).
- [x] 3 Tildagi Lokalizatsiya va API Integratsiyasi:
  * `frontend/src/i18n/translations.json` (UZ, RU, EN) yangi kalitlar bilan to'ldirildi.
  * `frontend/src/pages/TestDetail.tsx` da rejim tanlash modali ulandi va `/english-exam/:attemptId` yo'nalishiga o'tish amalga oshirildi.
- [x] Sifat Nazorati (QA Gate 100% PASS):
  * `pytest tests/test_english_exam_evidence_converter.py`: 13/13 test 100% muvaffaqiyatli o'tdi.
  * `ruff check apps/ tests/ config/`: 0 xatolik.
  * Frontend: `npm run build` 2.25 soniyada 0 xato bilan yig'ildi. `oxlint` 0 xato.
- [x] Strict Isolation & Zero-Downtime VPS Deploy:
  * `bestway` mustaqil loyihasi mutlaqo daxlsiz saqlanadi.
  * Contabo VPS (`169.58.58.229`) da yangilanishlar bajariladi va `https://grandec.uz/healthz/` (HTTP 200 OK) orqali tekshiriladi.

### 2.31. Rasmiy Versiya v1.26.0: Ustozlar CRM, Litsenziya Kvotalari, Kvitansiya OCR va AI Vocab Generator (100% Yashil CI, PR #100 va Zero-Downtime VPS Deploy)
- [x] Admin Kvotalari va Ustozlarning Litsenziya Boshqaruvi:
  * `TeacherProfile` modeli (`pro_quota_balance`, `premium_quota_balance`) yaratildi va `User` profiliga bog'landi.
  * Superadmin uchun `POST /api/v1/panel/teachers/<id>/allocate-quota/` endpointi orqali kvota taqsimlash imkoniyati taqdim etildi.
  * Ustozlar guruhida talaba yonida [ ⚡ PRO ] va [ 👑 VIP ] bir bosishli litsenziya faollashtirish tugmalari (`POST /api/v1/panel/teachers/activate-student-quota/`) joriy qilindi.
- [x] Ustozlar uchun To'liq Moliyaviy CRM va Davomat:
  * `GroupEnrollment` modelida `monthly_fee`, `billing_cycle_day`, `last_payment_date`, `next_payment_due`, `payment_status`, `parent_telegram_id`, `parent_phone` maydonlari qo'shildi.
  * `TeacherFinanceDashboard.tsx`: Tushumlar statistikasi, kutilayotgan tushum, qarzdorlar monitoringi va 1-klikli ommaviy Telegram eslatma yuborish.
  * `apps/webapi/views_crm.py`: `group_finance_summary_view`, `record_group_payment_view`, `send_group_payment_reminders_view`, `scan_receipt_view`.
- [x] Telegram Bot Avto-Eslatmalar va Ota-onalar Nazorati:
  * Celery Beat avto-vazifasi `check_group_tuition_due_dates_task`: To'lovga 2 kun qolganda ogohlantirish, to'lov kunida eslatma va muddat o'tganda muloyim qarz xabarnomasi.
  * Ota-onalar "Shaffof Nazorat" tizimi: `parent_telegram_id` ga avtomatik to'lov eslatmalari va davomat bildirishnomalari yetkazilishi.
  * `/finance` buyrug'i: Ustozlar uchun Telegram bot ichida guruhlar bo'yicha moliyaviy hisobot va qarzdorlarga eslatma yuborish.
- [x] Click / Payme Kvitansiya OCR Skaneri:
  * `apps/payments/receipt_scanner.py`: Click va Payme to'lov cheklaridan summa, sana va tranzaksiya ID sini avtomatik ajratib oluvchi Vision OCR va aqlli Regex parser.
  * Botda yuborilgan to'lov kvitansiyalari avtomatik tahlil qilinib, to'lov muddatini 30 kunga surish va ustozga tasdiqlash uchun xabar jo'natish integratsiyasi.
- [x] AI Lug'at (Vocabulary) Generatori va Interval Takrorlash (Spaced Repetition):
  * `apps/vocabulary/services/vocab_generator.py`: 50-60 ta so'zdan 4 formatli mashqlar (Multiple Choice, Spelling/Imlo, Eng ➔ Uzb, Uzb ➔ Eng) generatsiya qilish.
  * `VocabularyPack` va `StudentWordMistake` modellari, guruh darslariga biriktirish imkoniyati.
  * Ebbinghaus unutish egri chizig'i bo'yicha Telegram `/vocab` interaktiv viktorinasi (Quiz Poll) va 3 marta ketma-ket to'g'ri topish streak'i orqali so'zni yod olindi deb belgilash.
- [x] Frontend UI/UX:
  * `TeacherFinanceDashboard.tsx`, `TeacherVocabGenerator.tsx` yaratildi va `App.tsx` ga yo'naltirildi.
  * `Groups.tsx` da kvota berish tugmalari hamda CRM / Lug'at generatoriga to'g'ridan-to'g'ri havolalar joylashtirildi.
  * `npm run build` frontendda 4.31s da 0 xatolik bilan muvaffaqiyatli yig'ildi.
- [x] Sifat Nazorati va CI/CD (QA Gate 100% PASS):
  * `tests/test_crm_quota_vocab.py` va barcha regressiya testlari 100% muvaffaqiyatli o'tdi.
  * GitHub PR #100 ochildi va barcha tekshiruvlar (CodeQL, Analyze actions, Analyze js/ts, Analyze python, automerge, security pip-audit, test 1190+ test) 100% Yashil (Green CI) bo'ldi.
  * PR #100 `main` filialiga squash-merge qilindi va rasmiy **`v1.26.0`** relizi yaratildi.
- [x] Strict Isolation & Zero-Downtime VPS Deploy:
  * **Strict Isolation Rule:** `bestway` (bestwayec.uz) loyihasi barcha konteynerlari va ma'lumotlar bazasi mutlaqo daxlsiz saqlandi, 200 OK.
  * Contabo VPS (`169.58.58.229`) da `grandec` konteynerlari yangilandi, migratsiyalar bajarildi.
  * Jonli salomatlik tekshiruvi: `curl.exe -fsS https://grandec.uz/healthz/` (HTTP 200 OK, `db: true`), `https://grandec.uz/` (HTTP 200 OK).

### 2.30. Rasmiy Versiya v1.24.0: 100% Yashil CI (1219/1219 Test PASS), PR #99 Merge va Zero-Downtime VPS Deploy
- [x] Qat'iy Yagona Model Bog'lanishi va Deduksiya Usuli:
  * `config/settings/base.py`: Barcha baholash o'zgaruvchilari (`ESSAY_GRADER_MODEL`, `ESSAY_AI_MODEL`, `OPENROUTER_AI_MODEL`, `OPENROUTER_FALLBACK_MODELS`) qat'iy `AI_EVALUATION_MODEL = "deepseek/deepseek-r1-0528"` ga mixlandi.
  * Speaking audio oqimi `apps/speaking/services.py` orqali `fish-audio/s2.1-pro-free:free` modeliga, tahlil esa `deepseek/deepseek-r1-0528` ga ulandi.
  * Deduksiya bo'yicha baholash mexanizmi (maksimal balldan kamayib borish) to'liq tasdiqlandi.
- [x] Ochiq Ro'yxatdan O'tish RBAC Himoyasi:
  * Ro'yxatdan o'tishda `role=teacher` butunlay bekor qilinib, doimiy `student` qilib saqlanadi.
  * O'qituvchilar faqat admin tomonidan `POST /api/v1/panel/teachers/create/` orqali yaratiladi va ularga avtomatik test/esse huquqlari hamda PRO kirish beriladi.
- [x] Tariflar va UI Yangilanishi:
  * 4 talik responsiv kartochka tartibi (`grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6`) to'liq moslashtirildi.
  * Starter tarifi (5 000 so'm) UZ, RU, EN tillarida integratsiya qilindi.
- [x] To'liq Sifat Nazorati (QA Gate 100% PASS):
  * `ruff check .` va `ruff format --check .`: 0 xatolik, 435 fayl toza formatlangan.
  * Frontend: `oxlint` (0 xato), `tsc -b && vite build` (3.73 soniyada 0 xato bilan yig'ildi).
  * Backend: Mahalliy barcha 1219 ta test 100% muvaffaqiyatli o'tdi (1219 passed, 0 failed, 80 subtests passed).
- [x] GitHub Actions CI & PR #99:
  * Branch `feat/starter-tier-and-platform-stabilization` ochildi va push qilindi.
  * PR #99 ochildi va barcha 7 ta GitHub Actions tekshiruvlari (CodeQL, Analyze actions, Analyze js/ts, Analyze python, automerge, security, test) 100% Yashil (Green CI) natija bilan o'tdi.
  * PR #99 squash merge qilindi va yangi rasmiy `v1.24.0` relizi chop etildi.
- [x] Xavfsiz Zero-Downtime VPS Deploy:
  * **Strict Isolation Rule:** `bestway` (bestwayec.uz) loyihasi barcha konteynerlari va ma'lumotlar bazasi mutlaqo daxlsiz saqlandi, 200 OK.
  * `grandec.uz` VPS da konteynerlar (`web`, `nginx`, `celery`, `bot`) yangilandi.
  * Ommaviy tekshiruv: `curl -fsS https://grandec.uz/healthz/` (HTTP 200 OK), `https://grandec.uz/` (HTTP/2 200), `http://127.0.0.1:3005/` (HTTP 200 OK).


### 2.23. Dual-Track Dynamic Hero & Demo, Features Switcher va Onboarding Integratsiyasi (Landing 2.0)
- [x] Dual-Track Fan Tanlash Pill Switcheri (Hero & Navbar):
  * Bosh sahifa (Landing) yuqori qismida zamonaviy pill switcher: [ 🇺🇿 Ona tili va Adabiyot ] va [ 🇬🇧 English (IELTS & Multi-level) ].
  * Tanlov o'zgarganda Framer Motion animatsiyasi bilan sarlavhalar, nishonlar va interaktiv kartochkalar o'sha zahoti yangilanadi.
  * Tanlov localStorage.setItem('landing_subject', ...) va lms_subject ga saqlanadi hamda global subject-changed event tarqatadi.
- [x] Dinamik Hero Interaktiv Demo Vidjeti:
  * 🇺🇿 Ona tili rejimi:
    - ✍️ AI Esse (12 Mezon): Alisher Navoiy essesi, 54.5/60 (A daraja), 12 ta BMB rasmiy mezoni interaktiv bosiladigan ballar va izohlar bilan.
    - 📚 Fast CBT Test: Navoiy ijodiga oid test savoli, javob variantlari, bir zumda tahlil va konfetti animatsiyasi.
  * 🇬🇧 Ingliz tili rejimi:
    - ✍️ IELTS Writing AI: AI Task 2 essesi, Band 7.5, 4 ta IELTS mezonlari (TR, CC, LR, GRA) va interaktiv tahlil.
    - 🎙 AI Speaking: Part 2 Cue Card, Band 7.5, jonli ovoz to'lqini (waveform), Play/Pause simulyatsiyasi, matn ta'kidlanishi va batafsil tahlil.
    - 🎧 CBT Reading & Listening: Kembrij formati test savoli, tezkor tahlil va konfetti animatsiyasi.
- [x] Dinamik Imkoniyatlar (Features) Bo'limi:
  * Tanlangan fanga qarab 'Features' bo'limidagi barcha kartochkalar mos ravishda Ona tili yoki IELTS/Multi-level xususiyatlariga o'zgaradi.
- [x] OnboardingModal va Ro'yxatdan O'tish Integratsiyasi:
  * 'Bepul boshlash' bosilganda OnboardingModal Landingda tanlangan fanni avtomatik o'qib oladi va foydalanuvchiga to'g'ri fanni ko'rsatadi.
- [x] Sifat Nazorati (QA Gate):
  * Frontend: oxlint 0 xato, 	sc -b && vite build 0 xato bilan 3.42 soniyada muvaffaqiyatli yig'ildi.
  * Backend: 
uff check apps/ 0 xato, pytest tests/test_spa_contract.py 20/20 test 100% PASS.

### 2.24. Qat'iy 2 Bosqichli Tanlov Tizimi (Hierarchical Subject & Exam Selector) va 4 Yo'nalishli Dinamik Hero (Landing 2.1)
- [x] 2 Bosqichli Hierarxik Tanlov Tizimi (Hero & Navbar):
  * 1-daraja (Asosiy fan): [ 🇺🇿 Ona tili va Adabiyot ] va [ 🇬🇧 English (Ingliz tili) ].
  * 2-daraja (Imtihon yo'nalishi):
    - Ingliz tili tanlanganda: [ 🎓 IELTS (Academic & General) ] va [ 🎯 CEFR Multi-level (B2 / C1) ].
    - Ona tili tanlanganda: [ 🎓 Milliy sertifikat (BMB) ] va [ 👨‍🏫 Attestatsiya 2026 ].
  * Framer Motion animatsiyalari bilan silliq almashinuv, tanlov localStorage.setItem('grandec_selected_track', ...) ga yoziladi va Onboarding modali bilan to'liq sinxronlashadi.
- [x] 4 Yo'nalish Uchun Alohida Dinamik Hero Matnlari va Ishonch Nishonlari:
  * IELTS: 🎯 IELTS Academic & General (Band 1.0–9.0), 15 soniyada Band Score, 4 ta rasmiy IELTS mezoni, Real-vaqt AI Speaking tahlili.
  * Multi-level: 🎯 Davlat CEFR Multi-level imtihoni (B2 / C1 darajasi), B2/C1 ball kafolati, Rasmiy DTM/BMB formati, Interaktiv CBT simulyator.
  * Milliy sertifikat: ⭐️ BMB Davlat standarti — Ona tili va adabiyot (2026), 15s AI Esse tahlili, 12 ta rasmiy BMB mezoni, Real-vaqt 1v1 Arena.
  * Attestatsiya 2026: 👨‍🏫 O'qituvchilar Attestatsiyasi (70% ustama), 50 talik to'liq format, 70% ustama kafolati, Bo'limlar bo'yicha tahlil.
- [x] 4 Yo'nalish Uchun Alohida Interaktiv Hero Live Demo Vidjeti:
  * IELTS: Writing Task 2 (Band 7.5, 4 ta TR/CC/LR/GRA mezonlari), AI Speaking (Part 2 Cue Card, Band 7.5, ovoz to'lqini simulyatori), Cambridge CBT Reading.
  * Multi-level: Formal proposal (184 so'z, C1, 4 ta CEFR mezonlari), DTM/BMB 35 talik Reading CBT.
  * Milliy sertifikat: Navoiy essesi (54.5/60, A daraja, 12 BMB mezoni), Navoiy Fast CBT Test.
  * Attestatsiya 2026: Pedagogik mahorat savoli (formativ baholash, konfetti), 50 talik Toifa Diagnostikasi (46/50 ball, 92%, Oliy toifa 70% ustama).
- [x] 4 Yo'nalish Uchun Alohida Dinamik Imkoniyatlar (Features) Bloki:
  * Har bir imtihon turi uchun 3 tadan ixtisoslashgan karta (IELTS Writing + Speaking + CBT; Multi-level Writing + 35 talik test + Lug'at Arenasi; Milliy sertifikat Esse + Test + 1v1 Arena; Attestatsiya 50 talik test + Metodik keyslar + Toifa/Ustama monitoringi).
- [x] Sifat Nazorati (QA Gate):
  * Frontend: oxlint 0 xato, 	sc -b && vite build 0 xato bilan 2.77 soniyada muvaffaqiyatli yig'ildi.
  * Backend: 
uff check apps/ 0 xato, pytest tests/test_spa_contract.py 20/20 test 100% PASS.

### 2.29. Qat'iy Yagona Baholovchi Model (deepseek/deepseek-r1-0528), Audio Stream (fish-audio/s2.1-pro-free:free) va Deduksiya Usuli
- [x] Qat'iy Yagona Baholovchi Model — `deepseek/deepseek-r1-0528`:
  * `config/settings/base.py` va `apps/essays/services.py` da barcha baholash modellari faqat `deepseek/deepseek-r1-0528` ga qat'iy bog'landi. Arzon yoki sun'iy cheklovchi modellar chiqarib tashlandi.
  * 🇺🇿 Ona tili va Adabiyot (Milliy sertifikat va Attestatsiya 2026): BMB 12 ta rasmiy mezonlari asosida to'liq tahlil.
  * 🇬🇧 Ingliz tili IELTS Writing (Task 1 va Task 2): 4 ta rasmiy mezon (TR, CC, LR, GRA) bo'yicha Band 1.0–9.0 tahlili.
  * 🎙 IELTS Speaking tahlili: talabaning audio nutqi matnga aylantirilgach, leksika, grammatika, ravonlik va talaffuzni baholash.
- [x] Deduksiya Usuli Bo'yicha Ball Qo'yish Mantig'i:
  * Baholash har doim maksimal balldan (Ona tilida 20.0, IELTS'da 9.0) boshlanadi.
  * Har bir aniqlangan xato (imlo, punktuatsiya, mantiqiy uzilish, grammatik xatolik) uchun aniq mezon bo'yicha ball ayirib boriladi.
  * Har bir ayirilgan ballning sababi va matndagi o'rni talabaga ko'rsatiladi ("errors" va "reason").
- [x] Audio Stream Modeli — `fish-audio/s2.1-pro-free:free`:
  * `apps/speaking/services.py`: Audio oqimi va nutqni matnga o'girish uchun `fish-audio/s2.1-pro-free:free` modeli OpenRouter orqali ulandi.
  * Talabaning audio javobi audio model orqali qayta ishlanib, yakuniy baholash uchun `deepseek/deepseek-r1-0528` ga yuboriladi.
- [x] Ochiq Ro'yxatdan O'tish Xavfsizligi:
  * `RegisterModal.tsx` va `Register.tsx` da "O'qituvchiman" roli yo'q, hamma yangi registratsiyalar faqat `student` rolida saqlanadi.
  * O'qituvchilarni faqat Admin yaratishi mumkin (`POST /api/v1/panel/teachers/create/`).
- [x] Server Kiberxavfsizlik Auditi:
  * **Strict Isolation Rule:** `bestway` (bestwayec.uz) daxlsiz saqlandi, unga teginilmadi, 200 OK.
  * Serverda 0 ta begona miner/konteyner/port aniqlandi.
- [x] QA Gate & VPS Deploy:
  * `pytest tests/test_teacher_auth_deepseek.py`: 11/11 test 100% PASS.
  * `npm run lint` & `npm run build`: 0 xato bilan yig'ildi.
  * VPS deploy muvaffaqiyatli yakunlandi, `https://grandec.uz/healthz/` 200 OK (`version 1.20.0`), `https://grandec.uz/` 200 OK.

### 2.28. Server Kiberxavfsizlik Auditi, Ochiq Ro'yxatdan O'tish RBAC Himoyasi, DeepSeek AI Esse Grader va 4 Talik Tariflar Tizimi
- [x] Server Kiberxavfsizlik Auditi (Contabo VPS 169.58.58.229):
  * **Strict Isolation Rule:** `bestway` (bestwayec.uz) loyihasi barcha konteynerlari (`education-web-prod`, `education-backend-prod`, `education-postgres-prod`, `education-redis-prod`), ma'lumotlar bazasi va portlari (`127.0.0.1:3005`) daxlsiz saqlandi, 0 ta to'xtalish, 200 OK.
  * Server jarayonlari, portlar (`ss -tulpn`) va cronlar tekshirildi: 0 ta begona miner, botnet yoki orqa eshik aniqlandi.
- [x] Ochiq Ro'yxatdan O'tishdagi Xavfsizlik Teshigini Yopish:
  * Frontend: `Register.tsx` va `AuthModal.tsx` dagi "Platformadagi rolingiz" ("O'quvchiman" / "O'qituvchiman") tanlovi to'liq olib tashlandi.
  * Backend: `RegisterSerializer` da rol qat'iy `User.Role.STUDENT` ga majburlab mixlandi (mijoz yuborgan har qanday 'role' qiymati e'tiborsiz qoldiriladi).
  * Administrator boshqaruvi: Yangi o'qituvchilarni yaratish uchun maxsus admin-only endpoint yaratildi: `POST /api/v1/panel/teachers/create/` va `POST /api/v1/admin/teachers/create/` (`IsPanelAdmin` ruxsatnomasi bilan).
- [x] DeepSeek AI Esse Baholash Tizimi Integratsiyasi:
  * `config/settings/base.py`: `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL` va `ESSAY_GRADER_MODEL` integratsiyasi o'rnatildi.
  * `apps/essays/deepseek_grader.py` va `apps/essays/services.py`:
    - Rasmiy 12 mezonli BMB Ona tili esselarini (`grade_bmb_essay_deepseek`) DeepSeek orqali baholash.
    - Rasmiy 4 mezonli Cambridge IELTS esselarini (`grade_ielts_essay_deepseek`) Task Response, Coherence & Cohesion, Lexical Resource, Grammatical Range bo'yicha Band 1.0–9.0 baholash.
    - Avtomatik model zanjiri va xatoliklarda muammosiz fallback.
- [x] 4 Talik Zamonaviy Tariflar Matritsasi:
  * Bepul (0 so'm), Starter (5 000 so'm/test to'plami), PRO (49 000 so'm/oy), PREMIUM (89 000 so'm/oy).
  * Frontend UI (`Landing.tsx`, `Subscribe.tsx`, `Plans.tsx`) 4 ta responsiv kartochka formatiga yangilandi.
  * Tarjimalar bazasi `translations.json` ga barcha `plan_starter_*` kalitlari UZ, RU, EN tillarida qo'shildi.
- [x] Sifat Nazorati (QA Gate 100% PASS):
  * Unit testlar: `tests/test_teacher_auth_deepseek.py` 9/9 test 100% PASS (ro'yxatdan o'tish himoyasi, admin o'qituvchi yaratishi, jonli DeepSeek BMB va IELTS baholash).
  * Frontend: `oxlint` 0 xato, `tsc -b && vite build` 0 xato bilan 3.07 soniyada muvaffaqiyatli yig'ildi.
  * Backend: `python -m ruff check apps/ tests/` 0 xato.
  * Deploy: Contabo VPS (`169.58.58.229`) ga muvaffaqiyatli sync qilindi, `https://grandec.uz/healthz/` va `https://grandec.uz/` 200 OK qaytardi, `bestway` daxlsiz saqlandi (200 OK).

### 2.27. To'liq Tizim Auditi (/audit), Xavfsizlik & RBAC Himoyasi, Aktivlar Tozalanishi va Zero-Downtime Deploy
- [x] 1-bosqich: Fayllar va bog'liqliklar auditi (apps/, frontend/src/, config/):
  * Barcha 20 ta Django ilovasi, 46 ta React sahifasi va 24 ta komponent to'liq tahlil qilindi.
  * O'lik aktivlar (`frontend/src/assets/hero.png`, `react.svg`, `vite.svg`) aniqlandi.
  * Ishlatilmayotgan og'ir kutubxonalar (`three`, `@react-three/fiber`, `@react-three/drei`, `@types/three`, `gsap`, `motion`) aniqlandi.
- [x] 2-bosqich: Ortiqcha va eskirgan kodlarni xavfsiz tozalash:
  * Ishlatilmayotgan frontend aktivlari o'chirildi (`hero.png`, `react.svg`, `vite.svg`).
  * `frontend/package.json` dan foydalanilmayotgan paketlar tozalandi, bundle vaqtida 0 xato bilan yig'ildi.
  * `apps/certificates/views.py` dagi ulanmagan va xatoga moyil `certificate_web_download_view` olib tashlandi.
- [x] 3-bosqich: Xavfsizlik va Mantiqiy Buglarni Tuzatish (RBAC & Error Handling):
  * `apps/organizations/views.py`: `monthly_report_pdf_view` dagi mantiqiy xato tuzatildi — begona ustozlar boshqa ustozning guruh hisoboti va talabalarini yuklay olmaydi (faqat guruh ustozi yoki admin/staff yuklay oladi).
  * `apps/organizations/views.py`: B2B Enterprise boshqaruv endpointlari (`enterprise_dashboard_view`, `enterprise_bulk_import_view`, `enterprise_report_export_view`, `branding_update_view`) student rolidan 403 Forbidden bilan qat'iy himoyalandi.
  * `apps/speaking/views.py`: `SpeakingSubmissionDetailView` dagi RBAC mustahkamlandi — ustoz faqat o'ziga biriktirilgan guruhdagi o'quvchilarning speaking yozuvlarini eshita oladi.
  * `apps/essays/views.py`: `_safe_render_partial` xavfsiz JSON fallback mexanizmi joriy etildi — shablon mavjud bo'lmaganda 500 xato o'rniga toza JSON qaytariladi.
- [x] 4-bosqich: UI/UX, Kontrast va Mobil Moslashuvchanlikni Silliqlash:
  * `SpeakingPractice.tsx` va `SpeakingTopics.tsx`: Light rejimda qorong'i fonda qora matn ko'rinmay qolish muammosi `var(--card)` va moslashtirilgan nishonlar yordamida to'liq bartaraf etildi.
  * `Groups.tsx`: Brending modali fonidagi qora `#0f172a` qatlami `var(--card)` va `var(--border)` ga almashtirildi (Light/Dark mosligi).
  * `Register.tsx` va `AuthModal.tsx`: O'rtadagi ajratuvchi chiziq matni foni `var(--card)` ga moslashtirildi.
  * `frontend/src/index.css` & `Tma.css`: `.content` va mobil `.single-q-actions` ga `env(safe-area-inset-bottom, 0px)` qo'shildi, mobil ekranlardagi pastki Home-bar tugmalarni to'sib qo'ymaydi.
  * `frontend/src/lib/testing.ts`: Test topshirishda qoralamani saqlash `localStorage` ga o'tkazildi (mobil tab yopilganda yozma javoblar yo'qolmaydi).
- [x] 5-bosqich: Sifat Nazorati (QA Gate 100% PASS):
  * `python -m ruff check apps/`: 0 xato, barcha tekshiruvlardan o'tdi.
  * `pytest`: 1196 ta backend testi 100% PASS, audit xavfsizlik testlari (`tests/test_audit_fixes.py`) 10/10 PASS.
  * `npm run lint`: oxlint 0 xato.
  * `npm run build`: tsc va vite build 2.62 soniyada 0 xato bilan yig'ildi.

### 2.25. To'liq 3 Tilli Tarjimalar Bazasini To'ldirish va Xavfsiz Fallback Tizimi (Landing i18n Fix)
- [x] Translations.json Fayliga Barcha Kalitlarni Qo'shish:
  * Navbar kalitlari (
av_comparison, 
av_pricing, 
av_faq) UZ, RU, EN tillarida kiritildi.
  * FAQ bloki kalitlari (aq_eyebrow, aq_title_1, aq_title_2, aq_q1..aq_q5, aq_a1..aq_a5) 3 tilda to'liq kiritildi.
  * Tariflar va rejalar kalitlari (pricing_*, plan_free_*, plan_pro_*, plan_master_*) 3 tilda to'liq kiritildi.
  * Taqqoslash jadvali kalitlari (cmp_*) 3 tilda to'liq kiritildi.
  * Qo'shimcha Landing kalitlari (eature_card_tests_*, oot_*, stats_*, cta_banner_*, essay, 	est) 3 tilda to'liq kiritildi.
  * Jami Landing sahifasidagi 105 ta kalit UZ, RU va EN tillarida 100% to'liq qamrab olindi (0 ta yetishmayotgan kalit).
- [x] Xavfsiz Tarjima Fallback Tizimi (LangContext.tsx):
  * 	ranslate(key, lang, fallback?) va 	(key, fallback?) funksiyalariga KNOWN_SAFE_FALLBACKS hamda ormatRawKeyFallback himoyasi o'rnatildi.
  * Agar kalit bazada topilmasa yoki bo'sh bo'lsa, xom texnik kalit emas, chiroyli formatlangan so'z yoki fallback matni qaytariladi.
- [x] Sifat Nazorati (QA Gate):
  * Frontend: oxlint 0 xato, 	sc -b && vite build 0 xato bilan yig'ildi (Landing-CsX73DzK.js, LangContext-BgdU5dXl.js).
  * Backend: 
uff check apps/ 0 xato, pytest tests/test_spa_contract.py 20/20 test 100% PASS.

---

---

---

---

## 2. Bajarildi

### 2.1. Obuna Narxlari va To'lov Tizimi (`frontend/` & `apps/payments/`)
- [x] `frontend/src/pages/Subscribe.tsx`:
  - `PLAN_PRICES` konstanta o'rnatildi: `starter: 15000, pro: 49000, premium: 60000`.
  - Kartaga o'tkazish to'lov modalida PRO summasi qat'iy 49 000 so'm qilib belgilandi.
- [x] `frontend/src/pages/Plans.tsx`:
  - PRO oylik tarifi narxi 49 000 so'm qilib belgilandi.
- [x] `frontend/src/i18n/translations.json`:
  - `"usage_sponsored"` yozuvi `"PRO (Ustoz guruhi orqali)"` (UZ), `"PRO (через группу учителя)"` (RU), `"PRO (via Teacher Group)"` (EN) ga yangilandi.
- [x] `apps/payments/migrations/0012_fix_pro_plan_price.py`:
  - Bazadagi `SubscriptionPlan` jadvallarida PRO narxi 49 000 so'm, Starter 15 000 so'm, Premium 60 000 so'm qilib yangilandi va production bazasida muvaffaqiyatli migrate qilindi.
- [x] `apps/webapi/views_billing.py`:
  - `/api/v1/payments/card-info/` API endpointida `pro_price = 49000` UZS bo'lishi ta'minlandi.

### 2.2. Ustoz Ro'yxatdan O'tishi va Avtomatik PRO (Auto-Delegated PRO)
- [x] `apps/accounts/serializers.py` & `apps/accounts/models.py`:
  - Ro'yxatdan o'tishda `role = 'teacher'` tanlanganda xavfsiz qabul qilinadi, `can_create_test = True` va `can_create_essay_topic = True` avtomatik o'rnatiladi.
  - `User.has_pro_access` va `Profile.has_pro_access` xususiyatlari qo'shildi.
- [x] `apps/courses/group_service.py`:
  - `join_group_by_invite_code` funksiyasiga `_activate_student_pro_for_group` biriktirildi: o'quvchi taklif kodi (`#GR-XXX`) bilan guruhga qo'shilishi bilanoq, `profile.plan = 'pro'`, 365 kunlik `UserSubscription` va tasdiqlangan `TeacherSponsorship` yaratiladi.
  - `get_group_full_analytics` va `export_group_to_excel` hisobotlariga "Tarif" ustuni va `⭐ PRO (Faol)` nishoni kiritildi.
- [x] `apps/payments/entitlements.py`:
  - Guruhga biriktirilgan o'quvchi uchun `plan_name = "PRO (Ustoz guruhi orqali)"` va `is_unlimited_tests = True` server darajasida kafolatlandi.
- [x] `apps/payments/ai_quota.py`:
  - Ustoz guruhidagi talabalarga avtomatik ravishda `pro` tier (kunlik 50 ta AI kvotasi) berilishi ta'minlandi.
- [x] `apps/webapi/serializers.py`:
  - `GroupMemberSerializer` ga `has_pro`, `pro_status_label`, `tests_count` va `essays_count` maydonlari qo'shildi.

### 2.3. Frontend Ustoz va O'quvchi Interfeyslari
- [x] `frontend/src/pages/Register.tsx` & `frontend/src/components/AuthModal.tsx`:
  - Rol tanlash toggle tugmalari qo'shildi (`[ 🎓 O'quvchiman ]` va `[ 👨‍🏫 O'qituvchiman ]`).
- [x] `frontend/src/pages/TeacherDashboard.tsx`:
  - Ustoz kabinetidagi talabalar jadvalida `Tarif` (`⭐ PRO (Faol)`), `Testlar soni` va `Esselar soni` ustunlari joylashtirildi.
- [x] `frontend/src/pages/Groups.tsx`:
  - Guruh monitoringi jadvaliga `Tarif` ustuni va har bir o'quvchi uchun PRO faol nishoni qo'shildi.

### 2.4. Attestatsiya 2026 Diagnostika Testi
- [x] `seed_attestatsiya_test_2026`: 50 ta rasmiy attestatsiya savoli (Ona tili va Adabiyot) bazaga kiritildi (Test ID: 3, `#MOCK-ATTEST2026`).
- [x] `frontend/src/pages/Tests.tsx`: Toifalar filtri (Barchasi, Milliy Sertifikat, Attestatsiya, 1v1 Arena) va 1-klikli ulanish tugmasi qo'shildi.

### 2.5. Sifat, Testlash va Production Deploy
- [x] `npm run build` — Frontend TypeScript va Vite 0 xato bilan yig'ildi (3.19s).
- [x] `pytest tests/test_teacher_group_auto_pro.py` — 2 ta yangi test 100% o'tdi.
- [x] `pytest tests/test_telegram_bot_features.py` — Barcha 27 ta test 100% o'tdi.
- [x] Git commits Komiljon Roziyev (`kruziyev0@gmail.com`) muallifligida, AI belgilari va atributlarsiz `main` ga push qilindi.
- [x] VPS (`169.58.58.229`) da Docker multi-stage build orqali `web` va `bot` konteynerlari qayta yig'ildi va ishga tushirildi.
- [x] `curl -I https://grandec.uz/healthz/` -> **HTTP 200 OK** tasdiqlandi.
- [x] `curl -fsS https://grandec.uz/api/v1/payments/card-info/` -> PRO narxi 49 000 so'm ekanligi jonli serverda tasdiqlandi.

### 2.6. Esse So'zlar Chegarasi (200–500) & AI Baholash Integratsiyasi
- [x] `apps/essays/validators.py` yaratildi: `MIN_WORDS_DEFAULT = 200`, `MAX_WORDS_DEFAULT = 500`.
- [x] `apps/essays/models.py`: `EssayTopic.word_limit_min` default qiymati 200 qilib belgilandi.
- [x] `apps/essays/services.py` & `apps/essays/prompts.py`: AI esse baholash tizimi 12 mezon bo'yicha 200–500 so'z talabini hisobga oladi; 200 so'zdan kam esselar uchun xulosa ogohlantirishi beriladi.
- [x] `frontend/src/components/ExamQuestions.tsx`, `frontend/src/pages/EssayWrite.tsx`, `PanelTopics.tsx`:
  - 3 holatli jonli so'zlar hisoblagichi (Live Word Counter):
    * 0–199 so'z: Sariq/amber ogohlantirish (`⚠️ Yetarli emas: {count}/200 so'z`)
    * 200–500 so'z: Zumrad yashil (`✓ Ideal hajm: {count} so'z`)
    * 500+ so'z: Qizil ogohlantirish (`❌ Hajm oshib ketdi: {count}/500 so'z`)

### 2.7. Rasmiy BMB Diagnostika Brendingi
- [x] Saytdan barcha "Umid Shukurov" nomlari olib tashlandi.
- [x] Test nomi rasmiy: "Ona tili va Adabiyot — BMB Rasmiy Mock Test".
- [x] Mock kodi: `#MOCK-BMB-DIAGNOSTIC` (orqaga moslik uchun `#MOCK-SHUKUROV` ham saqlangan).
- [x] Esse mavzusi: "Nafaqaga chiqish yoshi chegarasi va kadrlar salohiyati (BMB Rasmiy Mock)".

### 2.8. Responsive & Adaptive CBT Imtihon Interfeysi
- [x] Mobil (< 768px):
  - O'qish matnlari akordeon rejimi (`📖 Matnni ko'rish (Qismlar bo'yicha)`) orqali ixcham ochilib-yopiladi.
  - Savollar palitrasi (1–45) gorizontal silliq skrollanadi.
  - Navigatsiya tugmalari (`[ ← Oldingi ]` va `[ Keyingi → ]`): ekranning pastiga yopishgan (sticky bottom) shaffof blur qatlam bilan qotirilgan, tagidagi kontent yopilib qolmasligi uchun bufer masofa qoldirilgan.
- [x] Desktop (>= 1024px):
  - Chap tomonda matn va lug'at, o'ng tomonda aktiv savol va variantlar qulay ikkiga bo'lingan (split-screen).
  - 180 daqiqalik taymer doimiy tepada ko'rinib turadi (`.take-test-sticky-top`).
- [x] Barcha qurilmalarda: Variantlar teginish uchun qulay (`min-height: 48px`, faol bosilish effekti).

### 2.9. Telegram Botda Ustoz-Guruh, Kurs To'lovlari (Tuition), Ota-onalar Nazorati va Davomat
- [x] Ustoz va Guruh nazorati (`apps/notifications/bot/handlers.py`):
  - Ustoz `/my_groups` yoki `[ 👥 Guruhlarim ]` orqali guruh yaratish va taklif kodini (`#GR-XXX`) olish.
  - O'quvchi botga ushbu kodni yozishi bilan avtomatik guruhga qo'shiladi va PRO tarifi ulanadi.
  - `/students` va `[ 👥 O'quvchilar va BMB ]` orqali guruh a'zolari, ishlagan testlari, esselari va rasmiy BMB darajalari (A+, A, B...) to'liq ko'rsatiladi.
- [x] Kurs to'lovlari (Tuition Billing — Bot orqali):
  - Yangi model: `StudentTuition` (`student`, `group`, `monthly_fee`, `due_date`, `status: paid/pending/overdue`, `paid_at`).
  - Ustoz guruh kartasida `[ 💳 To'lov holati ]` tugmasi orqali to'lovlarni ko'rish va 1 tugma bilan `paid` qilish.
  - Bot avtomatik eslatmalari (`send_tuition_due_alerts_task`): to'lovga 2 kun qolganda va to'lov kunida o'quvchi va ota-onaga Telegram orqali eslatma.
- [x] Ota-onalar nazorati (Smart Alerts):
  - `/parent_link <phone>` va `/parent_start <kod>` orqali ota-onani o'quvchiga ulash.
  - Test topshirilganda darhol ball, foiz va BMB darajasi yuboriladi (`send_parent_test_alert_task`).
  - Esse baholanganda AI va ustoz xulosasi yetkaziladi (`send_parent_essay_alert_task`).
  - Yakshanba 18:00 da haftalik jamlangan o'sish hisoboti yuboriladi (`send_parent_weekly_digest_task`).
- [x] Davomat (Attendance) va Uyga vazifa (Homework):
  - Dars boshida bot orqali davomat olinadi; darsga kelmagan bolaning ota-onasiga 15 daqiqada ogohlantirish xabari boradi (`send_parent_absence_alert_task`).
  - `/new_homework <vazifa>` orqali uyga vazifa berish, o'quvchilarga Telegram eslatma yuborish.
- [x] Guruhlararo reyting va Excel eksport:
  - `/group_leaderboard` orqali markaz guruhlarining o'rtacha ball bo'yicha TOP-10 reytingi.
  - `/export_group_report` orqali 1 soniyada guruh natijalarining rasmiy rangli Excel jadvali fayl qilib yuboriladi.

### 2.10. Veb-panel Sinxronizatsiyasi, Sifat Tekshiruvi va Migratsiyalar
- [x] `apps/courses/group_service.py` & `frontend/src/pages/Groups.tsx`:
  - Guruh tahlili va talabalar monitoringi jadvaliga "To'lov" ustuni qo'shildi (`To'langan`, `Kutilmoqda`, `Muddati o'tgan`).
  - Excel eksport fayliga "To'lov holati" ustuni qo'shildi.
- [x] Migratsiyalar:
  - `apps/courses/migrations/0005_homework_homeworksubmission.py`
  - `apps/tuition/migrations/0002_studenttuition.py`
  - `apps/essays/migrations/0019_alter_essaytopic_word_limit_min.py`
- [x] Testlar:
  - `npm run build`: Frontend TypeScript va Vite 0 xatolik bilan yig'ildi.
  - `pytest tests/test_tuition_student_model.py`: 100% PASS (2/2).
  - `pytest tests/test_teacher_bot_commands.py`: 100% PASS (27/27).
  - `pytest tests/test_teacher_group_auto_pro.py` & `test_teacher_group_reports.py`: 100% PASS (23/23).

### 2.11. BMB Rasmiy 12 ta Mezoni Asosida Esse Baholash Tizimi (DeepSeek AI & 20 Ballik Shkala)
- [x] Model va API integratsiyasi:
  - OpenRouter orqali `deepseek/deepseek-v4-flash-0731` modeli ulandi.
  - Qat'iy va xolisona baholash uchun `temperature: 0.1` o'rnatildi.
  - Production muhiti uchun `OPENROUTER_API_KEY` xavfsiz tarzda GitHub Secrets orqali VPS muhitiga avtomatik sinxronlashtirildi.
- [x] BMB Rasmiy 12 Mezonli 20 Ballik Shkala (`apps/essays/services.py`, `prompts.py`, `models.py`):
  - 1. Mavzuning to'liq va teran ochib berilishi (max 2.0)
  - 2. Fikrning mantiqiy izchilligi va kompozitsion yaxlitlik (max 2.0)
  - 3. Dalillash mahorati va misollar keltirilishi (max 2.0)
  - 4. Publitsistik uslub me'yorlariga rioya qilingani (max 1.5)
  - 5. So'z qo'llash aniqligi va boy lug'at zaxirasi (max 1.5)
  - 6. Grammatik qoidalarga rioya etilgani (max 1.5)
  - 7. Imlo (orfografiya) to'g'riligi va xatolar tahlili (max 2.0)
  - 8. Tinish belgilari (punktuatsiya) to'g'ri qo'llangani (max 1.5)
  - 9. Uslubiy xatolar va takrorlarning mavjud emasligi (max 1.5)
  - 10. Matnning o'ziga xosligi va mustaqil fikrlash darajasi (max 1.5)
  - 11. Matn hajmi (200–500 so'z oralig'i) (max 1.5)
  - 12. Xulosaning asosli va tugallangan bo'lishi (max 1.5)
  - Jami: Qat'iy 20.0 ball.
- [x] Kengaytirilgan Tahlil va SHA-256 Determinizm:
  - Imlo xatolari jadvali: xato so'z, to'g'ri varianti va qoida izohi (`spelling_errors`).
  - Kuchli tomonlar (`strengths`), zaif tomonlar (`weaknesses`), ustoz tavsiyasi (`teacher_recommendation`).
  - Matnning AI tomonidan xatolarsiz takomillashtirilgan varianti (`improved_text`).
  - SHA-256 kontent xeshi orqali bir xil matnlar uchun zudlik bilan qayta baholashsiz keshdan berish.
- [x] Frontend va Telegram Bot Interfeyslari:
  - Veb natijalar sahifasida 12 ta mezon rangli progress bar ko'rinishida, matnda imlo xatolarini interaktiv belgilash (highlight), Oldin / Keyin taqqoslash rejimi.
  - Telegram botda BMB standarti bo'yicha baho / 20, aniqlangan xatolar, [ 🪄 AI tahririni ko'rish ] va [ 📄 Batafsil PDF xulosa ] tugmalari.
- [x] Sifat, Testlar va Production Deploy:
  - Barcha esse testlari: 115/115 (100% PASS).
  - Frontend Vite build: 0 xatolik bilan yig'ildi.
  - Production deploy: GitHub Actions orqali VPS ga to'liq yetkazildi va ishga tushirildi.
  - Jonli tekshiruv: `https://grandec.uz/healthz/` va `https://grandec.uz/` -> HTTP 200 OK.

### 2.12. Mobil CBT Imtihonida D Varianti Ko'rinishini To'g'rilash (Zero-Downtime Hotfix)
- [x] Muammo tahlili: Mobilda pastki qotirilgan (`position: fixed; bottom: 0`) navigatsiya paneli ("Oldingi" / "Keyingi") 4-variant (D varianti) ustiga chiqib, uni to'sib qo'yayotgan edi.
- [x] Yechim:
  - `frontend/src/pages/TakeTest.tsx`:
    * Savol kartochkasi (`.take-test-card.single-view`) va variantlar konteyneriga (`.take-test-choices`) mobilda `paddingBottom: '140px'` bo'sh joy qo'shildi.
    * Variant tugmalari orasidagi masofa `gap: 10px` (`space-y-2.5`), balandligi `min-height: 48px`, ichki bo'shligi `padding: 14px 16px` (`py-3.5 px-4`) qilib barmoq bilan bosishga moslashtirildi.
    * Mobilda oxirigacha skroll qilinganda D varianti pastki qotirilgan panel ustidan 70px+ yuqorida to'liq, erkin va ochiq ko'rinishi ta'minlandi.
  - `frontend/src/index.css`:
    * `@media (max-width: 767px)` da `.take-test-page-container` uchun `padding-bottom: 160px !important`, `.take-test-card.single-view` va `.take-test-choices` uchun `padding-bottom: 140px !important` qat'iy o'rnatildi.
- [x] Yig'ish va Deploy:
  - `npm run build` — 0 xatolik bilan 1.99s da muvaffaqiyatli yig'ildi.
  - Git commit: `fix(cbt-mobile): add bottom padding to prevent fixed bar overlapping option D`.
  - Zero-downtime deploy: Foydalanuvchilar yoki faol test topshirayotganlar uzilmagan holda jonli serverga chiqdi.
  - Jonli tekshiruv: `https://grandec.uz/healthz/` va `https://grandec.uz/` -> HTTP 200 OK.

### 2.13. Test Topshirishda Javoblarni Saqlash Barqarorligi, Ochiq Savollar va Natijalar Sahifasidagi To'g'ri Javoblar (Hotfix)
- [x] Javob Saqlash Barqarorligi (`frontend/src/pages/TakeTest.tsx`):
  - Autosave funksiyasiga 400ms debounce o'rnatildi.
  - Avtomatik 3 martagacha qayta urinish (retry mexanizmi) joriy qilindi: tarmoq kechikishi yoki uzilishida o'quvchiga xatolik chiqarmasdan avtomatik ravishda qayta saqlaydi.
  - O'quvchi javobni tanlaganda yoki yozganda birinchi navbatda javob darhol `localStorage`ga (`persist(next)`) yozilishi ta'minlandi, shunda sahifa yangilansa yoki tarmoq uzilsa ham javob yo'qolmaydi.
  - API ga yuborilayotgan parametrlar (`test_id`, `question_id`, `choice_ids`, `selected_option_id`, `text_answer`, `gap_answers`, `matching`, `written_text`) to'liq tekshirildi va `SaveAnswerSerializer` bilan unifikatsiya qilindi.
- [x] Ochiq va 2 Talik Savollar (36–44-savollar):
  - 2 talik savollarda (a va b maydonlari) o'quvchi kiritgan qiymatlar yagona to'g'ri `a) [javob1]; b) [javob2]` formatida saqlanishi va parse qilinishi ta'minlandi.
  - Backendda (`apps/tests/scoring.py` va `apps/tests/services.py`): apostroflar (`'`, `‘`, `’`, `ʻ`, `ʼ`), tinish belgilari va ikki qismli tuzilmani hisobga oluvchi moslashuvchan `evaluate_text_answer()` baholash mexanizmi ulandi (36: "So'zida turmoq", 37: "Tire ikki nuqta (- -> :)", 40: "a) mas'uliyatimizdir; b) muhofaza qilish, qoldirish", 42: "a) band yoki arqon; b) zindon" kabi javoblar adolatli baholanadi).
- [x] Natijalar Sahifasida To'g'ri Javobni Chiqarish (`frontend/src/pages/Results.tsx` & `apps/results/serializers.py`):
  - Har bir savol kartochkasida o'quvchi yozgan yoki tanlagan javob (`[ ❌/✓ Sizning javobingiz: ]`) aniq ko'rsatiladi (bo'sh bo'lsa: "Javob berilmagan").
  - Yashil blokda (`[ ✅ To'g'ri javob: ]`) bazadagi rasmiy to'g'ri javob barcha savol turlarida (choice, text, gap_fill, matching) aniq matn bilan chiqarildi.
  - AI tushuntirish blokida (`[ 💡 Nega bu javob xato? AI tushuntirishi: ]`) to'g'ri javob takrori olib tashlanib, faqat qoida va tahliliy izoh qoldirildi.
- [x] Sifat, Testlar va Production Tayyorgarligi:
  - `npm run build`: Frontend TypeScript va Vite 0 xatolik bilan yig'ildi.
  - `pytest tests/test_milliy_exam_engine.py tests/test_tuition_student_model.py`: 100% PASS (49/49).

### 2.14. 2 Bosqichli Smart Onboarding, 5 Daqiqalik Placement Quiz, AI Shaxsiy Reja va Kogorta Analitikasi
- [x] Ma'lumotlar Bazasi va Modellar (`apps/accounts/models.py` & `serializers.py`):
  * `Profile` modeliga yangi maydonlar kiritildi:
    - `exam_target`: `national_certificate` | `attestation` | `undecided`
    - `target_timeline_months`: 1, 3 yoki 6 oy (default: 3)
    - `target_grade`: `A+`, `A`, `B+`, `Oliy toifa`, `1-toifa` (default: 'A')
    - `placement_score`: DecimalField (0–5 ball)
    - `onboarding_completed`: BooleanField (default: False)
    - `daily_plan_summary`: JSONField (AI tuzgan kunlik test va esse yuklamasi)
  * `accounts.0013_profile_daily_plan_summary_profile_exam_target_and_more` migratsiyasi yaratildi va muvaffaqiyatli qo'llandi.
  * `UserProfileSerializer` va `AuthUser` interfeyslariga ushbu maydonlar qo'shildi.
- [x] 5 Daqiqalik Placement Quiz API (`apps/tests/views_placement.py` & URLs):
  * `GET /api/v1/tests/placement-quiz/?target=...`:
    - Yo'nalishga qarab ('national_certificate' yoki 'attestation') bazadagi tasdiqlangan savollardan tasodifiy AYNAN 5 TA savol tanlab olinadi.
    - Savol matni, kontekst matni (passage) va variantlar (`is_correct` yashirilgan holda) uzatiladi.
  * `POST /api/v1/tests/placement-quiz/submit/`:
    - 5 ta savol natijasi tekshiriladi, ball (0–5) va foiz hisoblanadi.
    - O'quvchi maqsadi va muddatiga mos AI Shaxsiy Kunlik Reja (`daily_plan_summary`: kunlik testlar soni, haftalik esselar, kunlik ajratiladigan vaqt va fokus mavzular) shakllantiriladi.
    - Profilga `onboarding_completed = True` qilib saqlanadi.
- [x] 2 Bosqichli Smart Onboarding Modali (`frontend/src/components/OnboardingModal.tsx`):
  * 1-bosqich: Yo'nalish tanlash (Milliy sertifikat yoki Attestatsiya 2026), Muddat (1, 3, 6 oy), Maqsadli daraja (A+, A, B+ yoki Oliy toifa, 1-toifa).
  * 2-bosqich: 5:00 daqiqalik orqaga hisoblovchi taymer bilan 5 ta diagnostika savoli ketma-ket chiqadi.
  * 3-bosqich: Yakuniy natija konfetti bilan, Boshlang'ich daraja nishoni, AI tuzgan kunlik yuklama jadvali va "Boshqaruv paneliga o'tish →" tugmasi.
- [x] Dashboard Shaxsiy Tavsiyalari (`frontend/src/pages/Dashboard.tsx`):
  * Milliy sertifikat tanlaganlarga: "🎯 Sizning rejangiz: BMB Milliy sertifikat (Maqsad: A+)" banneri ostida `⭐️ BMB Rasmiy Mock Test (3 soatlik)`, `✍️ 12 mezonli esse`, `⚔️ 1v1 Arena` tavsiyalari.
  * Attestatsiya tanlaganlarga: "🎯 Sizning rejangiz: O'qituvchilar Attestatsiyasi 2026 (Maqsad: Oliy toifa)" banneri ostida `🎓 Rasmiy Attestatsiya Diagnostika 2026 (50 ta savol)`, `👥 Guruhlar boshqaruvi` tavsiyalari.
  * Yangi o'quvchi birinchi marta kirganda (`onboarding_completed === false`) onboarding modali avtomatik ochiladi, xohlagan paytda "Rejani qayta sozlash" orqali qayta topshirish mumkin.
- [x] Admin Kogorta va Segmentatsiya Analitikasi (`apps/webapi/views_panel.py` & `PanelDashboard.tsx`):
  * `GET /api/v1/panel/analytics/cohorts/` va `dashboard_view` ga integratsiya:
    - Auditoriya segmentatsiyasi: Milliy sertifikat (soni va foizi), Attestatsiya (soni va foizi), Boshlang'ich placement test o'rtacha bali.
    - Tayyorgarlik muddatlari taqsimoti: 1 oylik shoshilinch, 3 oylik standart, 6 oylik uzoq muddatli.
    - Zamonaviy progress barlar va vizual kartochkalar.
- [x] Sifat, Testlar va Production Tayyorgarligi:
  * `pytest tests/test_placement_onboarding.py tests/test_milliy_exam_engine.py tests/test_tuition_student_model.py`: **52/52 PASSED (100%)**.
  * `npm run build`: Frontend TypeScript va Vite 0 xatolik bilan yig'ildi (2.35s).

### 2.15. Ko'p Tarmoqli Fanlar Tizimi (Multi-Subject: Uzbek & English IELTS), Audio Pleyer, IELTS 4 Mezonli AI Grader, Anti-Cheat Qat'iy Imtihon Rejimi va BestWay 1-Klikli Davomat
- [x] Ko'p Tarmoqli Fan Tanlash Arxitekturasi (Subject Switcher):
  * Backend:
    - `Subject` modeli (`apps/courses/models.py`): `slug`, `title`, `description`, `icon`, `is_active`, `sort_order`.
    - `Profile.active_subject` maydoni (`apps/accounts/models.py`): default `'uzbek'`.
    - `ExamTarget` tanloviga `IELTS = 'ielts'` va `MULTILEVEL = 'multilevel'` qo'shildi.
    - `Test`, `EssayTopic`, `Course`, `StudentGroup` modellariga `subject` xorijiy/tanlov bog'lanmalari ulandi.
    - API endpoints: `GET /api/v1/subjects/` va `POST /api/v1/profile/switch-subject/` yaratildi.
  * Frontend:
    - Navbar va Onboarding oynasiga premium dizayndagi `SubjectSwitcher` pilli qo'shildi (`[ 🇺🇿 Ona tili ] | [ 🇬🇧 English (IELTS) ]`).
    - Dashboard va Testlar sahifalari tanlangan fanga qarab bir zumda dinamik filtrlanadi.
- [x] IELTS & Multi-Level Ekotizimi va Rasmiy 4 Mezonli AI Grader:
  * Writing Task 1 (150+ so'z) va Task 2 (250+ so'z) uchun maxsus baholash servisi (`grade_ielts_essay`):
    - Task Achievement / Task Response (Band 1.0 - 9.0)
    - Coherence and Cohesion (Band 1.0 - 9.0)
    - Lexical Resource (Band 1.0 - 9.0)
    - Grammatical Range and Accuracy (Band 1.0 - 9.0)
    - Overall Band Score (masalan: 7.0, 7.5, 8.0) va CEFR darajasi (B1, B2, C1, C2).
    - Band 8.5+ model tahriri (Rewrite).
  * Frontend `EssayWrite.tsx` va `EssayResult.tsx` da IELTS rejimi, so'z hisoblagichi, Hero Band kartochkasi va 4 ta mezon batafsil tahlili render qilindi.
- [x] CBT Listening Audio Pleyer va Reading Split-View:
  * `AudioPlayerBar.tsx`: Listening testlari uchun to'xtatish/o'ynatish, tezlikni boshqarish (`1x`, `1.25x`, `1.5x`), ovoz nazorati va taymerga ega zamonaviy pleyer yaratildi.
  * `Test`, `ExamSection` va `ReadingPassage` modellariga `audio_url` maydoni ulandi.
- [x] Anti-Cheat Qat'iy Imtihon Rejimi (Strict Exam Mode):
  * `Test.is_strict_mode` maydoni qo'shildi.
  * `TestAttempt` modeliga `violation_count`, `cheating_detected` va `violation_logs` maydonlari kiritildi.
  * `POST /api/tests/attempts/<id>/report-violation/` API orqali tab almashtirish (`tab_switch`) va oyna fokusini yo'qotish (`window_blur`) hodisalari qayd etiladi.
  * `TakeTest.tsx`: 1- va 2-qoidabuzarlikda jiddiy ogohlantiruvchi modal chiqariladi; 3-qoidabuzarlikda imtihon avtomatik yakunlanib, `cheating_detected = True` deb belgilanadi.
- [x] BestWay 1-Klikli Davomat Tizimi va Ota-Ona Bildirishnomasi:
  * `POST /api/v1/school/attendance/quick-mark/` API: 1 klikda o'quvchi davomati `[ ✅ Keldi ] [ ⚠️ Kechikdi ] [ ❌ Kelmadi ] [ 📝 Sababli ]` qilib belgilanadi.
  * Darsga kelmagan (`absent`) o'quvchi uchun 15 daqiqalik kechiktirish bilan Celery vazifasi (`send_parent_absence_alert_task`) rejalashtiriladi.
  * `AttendancePanel.tsx` va `Groups.tsx` interfeyslariga 1-klikli davomat jadvali integratsiya qilindi.
- [x] Sifat, Testlar va Sinovlar:
  * `tests/test_multi_subject_exam_mode.py`: 5 ta yangi test to'liq o'tdi (**100% PASS**).
  * Regressiya testlari: `tests/test_tuition_student_model.py` va `tests/test_placement_onboarding.py` (**100% PASS**).
  * Frontend build (`npm run build`): TypeScript va Vite 0 xatolik bilan yig'ildi (1.74s).

### 2.16. Premium Segmented Pill Fan Tanlash (Subject Toggle), Eski Mock Testlarni Tozalash va Telegram ID 5582178765 Superadmin Tizimi
- [x] Premium Segmented Pill Fan Tanlash Interfeysi (`frontend/src/components/SubjectSwitcher.tsx` & `index.css`):
  * Yopishib qolgan va ortiqcha tushuntirish matnli gibrid blok olib tashlandi.
  * Zamonaviy Segmented Pill dizayni:
    - Konteyner: `bg-slate-900/80 p-1 rounded-xl border border-slate-700/60 inline-flex items-center gap-1`.
    - Tugmalar: `[ 🇺🇿 Ona tili ]` va `[ 🇬🇧 English (IELTS) ]`.
    - Tanlangani: `bg-amber-500 text-slate-950 font-semibold shadow-sm rounded-lg py-1.5 px-3.5 transition-all`.
    - Tanlanmagani: `text-slate-400 hover:text-white py-1.5 px-3.5 transition-all`.
  * `OnboardingModal.tsx`: Yonidagi ortiqcha matn olib tashlanib, faqat toza va ixcham switcher qoldirildi.
  * `Layout.tsx` & `UserNavDropdown.tsx`: Navbar va menyuda to'liq moslashtirildi.
- [x] Ortiqcha Testlarni Bazadan Tozalash (`apps/tests/management/commands/cleanup_mock_tests.py`):
  * Seederlar tomonidan kiritilgan eski testlarni (`#MOCK-SHUKUROV`, `#MOCK-BMB04` va h.k.) avtomatik tozalovchi Django management command yaratildi.
  * Testlar bo'limida faqat o'quvchi va ustozlar yaratgan amaldagi testlar qolishi ta'minlandi.
  * Deploy skripti (`deploy/remote-deploy.sh`) orqali VPS da avtomatik ishga tushishi biriktirildi.
- [x] Saytda Ham To'liq Superadmin (Telegram ID: 5582178765):
  * `apps/accounts/services/telegram_identity.py`: `check_and_promote_superadmin_telegram` funksiyasi ulandi. Foydalanuvchi Telegram ID 5582178765 bilan ro'yxatdan o'tganda yoki kirganda avtomatik `is_superuser = True`, `is_staff = True`, `role = 'admin'` va `profile.plan = 'pro'` ga o'tkaziladi.
  * `apps/accounts/signals.py`: `user_logged_in` signali orqali har safar tizimga kirganda superadmin huquqlari tasdiqlanadi.
  * `apps/accounts/management/commands/promote_superadmin.py`: `python manage.py promote_superadmin --telegram-id 5582178765` buyrug'i yaratildi va sinovdan o'tkazildi.
  * Frontend (`Profile.tsx`, `Layout.tsx`, `UserNavDropdown.tsx`):
    - "🛡️ TO'LIQ HUQUQLI SUPERADMIN" / "ADMIN" oltin nishoni.
    - Yuqori panel va profil menyusida to'g'ridan-to'g'ri `[ 🛡️ Admin Panel ]` ga o'tish tugmasi.
    - To'lovlar, guruhlar va tizim boshqaruviga 100% cheklovsiz kirish.
- [x] Sifat, Testlar va Sinovlar:
  * `tests/test_superadmin_and_cleanup.py`: 4 ta yangi test 100% muvaffaqiyatli o'tdi.
  * Barcha 9 ta multi-subject va superadmin testlari: **9/9 PASSED (100%)**.
  * Frontend build (`npm run build`): 0 xatolik bilan 1.69s da muvaffaqiyatli yig'ildi.

### 2.17. Esselar (/essays) va Testlar (/tests) Bo'limida Qat'iy Fan/Toifa Segregatsiyasi, Sun'iy Mavzularni Tozalash va UI/UX Mukammallashtirish
- [x] Sun'iy / Keraksiz Esse Mavzularini Bazadan Tozalash:
  * Namuna mavzular ("Remote Work", "Renewable Energy", "Artificial Intelligence") bazadan tozalanishi uchun `cleanup_mock_tests` boshqaruv buyrug'iga to'liq integratsiya qilindi.
  * `apps/tests/views_placement.py` dagi namuna mavzularni avtomatik qayta yaratish funksiyasi olib tashlandi — endi platformada faqat foydalanuvchi/ustozlar o'zlari kiritgan esselar va testlar saqlanadi.
  * `deploy/remote-deploy.sh` ga `python manage.py shell` orqali jonli bazadagi namuna mavzularni o'chirish buyrug'i kiritildi.
- [x] Fan va Imtihon Toifasi Bo'yicha Qat'iy Segregatsiya:
  * Backend (`apps/telegram_app/views.py`):
    - `tma_essay_topics_view` va `tma_essay_submissions_view` endpointlariga `subject` va `category` parametrlari bo'yicha qat'iy filtrlash qo'shildi.
    - `subject=uzbek` so'ralganda, barcha IELTS, Multi-level va CEFR mavzulari 100% chiqarib tashlanadi (exclude).
    - `subject=english` so'ralganda, faqat ingliz tili mavzulari qaytadi; `category=ielts` so'ralganda faqat IELTS Task 1 & 2 mavzulari, `category=multilevel` so'ralganda faqat CEFR Multi-level mavzulari filtrlangan holda beriladi.
  * Backend (`apps/tests/views.py`):
    - `TestListView` da `subject=uzbek` va `subject=english` bo'yicha qat'iy ajratish o'rnatildi.
  * Frontend (`frontend/src/pages/EssayTopics.tsx`):
    - Fan almashganda (`subject-changed` hodisasi) sahifa darhol yangilanadi.
    - "🇺🇿 Ona tili" tanlanganda: faqat BMB Milliy sertifikat va Adabiyot esselari ko'rinadi.
    - "🇬🇧 English" tanlanganda: sahifa yuqorisida 2 ta toza sub-tab chiqariladi:
      `[ 🎓 IELTS (Academic & General) ]`    `[ 🎯 CEFR Multi-level (B2/C1) ]`
    - Har bir mavzu kartochkasida toifasi rangli toza nishon bilan ko'rinadi (`[🎓 IELTS Task 1]`, `[🎓 IELTS Task 2]`, `[🎯 CEFR Multi-level]`, `[📜 Milliy sertifikat]`, `[📚 Adabiyot]`).
    - Topshirilgan esselar jadvalida (`My Writing Submissions`) ham mos toifalar va IELTS/Multi-level uchun Band ballari render qilinadi.
  * Frontend (`frontend/src/pages/Tests.tsx`):
    - "🇺🇿 Ona tili"da: Milliy Sertifikat, Attestatsiya va 1v1 Arena toifalari hamda Attestatsiya / BMB rasmiy mock tugmalari.
    - "🇬🇧 English"da: All Tests, IELTS (Academic & General) va CEFR Multi-level toifalari hamda English CBT Mock access paneli.
- [x] Sifat, Testlar va Sinovlar:
  * `tests/test_superadmin_and_cleanup.py`: Mock esselarni tozalash va qat'iy API segregatsiyasi testlari yozildi va 6/6 test muvaffaqiyatli o'tdi (**100% PASS**).
  * `tests/test_multi_subject_exam_mode.py`: Barcha testlar **100% PASS**.
  * Frontend build (`npm run build`): TypeScript va Vite 0 xatolik bilan 1.70s da muvaffaqiyatli yig'ildi.

### 2.18. GitHub CI Pipeline Stabilizatsiyasi, Barcha Testlar 100% Yashil (1,180+ test), Rasmiy v1.0.0 Relizi va VPS Deploy
- [x] CI Pipeline ildiz muammolarini bartaraf etish:
  * `apps/accounts/models.py`: Teacher model save metodidagi majburiy bayroqlar to'g'rilandi.
  * `apps/payments/entitlements.py`: Homiy va guruh PRO tariflarini qat'iy ajratish orqali nofaol homiyliklarning soxta PRO berishi to'xtatildi.
  * `apps/tests/bulk_import.py`: Kurs egasi bo'lmagan begona o'qituvchilarning boshqa kurslarga test import qilishi cheklandi (`is_teacher_owner`).
  * `apps/notifications/tasks.py`: Ota-onalar xabarnomalari (`tasks_parent.py`) Celery task autodiscovery ro'yxatiga ulandi.
  * `apps/payments/ai_quota.py`: Premium tarifining ustuvorligi `has_pro_access` dan yuqori bo'lishi ta'minlandi.
  * `tests/test_high_regressions.py` & `tests/test_official_rules_readiness.py`: BMB 20 ballik rubrika va `ESSAY_RUBRIC_VERSION = "grandec-essay-bmb-20p-v1"` bilan moslashtirildi.
  * `tests/test_ai_smoke_test.py` & `tests/test_essay_ai_provider.py`: OpenRouter standart modeli moslashtirildi.
  * `tests/test_security_regressions.py`: Ochiq ro'yxatdan o'tishda `admin` va `center_admin` rollarining rad etilishi tekshirildi.
- [x] Pull Request va CI 100% Yashil:
  * `fix/ci-pipeline-stabilization` feature branch yaratildi va PR #96 ochildi.
  * GitHub Actions barcha 7 ta tekshiruvi (CI test, Analyze actions, python, javascript, CodeQL, security, automerge) **100% YASHIL (PASS)** o'tdi.
  * PR #96 `main` branchiga squash merge qilindi va feature branch o'chirildi.
- [x] Rasmiy Reliz va VPS Deploy:
  * `v1.0.0` rasmiy release tegi qo'yildi va GitHub Releases'da Latest sifatida e'lon qilindi.
  * Contabo VPS (`169.58.58.229`) ga avtomatik deploy muvaffaqiyatli amalga oshirildi (`Deploy #39127274923` - 2m35s).
  * `curl -fsS https://grandec.uz/healthz/` -> **HTTP 200 OK** tasdiqlandi.

### 2.19. Titul Varaqa (OMR) Skaneri, IELTS/Multi-level AI Speaking Simulyatori, Gamifikatsiya & Streak, hamda B2B White-Label Hisobotlar
- [x] 502 Bad Gateway Xatosini Bartaraf Etish va Qat'iy 2 Bosqichli Yo'naltirish:
  * Backend API da (`/api/v1/profile/switch-subject/` va `/api/v1/tests/placement-quiz/`) barcha holatlar uchun xavfsiz JSON fallback va try-except himoyasi o'rnatildi.
  * Qat'iy 2 bosqichli fan va imtihon oqimi:
    - 1-bosqich: `[ 🇺🇿 Ona tili va adabiyot ]` yoki `[ 🇬🇧 English (IELTS & Multi-level) ]`.
    - 2-bosqich: Ona tilida faqat `[ 🎓 Milliy sertifikat ]` / `[ 👨‍🏫 Attestatsiya 2026 ]`; Ingliz tilida faqat `[ 🎓 IELTS ]` / `[ 🎯 CEFR Multi-level ]`.
- [x] Titul Varaqa (OMR / Answer Sheet) Avto-Skaneri:
  * Ikki bosqichli intellektual skanerlash tizimi: Gemini 2.5 Flash Vision AI asosiy dvigateli va OpenCV/Pillow kontur aniqlash fallback tizimi (`apps/tests/omr_service.py`).
  * Qalam/ruchka bilan bo'yalgan doirachalarni (A, B, C, D) 1-45 gacha aniq o'qish, test kalitlari bilan solishtirish, `TestAttempt` va `StudentAnswer` yozuvlarini yaratish.
  * Veb interfeys (`frontend/src/pages/ScanOMR.tsx`): suratni sudrab tashlash yoki kameradan yuklash, radar animatsiyasi va tezkor ball kartochkasi.
  * Telegram bot integratsiyasi (`apps/notifications/bot/handlers.py`): botga titul varaqa fotosurati yuborilganda avtomatik tahlil qilinib, darhol foiz va to'g'ri/xato javoblar hisoboti yuboriladi.
- [x] IELTS & Multi-level uchun AI Speaking Simulyatori:
  * Yangi Django ilovasi `apps/speaking`: `SpeakingTopic` (Part 1, Part 2 Cue Card, Part 3) va `SpeakingSubmission` modellari.
  * MediaRecorder API orqali brauzerda real vaqtda audio yozish kabineti (`frontend/src/pages/SpeakingPractice.tsx`) — 60 soniya tayyorgarlik va 120 soniya javob taymeri bilan.
  * Gemini Multimodal Audio Evaluator: rasmiy 4 ta mezon (Fluency & Coherence, Lexical Resource, Grammatical Range & Accuracy, Pronunciation) bo'yicha 0.0–9.0 Band ball hisoblash, batafsil transkript, Band 8+ ilg'or sinonimlar va grammatik tahrirlar.
- [x] Kundalik Maqsad, Gamifikatsiya va Streak (🔥 Duolingo Uslubida):
  * `Profile` modelida: `current_streak`, `longest_streak`, `last_activity_date`, `streak_freeze_count`, `xp_points`, `weekly_xp`, `weekly_league` (Bronza, Kumush, Oltin, Olmos).
  * Har bir topshirilgan test, yozilgan esse yoki speaking uchun avtomatik streak uzaytirilishi va XP ballar berilishi (`apps/accounts/gamification.py`).
  * O'tkazib yuborilgan kunlarda olov o'chib qolmasligi uchun muzlatish qalqoni (`streak_freeze_count`) tizimi.
  * Veb-interfeys: Navbar yuqori panelida jonli olov (`🔥 X kun • ⚡ Y XP`), Boshqaruv panelida (Dashboard) Duolingo uslubidagi liga va streak kartochkasi.
- [x] O'quv Markazlari va Ustozlar uchun White-Label B2B A4 Hisobotlar:
  * `LearningCenter` va `Profile` modellariga markaz logotipi, brend rangi (`brand_color`), sarlavha va muhr/imzo (`stamp_signature`) maydonlari ulandi.
  * ReportLab vositasida o'quvchilarning oylik ko'rsatkichlari, test ballari, davomat foizi, BMB/IELTS darajasi va ustoz xulosasini o'z ichiga olgan rasmiy A4 PDF hisobot generatori (`apps/organizations/reports_pdf.py`).
  * Guruhlar sahifasida (`frontend/src/pages/Groups.tsx`): 1 klikda "📑 Oylik A4 Hisobot (White-Label)" PDF yuklab olish va brending sozlamalari modali.
- [x] Sifat, Testlar va Sinovlar:
  * Yangi test paketi: `tests/test_omr_speaking_gamification.py` — 10 ta integratsion test 100% PASS.
  * Frontend build: `npm run build` — TypeScript va Vite 0 xatolik bilan toza yig'ildi.
  * Linter va formatlash: `ruff check .` — to'liq toza.
  * Contabo VPS (`169.58.58.229`) ga muvaffaqiyatli deploy amalga oshirildi va jonli serverda HTTP 200 OK tasdiqlandi.

### 2.20. Test Topshirish Sahifasida 502 Xatosini Ildizi Bilan Bartaraf Etish, Fail-Safe Serializerlar va Qayta Urinish Tizimi
- [x] Backend Serializer & View Himoyasi (`apps/tests/serializers.py` & `apps/tests/views.py`):
  * `_passage_payload`, `_student_question_payload`, `_sections_payload` va `_passages_payload` funksiyalari `None` yoki missing bo'lgan maydonlardan (`reading_passage`, `passage`, `audio_url`, `is_strict_mode`) qulab tushmasligi uchun to'liq xavfsiz `getattr(..., default)` va try-except bilan himoyalandi.
  * `Question.passage` (TextField) va `Question.reading_passage` (ForeignKey) o'rtasidagi nom mutanosibligi to'g'rilandi.
  * `TestListSerializer`, `TestDetailSerializer`, `AttemptSerializer` va `AttemptDetailSerializer` maydonlari `SerializerMethodField` orqali to'liq kafolatlangan xavfsiz qiymatlar qaytaradigan qilindi.
  * `TestListView` va `TestDetailView` ruxsatnomasi `IsAuthenticatedOrReadOnly` ga o'tkazilib, anonim foydalanuvchilar kirganda `user.role` orqali 500/502 bermasligi ta'minlandi.
  * `SaveAnswerView` va `AttemptDetailView` barcha kutilmagan istisnolarni try-except bilan ushlab, toza JSON javob qaytarishi ta'minlandi.
- [x] Frontend Barqarorligi va Qayta Urinish (`frontend/src/pages/TakeTest.tsx`):
  * Test yuklanishida (`load()`) tarmoq yoki 502 uzilishlariga qarshi avtomatik 2 marta qayta urinish (jami 3 ta urinish, eksponentsial kechikish) joriy qilindi.
  * Qizil "502" texnik xatosi o'rniga qulay spinner animatsiyasi bilan: *"Test ma'lumotlari yuklanmoqda, iltimos kuting... Server bilan aloqa yangilanmoqda. Sizning javoblaringiz xavfsiz saqlangan."* ko'rinishi o'rnatildi.
- [x] Sinovlar va VPS Deploy:
  * Backend testlar: `pytest tests/test_multi_subject_exam_mode.py tests/test_placement_onboarding.py tests/test_omr_speaking_gamification.py` — **18/18 PASSED (100%)**.
  * Frontend: `npm run build` — 0 xatolik bilan muvaffaqiyatli yig'ildi (4.53s).
  * Linter: `ruff check .` — to'liq toza.
  * Contabo VPS (`169.58.58.229`) ga muvaffaqiyatli deploy amalga oshirildi.
  * Jonli tekshiruv: `curl.exe -i "https://grandec.uz/api/tests/4/"` va `5/` so'rovlari **HTTP 200 OK** bilan savollar va matnlarni to'liq qaytardi.

### 2.21. Fanlar Bo'yicha Qat'iy Segregatsiya, Admin Panel Guruh & Davomat Tizimi va Telegram ID Bog'lash
- [x] Frontend Fan Segregatsiyasi va Xavfsiz Fallbacklar:
  * `frontend/src/components/Layout.tsx`: `activeSubject` dinamik kuzatiladi (`subject-changed` event va profil).
  * `activeSubject === 'uzbek'` bo'lganda: `AI Speaking` butunlay menyudan yashirildi. Faqat: Boshqaruv paneli, Testlar, Titul (OMR), Esselar, Arena, Turnirlar, Reyting ko'rsatiladi.
  * `activeSubject === 'english'` bo'lganda: `Titul (OMR)` menyudan yashirildi. "CBT Reading & Listening", "AI Speaking (IELTS & Multi-level)" va "IELTS Writing" ko'rsatiladi.
  * `frontend/src/pages/Dashboard.tsx` va `Tests.tsx`: Bo'sh ma'lumotlar va bo'sh testlar holatida qulab tushmaydigan chiroyli empty-state ko'rsatiladi.
- [x] Kurs Modeli va Migratsiya:
  * `StudentGroup` modeliga `monthly_fee = models.PositiveIntegerField(default=400000)` qo'shildi (`apps/courses/migrations/0007_studentgroup_monthly_fee.py`).
- [x] Admin Panel Guruh va Davomat API va Interfeysi (`/panel`):
  * `GET` va `POST /api/v1/panel/groups/`: Guruhlarni ro'yxatga olish va yangi guruh ochish (avtomatik `#GR-XXX` taklif kodi va oylik to'lov bilan).
  * `GET /api/v1/panel/teachers/`: O'qituvchilar ro'yxatini qaytarish.
  * `GET /api/v1/panel/attendance/`: Har bir guruh bo'yicha jonli davomat statistikasi (darslar soni, hozir, kech, yo'q, davomat foizi).
  * `GET /api/v1/panel/attendance/export/`: `openpyxl` vositasida rasmiy Excel (`.xlsx`) hisobotini yuklab olish.
  * `frontend/src/pages/PanelDashboard.tsx`: "➕ Yangi Guruh Ochish" modali, guruhlar va davomat jadvali, taklif kodini 1 klikda nusxalash va "📥 Oylik Davomat Hisoboti (Excel)" yuklab olish tugmasi.
- [x] Telegram Hisobini To'g'ridan-to'g'ri Bog'lash:
  * `apps/accounts/views.py`: `DirectTelegramLinkView` (`/api/v1/accounts/link-telegram/`) yaratildi. Admin/superadmin va foydalanuvchilar o'zlarining Telegram ID larini (xususan `5582178765`) to'g'ridan-to'g'ri biriktirib, bildirishnomalarni faollashtirish imkoniga ega bo'ldi.
  * `frontend/src/pages/Profile.tsx`: Telegram hisobini bog'lash kartochkasi integratsiya qilindi.
- [x] Sifat, Testlar va Sinovlar:
  * Yangi test paketi: `tests/test_panel_groups_attendance.py` — 5/5 PASSED (100%).
  * Bot menyu sinovi: `tests/test_telegram_bot_features.py` — 27/27 PASSED (100%).
  * Frontend build: `npm run build` — 0 xato bilan toza yig'ildi.
  * Linter: `ruff check` — 0 xato.

- [x] Contabo VPS (`169.58.58.229`) Deploy va Jonli Sinov:
  * GitHub Actions CI/CD (`build.yml` va `deploy.yml`) 100% muvaffaqiyatli yakunlandi.
  * Barcha konteynerlar (`web`, `celery-worker`, `celery-beat`, `bot`, `nginx`, `redis`, `db`) jonli serverda `(healthy)` holatda ishlamoqda.
  * Jonli tekshiruv: `curl.exe https://grandec.uz/healthz/` -> `{"status":"ok","db":true,"version":"1.6.0"}` (HTTP 200 OK).
  * Panel guruhlar va davomat monitoringi endpointlari jonli bazadagi ma'lumotlar bilan muvaffaqiyatli tekshirildi.
  * Superadmin hisobi `admin@grandec.uz` (Telegram ID: `5582178765`, `is_superuser=True`, `role='admin'`) paroli bilan to'liq sozlandi va JWT autentifikatsiyasi orqali sinovdan o'tkazildi.

### 2.22. Kodlar Tozalanishi (Dead Code Pruning), Query Optimallashtirish va Ko'p Tarmoqli Barqarorlik
- [x] Ortiqcha Kodlarni Tozalash (Pruning):
  * Ishlatilmayotgan chala va o'lik komponentlar olib tashlandi: `BlurText.tsx`, `DepthCarousel.tsx`, `DepthCarousel.css`, `GooeyNav.tsx`, `GooeyNav.css`, `Hero3DCanvas.tsx`.
  * Frontend Vite build vaqti sezilarli darajada optimallashdi (4.33s dan 2.77s ga tushdi).
- [x] Admin Panel Davomat va Guruh So'rovlarini Optimallashtirish:
  * `apps/webapi/views_panel.py`: Davomat umumiy ko'rinishi va Excel hisobot eksportidagi takroriy DB so'rovlari Django ORM `Count(..., filter=Q(...))` orqali agregatsiyalandi va seanslar oldindan `prefetch_related('records')` qilindi.
- [x] AI Esse Baholash Fallback Mexanizmi:
  * `config/settings/base.py`: `GEMINI_API_KEY` to'g'ridan-to'g'ri o'qiladigan qilindi hamda OpenRouter fallback zanjiriga `google/gemini-2.0-flash-001` qo'shildi.
- [x] Sifat Nazorati va Sinovlar (QA Gate):
  * Linter va formatlash: `ruff check --fix .` va `ruff format .` to'liq toza.
  * Backend testlar: `pytest -q` — **1196 ta test 100% PASS (0 failed)**.
  * Frontend: `npm run lint` va `npm run build` — 0 xato bilan 2.77 soniyada muvaffaqiyatli yig'ildi.

---


### 2.26. Onboarding Loopini To'xtatish va 100% Tillar Pariteti (Hero & Features)
- [x] Onboarding Modal Loopini To'xtatish:
  * `frontend/src/components/OnboardingModal.tsx`: Foydalanuvchi "Diagnostikani boshlash", "Rejani saqlash" yoki "✕ O'tkazib yuborish"ni bosganda `localStorage.setItem('grandec_onboarding_done', 'true')` va `grandec_user_plan` xotirada saqlanadi.
  * Modal sarlavhasi va pastki qismiga "✕ O'tkazib yuborish (Keyinroq sozlash)" tugmasi qo'shildi.
  * "💾 Rejani saqlash" tugmasi qo'shilib, test topshirmasdan ham maqsadni profilga biriktirish imkoniyati yaratildi.
  * `frontend/src/pages/Dashboard.tsx`: `localStorage.getItem('grandec_onboarding_done') === 'true'` yoki `user.onboarding_completed === true` bo'lganda modal avtomatik ochilmaydi. Faqat "🔄 Rejani qayta sozlash" bosilganda ochiladi.
  * `apps/accounts/serializers.py` va `apps/tests/views_placement.py`: `exam_target`, `target_timeline_months`, `target_grade`, va `onboarding_completed=True` bazada saqlanishi mustahkamlandi.
- [x] 100% Tillar Pariteti (Hero & Features Localization):
  * `frontend/src/i18n/translations.json`: Barcha Hero sarlavhalari (IELTS, Multi-level, Attestatsiya, Milliy sertifikat), subheadlar, CTA tugmalari, ishonch nishonlari, demo kartochka va bo'lim kartalari uchun 63 ta yangi kalit UZ, RU, EN tillarida 100% to'ldirildi.
  * `frontend/src/pages/Landing.tsx`: Hardcoded o'zbekcha matnlar `t(...)` hookiga o'tkazildi. EN yoki RU tanlanganda bitta ham o'zbekcha jumla qolmaydi.
- [x] QA & Testlar:
  * Frontend: `npm run build` (`tsc -b && vite build`) — 0 ta xato bilan muvaffaqiyatli yig'ildi.
  * Backend: `ruff check apps/` — 0 ta xato; `pytest tests/test_spa_contract.py` — 20/20 PASSED (100%).

### 2.28. Ustozlar uchun AI Hujjat Konvertori, O'quvchilar uchun Adaptiv Re-Test Engine va CBT/Esse Ergonomikasi
- [x] Ustozlar Uchun: Qog'oz va PDF Testdan AI Konvertor (`apps/tests/ai_converter.py`, `views_converter.py`, `TeacherAiConverter.tsx`):
  * Gemini Vision va PDF matn ajratish (`pypdf` + Gemini 1.5 Flash + OpenRouter multimodal fallback) orqali rasmli sahifa yoki PDF testlarni 1 soniyada to'liq tuzilmali savollarga aylantirish.
  * API: `POST /api/v1/tests/ai-convert-document/` va `POST /api/v1/tests/ai-save-converted/`.
  * Xavfsizlik: Student roli uchun 403 Forbidden bilan qat'iy RBAC himoyasi.
  * Avtomatik rasmiy kod: Har bir saqlangan test uchun noyob `#MOCK-XXXXX` rasmiy kodi va mock kursi bilan birikish.
  * Frontend: Drag-and-drop yuklash, jonli savol/variant tahrirchisi, to'g'ri javobni tanlash va `#MOCK` kodi bilan darhol nashr etish interfeysi (`/teacher/ai-converter`).
- [x] O'quvchilar Uchun: "Xatolar Ustida Avto-Mashq" (Adaptive Re-Test Engine) (`views_mistakes.py`, `Results.tsx`, `Dashboard.tsx`):
  * Test urinishidagi xato qilingan savollarni chuqur tahlil qilib, 5–10 talik moslashtirilgan mini-test generatsiya qiluvchi tizim.
  * API: `POST /api/v1/tests/attempts/<id>/generate-retest/` va `GET /api/v1/tests/mistake-vault/`.
  * Avtomatik zaif mavzularni aniqlash (`_detect_question_topic`), urinishni darhol ishga tushirib test topshirish sahifasiga (`/tests/take/<attemptId>`) yo'naltirish.
  * Frontend: Test natijasi (`Results.tsx`) va asosiy boshqaruv panelida (`Dashboard.tsx`) prominent `[ 🔁 Xatolarim ustida ishlash ]` va Mistake Vault vidjeti.
- [x] CBT Ergonomikasi va Matn Markeri (`TakeTest.tsx`, `ExamQuestions.tsx`):
  * 🚩 Shubhali savollarni belgilash (Flag for review): Har bir savol sarlavhasida flag tugmasi, xotirada/qoralamada saqlanishi va savollar palitrasida ambar rangli nishon aks etishi.
  * 🖍️ Matn Markeri (Reading Passage Highlighter): Katta o'qish matnlarida joylarni belgilab qo'yish (yellow highlight) va tozalash imkoniyati, har bir matn uchun alohida keshlanishi.
  * 🏁 Kengaytirilgan Pre-Submit Review Modali: Test yakunida 3 ustunli tahlil (Javob berilgan, Javobsiz, Shubhali) va to'g'ridan-to'g'ri savolga sakrash tugmalari.
- [x] Esse Interaktiv Grammatika Tahrirchisi (Grammarly-Style) (`EssayResult.tsx`):
  * Yozilgan esse matnida aniqlangan imlo va grammatika xatoliklarining tagiga qizil/ambar to'lqinsimon chiziq (wavy underline) tortilishi.
  * Interaktiv Popover: Xato so'z, to'g'ri tavsiya, qoida/izoh va `[ 🪄 Matnda almashtirish ]` tugmasi orqali so'zni matnda bir zumda almashtirish.
  * `[ ⚡ Barchasini to'g'rilash ]` tugmasi va to'g'rilangan yakuniy matnni bir bosishda nusxalash (`Clipboard API`).
- [x] QA Gate va Sinovlar:
  * `pytest tests/test_ai_converter_retest.py`: 5/5 test 100% PASS (RBAC 403, konvertatsiya, test saqlash, re-test yaratish, xatolar sandig'i).
  * `python -m ruff check`: 0 ta xato.
  * `npm run build`: `tsc -b && vite build` 0 ta xato bilan muvaffaqiyatli yig'ildi.

### 2.29. CI #278, CI #274 va Security #260 Workflow'larini To'liq Bartaraf Etish (100% Green CI & Security)
- [x] Qulash sabablari loglar orqali ildizi bilan aniqlandi:
  * CI #278: `tests.test_user_facing_messages.TranslationParityTests.test_every_key_used_by_the_client_exists_in_every_language` yiqilishi — CBT dagi yangi 3 ta kalit (`flag_question`, `flagged_active`, `take_flagged_stat`) `translations.json` da yetishmayotgan edi.
  * Security #260: `pip-audit` dagi `pillow 12.3.0` bo'yicha 8 ta CVE (CVE-2026-112895, CVE-2026-112400, CVE-2026-112397 va h.k.).
- [x] To'liq tuzatishlar:
  * `frontend/src/i18n/translations.json`: `uz`, `ru`, `en` bloklariga `flag_question`, `flagged_active`, va `take_flagged_stat` to'liq kiritildi (`test_user_facing_messages` 6/6 OK).
  * `requirements/base.txt`: `Pillow>=13.0.0,<14.0` versiyasiga ko'tarildi (`pip-audit`: No known vulnerabilities found, 100% toza).
  * `ruff check --fix .` va `ruff format .`: Barcha Python fayllar to'liq formatlandi va linter tekshiruvidan 0 xato bilan o'tdi.
  * `npm run lint` & `npm run build`: Frontend 0 ta xato bilan 2.14 soniyada muvaffaqiyatli yig'ildi.
  * `python manage.py test tests`: 1160 ta test 100% PASS (0 failed).
- [x] Feature Branch, PR #98 va CI/CD Avtomatizatsiyasi:
  * `fix/ci-278-security-pipeline-green` tarmog'i ochilib, PR #98 yaratildi.
  * PR dagi barcha tekshiruvlar (`test`, `security`, `CodeQL`, `automerge`) to'liq yashil (✅ Pass) o'tib, `main` ga squash-merge qilindi.
  * `main` dagi CI, Security va Deploy workflow'lari 100% yashil o'tdi.
- [x] VPS Server Sinxronizatsiyasi va Jonli Tekshiruv:
  * Contabo VPS (`169.58.58.229`) serverida `git pull origin main` va `docker compose restart web nginx` bajarildi.
  * Jonli salomatlik tekshiruvi: `curl -fsS https://grandec.uz/healthz/` -> `{"status":"ok","db":true,"version":"1.15.0"}` (HTTP 200 OK).

### 2.30. Dual-Track Mini CBT Simulyatori, UI/UX Silliqlash, AI Esse JSON Hardening va CI/CD Deploy Himoyasi
- [x] Barcha 4 Yo'nalish Uchun Interaktiv 3 Talik Mini CBT Simulyatori (`Landing.tsx`):
  * Ona tili: Milliy Sertifikat (BMB 2026) va Attestatsiya 2026; Ingliz tili: Cambridge IELTS Academic va CEFR Multi-level yo'nalishlarida 3 tadan haqiqiy formatdagi savollar.
  * Interaktiv qadam tugmalari (`[ ✓ 1 ] [ ✕ 2 ] [ Savol 3 ]`), bosilganda savolga erkin o'tish, bir zumda tahlil (yashil/qizil feedback), to'g'ri javobda konfetti animatsiyasi va tushuntirish matni.
  * 3-savoldan so'ng interaktiv ball kartochkasi (`3/3 To'g'ri 100%`), toifa/daraja prognozi, to'liq testga o'tish va `Qayta ishlash ↺` tugmalari.
- [x] Esse Mezonlari va Kartochka Balandligi Optimallashtirildi (`Landing.tsx`):
  * 12 ta BMB rasmiy mezonlari to'ri 4 ustunlik qatordan 6x2 ixcham to'rga (`repeat(6, 1fr)`) o'tkazildi, vertikal joy 45px ga tejaldi.
  * Detail panel minimal balandligi 110px qilib o'rnatildi, `.demo-card` ga `minHeight: 'auto'` va `overflow: 'visible'` berilib pastki qismdagi `#1. Tavsiya...` matni qirqilib qolishi to'liq bartaraf etildi.
- [x] Foydalanuvchi Ismini Formatlash Helperi (`formatDisplayName`):
  * `frontend/src/lib/api.ts` da `formatDisplayName(fullName, email)` yaratildi (masalan, "komiljon roziyev" -> "Komiljon Roziyev").
  * `UserNavDropdown.tsx` (profil nishoni va menyu) hamda `Landing.tsx` (mobil menyu) da to'liq joriy etildi.
- [x] AI Esse Baholash Qat'iy JSON Formati (`apps/essays/services.py`):
  * `grade_ielts_essay` funksiyasiga `response_format={"type": "json_object"}` parametri qo'shildi, markdown kod bloklari tufayli parser qulashi bartaraf etildi.
- [x] Test Taymeri va Dubl-Submit Himoyasi (`TakeTest.tsx`):
  * Taymer tugaganda (`remaining !== null && remaining <= 0`) avtomatik topshirish faqat test hali topshirilmagan bo'lsa (`!submittedRef.current`) ishga tushishi ta'minlandi.
- [x] CI/CD Deploy Himoyasi va Jonli Salomatlik Tekshiruvi (`.github/workflows/deploy.yml`):
  * Deploy workflow'iga `Verify Live Deployment Health (HTTP 200 OK)` qadami qo'shildi — deploydan so'ng `https://grandec.uz/healthz/` 60 soniya davomida tekshirilib, faqat 200 OK qaytganda workflow muvaffaqiyatli yakunlanadi.
- [x] Sifat Nazorati (QA Gate 100% PASS):
  * Frontend: `oxlint` 0 ta xato, `tsc -b && vite build` 0 ta xato bilan 2.38 soniyada muvaffaqiyatli yig'ildi.
  * Backend: `ruff check` 0 xato, `ruff format` 100% toza, `pytest` 31/31 ta test 100% PASS.

### 2.31. Server Kiberxavfsizlik Auditi, 5 000 so'mlik Starter Tarifi va 4 Talik Zamonaviy Pricing Grid
- [x] VPS Server Kiberxavfsizlik Auditi (Integrity & Security Inspection):
  * Docker konteynerlar tekshiruvi: Serverda FAQAT `grandec` (`lms-platform-prod-*`) va `bestway` (`education-*`, `bestway-prod-*`) konteynerlari ishlayotgani tasdiqlandi. Begona yoki noma'lum konteynerlar mutlaqo mavjud emas.
  * Tarmoq va ochiq portlar tekshiruvi: Tashqi dunyoga faqat 22 (SSH), 80/443 (Nginx) ochiq. Postgres (5432, 5433) va Redis (6379) faqat localhost yoki docker ichki tarmog'ida cheklangan. Begona shubhali portlar (3389, 8080, 9999, miner portlar) aniqlanmadi.
  * Jarayonlar va yuklama auditi: CPU bo'yicha hech qanday miner (`xmrig`, `kdevtmpfsi`) yoki ruxsatsiz skriptlar yo'q.
  * Doimiylik (Persistence & Cron) tekshiruvi: Ruxsatsiz crontab topshiriqlari yo'q, `/tmp` va `/var/tmp` kataloglari xavfsiz.
  * SSH kalitlari: Faqat `deploy@other-device` va `deploy@169.58.58.229` tasdiqlangan kalitlari mavjud.
  * Qat'iy izolyatsiya: `bestway` loyihasining barcha resurslari, portlari va konteynerlariga mutlaqo teginilmadi.
- [x] 4 Talik Yangi Tariflar Tizimi (`Starter`, `Bepul`, `PRO`, `PREMIUM`):
  * `Starter` (5 000 so'm / to'plam): 5 ta to'liq rasmiy Mock test, 3 ta rasmiy mezonli esse tahlili, kuniga 10 ta AI repetitor izohi, xatolar va zaif mavzular tahlili (`DAILY_QUOTA_MAP['starter'] = 10`).
  * `Bepul` (0 so'm / umrbod): Kuniga 1 ta matnli esse, 1 ta bepul rasmiy Mock test, kuniga 1 ta AI repetitor izohi, 1v1 Arena.
  * `PRO` (49 000 so'm / oy): Haftasiga 15 ta esse, kuniga 1 ta rasmiy Mock test, kunlik 50 ta AI repetitor so'rovi, barcha CBT testlar, qisqa kutish vaqti.
  * `PREMIUM` (89 000 so'm / oy): Cheksiz rasmli va matnli esse baholash, cheksiz barcha CBT va Mock testlar, 24/7 cheksiz AI repetitor, rasmiy PDF Sertifikat & Ustoz tekshiruvi, AI Speaking va OMR skaner.
- [x] Zamonaviy 4 Talik Responsive Pricing Grid (`Landing.tsx`, `Subscribe.tsx`, `Plans.tsx`):
  * `Landing.tsx` da 1240px kenglikdagi zamonaviy 4 ta kartochkali responsive to'r yaratildi.
  * Har bir kartochka o'ziga xos vizual identifikatsiyaga ega bo'ldi: Bepul (qat'iy obsidian shisha fon), Starter (zumrad yorug'lik va "⚡ YANGI" nishoni), PRO (oltin jilo va "🔥 ENG OMMABOP" nishoni), PREMIUM (binafsha-oltin VIP nur va nishon).
- [x] 3 Tilda To'liq Tarjimalar (`translations.json`):
  * `plan_starter_name`, `plan_starter_price`, `plan_starter_period`, `plan_starter_desc`, `plan_starter_f1` ... `plan_starter_f4`, `plan_starter_cta`, `plan_starter_badge` UZ, RU, EN tillarida 100% to'liq kiritildi.
- [x] Sifat Nazorati (QA Gate):
  * Frontend: `oxlint` 0 ta xato, `tsc -b && vite build` 0 ta xato bilan 4.30 soniyada muvaffaqiyatli yig'ildi.
  * Backend: `ruff check` 0 ta xato, `pytest` 26/26 ta test 100% PASS.


### 2.19. Ustozlar CRM, Admin Kvotalari, Ota-Onani Shaffof Nazorati, Click/Payme Chek OCR va AI Lug'at Generatori (Spaced Repetition)
- [x] 1-Modul: Admin Kvotalari va Ustoz Litsenziya Boshqaruvi:
  * `apps/accounts/models.py`: `TeacherProfile` modeli yaratildi (`pro_quota_balance`, `premium_quota_balance`). `User` modelida helper propertylar (`pro_quota_balance`, `premium_quota_balance`, `teacher_profile_obj`) kiritildi.
  * `POST /api/v1/panel/teachers/<id>/allocate-quota/`: Faqat Superadmin ustoz hisobiga PRO yoki PREMIUM kvotalarini biriktiradi.
  * `POST /api/v1/courses/groups/<group_id>/students/<student_id>/activate-quota/`: Ustoz o'z guruhidagi o'quvchiga 30 kunlik to'liq PRO yoki PREMIUM litsenziya biriktiradi; ustoz kvotasidan 1 ta kamayadi; kvota yetarli bo'lmasa 400 xatolik qaytariladi.
- [x] 2-Modul: Ustozlar Moliya CRM — Davomat, Kurs To'lovlari va Xulosa:
  * `apps/courses/models.py` & `apps/groups/models.py`: `GroupEnrollment` modeli (`monthly_fee`, `billing_cycle_day`, `last_payment_date`, `next_payment_due`, `payment_status` ['paid', 'due_soon', 'overdue', 'grace_period'], `parent_phone`, `parent_telegram_id`).
  * `record_payment(amount, extend_days=30)` va `update_status(today)` metodlari orqali to'lovlar sanasi va qarzdorliklar avtomatik boshqariladi.
  * `GET /api/v1/courses/groups/<group_id>/finance-summary/`: Guruhdagi umumiy o'quvchilar, yig'ilgan tushum, qarzdorlik, o'quvchilar to'lov ro'yxati va ustoz kvotalari.
  * `POST /api/v1/courses/groups/<group_id>/send-payment-reminders/`: [ 📢 Barcha qarzdorlarga eslatma yuborish ] 1-klikli tugma orqali Telegram xabarnomalari.
- [x] 3-Modul: Telegram Bot Integratsiyasi — Avto-Eslatmalar, Ota-Ona Nazorati va Chek OCR:
  * `apps/tuition/tasks.py`: `check_group_tuition_due_dates_task` Celery Beat taski — har kuni soat 10:00 da to'lov muddatiga 2 kun qolganda, to'lov kunida va muddat o'tganda talaba va uning ota-onasiga rasmiy eslatma yuboradi.
  * Ota-onalar "Shaffof Nazorat" tizimi: `ParentStudentRelation` va `GroupEnrollment.parent_telegram_id` ga to'lov va davomat xabarlari yetkaziladi.
  * `apps/payments/receipt_scanner.py`: Click va Payme to'lov cheki skrinshotlarini avtomatik OCR va Vision AI orqali tekshirish, summani va Trans ID ni aniqlash, o'quvchi to'lovini 30 kunga uzaytirish va ustozga bildirishnoma yuborish.
- [x] 4-Modul: AI Lug'at Generatori va Interval Takrorlash (Spaced Repetition):
  * `apps/vocabulary/`: `VocabularyPack` va `StudentWordMistake` modellari.
  * `apps/vocabulary/services/vocab_generator.py`: 50–60 ta inglizcha so'zdan 4 formatli mashq generatsiyasi (Multiple Choice, Spelling/Imlo, Eng ➔ Uzb, Uzb ➔ Eng).
  * Ebbinghaus "Unutish egri chizig'i" bo'yicha bot viktorinasi (`/vocab`): Talaba adashgan so'zlar bo'yicha Quiz-Poll yuboriladi; ketma-ket 3 marta to'g'ri topilsa `is_mastered = True` maqomiga o'tadi.
- [x] 5-Modul: Frontend UI/UX va Bot Menyulari:
  * `TeacherFinanceDashboard.tsx`: Moliyaviy KPI kartalari, qarzdorlar jadvali, 1-klikli ommaviy eslatma tugmasi, to'lovni tasdiqlash va litsenziya berish.
  * `TeacherVocabGenerator.tsx`: 50-60 ta so'z kiritish textarea, 4 xil formatdagi jonli preview tablari va guruhga vazifa qilib biriktirish.
  * `Groups.tsx`: Guruh a'zolari ro'yxatida har bir talaba yonida `[ ⚡ PRO ]` va `[ 👑 VIP ]` kvota tugmalari.
  * Bot buyruqlari: `/finance` (ustoz uchun CRM) va `/vocab` (o'quvchi uchun Spaced Repetition viktorinasi).
- [x] 6-Modul: QA Darvozasi, Sinov va Xavfsizlik:
  * `tests/test_crm_quota_vocab.py`: 10 ta yangi test 100% PASS.
  * Regressiya testlari: 13/13 test 100% PASS.
  * Frontend: `oxlint` 0 xato, `tsc -b && vite build` 0 xato bilan 4.31s da yig'ildi.
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

### 2.20. Test Builder 3.0 va To'liq Mobil UX Yangilanishi (Stage 4 Extension)
- [x] 1-Modul: Test Builder 3.0 (O'qituvchi Test Konstruktori):
  * 3 ta test yaratish rejimi:
    - Rejim 1 (Qo'lda kiritish): Savollarni alohida kiritish, ball va izohlar (`points`, `explanation`), savollarni ko'chirish (ChevronUp/ChevronDown), nusxalash (Duplicate) va bir xil variantlarni tekshirish (`duplicate_option`).
    - Rejim 2 (Smart Paste / Ommaviy kiritish): `Q1. ... A) ... ANSWER: B` (shuningdek `Javob: B`, `Kalit: B`, `Ответ: B`) formatlarini to'g'ridan-to'g'ri tanish, 10/20/30 savollik shablonlar.
    - Rejim 3 (Fayldan yuklash): CSV formatidagi strukturalangan savollarni yuklash, to'g'ri javoblarni aniqlash, xatoliklar va ogohlantirishlar ro'yxati hamda tasdiqlash dialogi.
  * 3 bosqichli vizard (Wizard): 1. Asosiy ma'lumotlar -> 2. Savollar tuzish va Jonli preview -> 3. Tekshiruv ro'yxati, 1-klikli muammoga sakrash, qoralama saqlash, nashr qilish va biriktirish.
  * Test Banki (`TeacherStudio.tsx`): Qidiruv, status va fan filtrlari, test nusxasini olish (`POST /duplicate/`), qoralamani o'chirish (`DELETE /tests/<id>/`), CSV eksport (`GET /export/`) bilan formula inyeksiyasidan himoya (`safe_cell`).
  * Item Analysis & Baholash: Jami biriktirilgan, topshirilgan, topshirilmagan va tekshiruv kutilayotganlar hisob-kitobi. Ball 0.0 ni kutilayotgan maqom bilan adashtirmaslik (`is_pending: true`).
- [x] 2-Modul: To'liq Mobil UX Yangilanishi (3.0):
  * Responsive dizayn: 320px–430px mobil, 768px planshet va desktop ekranlarda to'liq moslashuvchanlik.
  * Sensor ekranlar uchun standartlar: Barcha tugma va inputlar uchun kamida 44x44px touch targetlar.
  * Mobil Test Builder: Test tuzishda qulay sticky boshqaruv paneli (Save / Next / Publish), safe-area-inset-bottom qo'llab-quvvatlovi.
  * Mobil Student Test Runner (`TakeTest.tsx`): Pastki navigatsiya paneli (Bottom bar), savollar palitrasi (Bottom sheet), qulay tanlov variantlari (min-height: 48px), tarmoq uzilishlariga chidamli autosave.
  * Telegram Mini App (TMA): Mavzu ranglari va viewport sinxronizatsiyasi, uzluksiz avtorizatsiya va moslashuvchan pastki menyu.
- [x] 3-Modul: QA va Regressiya Sinovlari:
  * Backend: 64 ta testdan 63 tasi muvaffaqiyatli o'tdi (1 ta SQLite muhitida Postgres lock testi o'tkazib yuborildi), 0 ta xato.
  * `python manage.py check`: 0 ta xato.
  * Frontend: 24/24 ta test 100% PASS, `npm run build` (`tsc -b && vite build`) toza yakunlandi.
  * Zero AI Attribution: Barcha o'zgarishlar `Komiljon Roziyev <kruziyev0@gmail.com>` nomidan rasmiylashtirildi.

## 3. GRANDEC NEXT 7.0 — Integration & Product Evolution
- [x] **PR #145 To'liq Integratsiyasi (6.3 Release)**:
  * PR #145 muvaffaqiyatli `main` ga birlashtirildi (Merge commit: `48c404bc2fff3a29833bcb3d7c3fb4c55cab824b`).
  * GitHub CI, Security va Build barcha 7 ta tekshiruv 100% yashil o'tdi.
  * PR #134 dagi bir martalik havola xavfsizlik tuzatishlari to'liq kiritilgan holda avtomatik merged maqomida yopildi.
  * Yangi toza rivojlanish tarmog'i ochildi: `feat/grandec-next-7`.
- [x] **Teacher Workspace 7.0**:
  * Tezkor savol yaratish (Starter Generator): `blankMcqBlock` orqali 10, 20, 30 va 40 savollik bo'sh bloklarni bir zumda qo'shish tugmalari.
  * Smart Paste kengaytmasi: 10, 20 va 30 savollik namunaviy shablonlar (Darslik testi, Milliy sertifikat/Attestatsiya).
  * AnswerMatrix takomillashtirildi: Barcha kalitlarni 1-klikda tozalash (Clear All) va tezkor boshqaruv.
- [x] **Student Workspace 7.0**:
  * Universal toifa filtrlari: `topic_test` (Mavzuli testlar), `attestation`, `milliy`, `full_mock`, `classroom_quiz` (Darslik testlari), `adabiyot`, `ielts`, `multilevel`.
  * Kartalar vizualizatsiyasi: Mavzuli, Full Mock, Attestatsiya, Milliy sertifikat nishonlari; `Cheklovsiz` (Untimed) ko'rsatkichi; darslik a'zolari uchun `Guruh testi (Bepul)` ko'rinishi.
- [x] **Telegram Mini App & Group Bot 7.0**:
  * TMA Testlar ro'yxatida xavfsizlik: `visible_tests` orqali faqat ruxsat etilgan testlar ko'rsatilishi kafolatlandi, guruh testlari boshqalarga ko'rinmaydi.
  * TMA Test kartalarida `is_timed`, toifa nishoni va `Cheklovsiz` vaqt ko'rsatkichi qo'shildi.
- [x] **Xalqaro Tarjima (i18n) Pariteti**:
  * `frontend/src/i18n/translations.json` ga barcha 3 ta til (`uz`, `ru`, `en`) bo'yicha 13 ta yangi kalit qo'shildi (har bir tilda 3384 tadan kalit).
- [x] **QA & Xavfsizlik Darvozasi**:
  * `tests/test_tma_tests_access_policy_7.py`: 3 ta yangi regressiya testi 100% PASS.
  * Frontend: `oxlint` 0 ta xato, 0 ta ogohlantirish (188 ta fayl); `tsc -b && vite build` toza yig'ildi (0 xato).
  * Regressiya: 28 ta frontend unit testi, 26 ta classroom/telegram backend testi to'liq PASS.
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

## 4. GRANDEC NEXT 7.1 — Release Recovery & Product Hardening
- [x] **Release Pipeline Recovery (Docker Buildx & GHCR)**:
  * PR #147 (`fix/build-cache-resilience`) yaratildi: GHA Cache API 504 Gateway Timeout muammosi bartaraf etildi.
  * `cache-to` rejimi `max` dan `min` ga o'tkazilib, gigabaytlik keraksiz qatlamlar uzatilishining oldi olindi.
  * Kesh eksporti uzilishlariga qarshi zaxira mexanizmi (`fallback without cache-to`) joriy etildi: kesh yozishdagi vaqtinchalik xatoliklar asosiy imij yig'ilishi va push bo'lishini to'xtatmaydi.
  * `docker buildx imagetools inspect` orqali GHCR imiji mavjudligi va verifikatsiyasi tekshirilishi qo'shildi.
  * Qo'lda chaqiriladigan `workflow_dispatch` uchun commit CI'dan o'tganligini tekshiruvchi guard o'rnatildi.
- [x] **TMA 7.0 Kesh Auditi va Xavfsizligi**:
  * `apps/telegram_app/views.py` da foydalanuvchi holati imzosi (`state_sig`: guruh a'zoliklari, vazifalar, PRO obuna va global versiya) kiritildi.
  * Guruhdan o'quvchi chiqarilganda yoki test arxivlanganda eskigan (stale) maxfiy test metama'lumotlari darhol yo'qolishi kafolatlandi (0ms stale window).
  * `apps/tests/models.py` da test saqlanganda yoki arxivlanganda `tma_tests_global_version` oshirilib, barcha foydalanuvchilar keshi bir zumda yangilanishi ta'minlandi.
  * `tests/test_tma_tests_access_policy_7.py`: 5/5 test 100% PASS.
- [x] **Teacher Studio Qoralama Tiklash (Draft Recovery)**:
  * `TeacherStudioEditor.tsx` da `localStorage` orqali uzluksiz qoralama saqlash va brauzer yopilganda qayta tiklash (Draft Recovery Banner) qo'shildi.
  * React lazy state initializer orqali oxlint ogohlantirishlari 0 ga tushirildi.
  * 4 ta yangi tarjima kaliti kiritildi (jami 3,388 kalit, 100% paritet).
- [x] **QA & Yetkazib Berish**:
  * 28/28 frontend unit testlari, 4/4 tarjima testlari, 5/5 TMA testlari PASS.
  * `oxlint` 0 xato/ogohlantirish, `tsc -b && vite build` toza yig'ildi (15.6s).
  * Mualliflik: `Komiljon Roziyev <kruziyev0@gmail.com>` (Zero AI attribution).

## 5. Jarayonda
- PR #146 ni yangilash va GitHub Actions tekshiruvlarini kuzatish.

---

## 6. Keyingi qadamlar
- O'qituvchi va o'quvchi interfeyslarining yakuniy brauzer sinovlarini olib borish.


