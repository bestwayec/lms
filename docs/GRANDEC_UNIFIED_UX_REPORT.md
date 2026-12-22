# GRANDEC unified UX — hisobot (draft PR)

Baza: `origin/main` = `91a5216` (#152 merge). Branch: `claude/confident-curie-wf56db`
(sessiya faqat shu branchga push qila oladi; topshiriqdagi `feat/grandec-unified-ux` nomi
o‘rniga ishlatildi). Local o‘zgarishlar va worktree yo‘q edi, drift yo‘q (HEAD = origin/main).

Barcha tekshiruvlar **lokal real backend** bilan: Django (`config.settings.e2e`, SQLite) +
Vite dev server, `seed_e2e_journey` foydalanuvchilari va 5 fan bo‘yicha fixture testlar.
Mock yo‘q, lekin **Telegram qurilmasi, staging va real to‘lov ishlatilmadi** — pastda
"Qolgan bloklar".

## 1. Uchta skrinshot regressiyasi

| # | Muammo | Ildiz sabab (dalil) | Tuzatish | Qayta tekshiruv |
|---|---|---|---|---|
| A1 | "Server kutilmagan javob qaytardi (JSON emas)" | Frontend uchta joyda `/api` prefiksisiz yo‘lga so‘rov yuborardi: `ParentMonitoringCard` → `/parents/relation/` (Profil sahifasi), Turnirlar → `/tournaments/…`, guruh vedomosti 404’da `/v1/school/...` ga qayta urinardi. Prod nginx (`nginx-ssl.conf`) `/api/` dan tashqaridagi hamma yo‘lga SPA `index.html` (200 text/html) beradi. Lokal reproduksiya: `GET /parents/relation/ → 200 text/html`. | Yo‘llar `/api/v1/...`; `/v1` fallback olib tashlandi; `api()` API bo‘lmagan yo‘lni rad etadi, `/login`ga redirect bo‘lgan javobni sessiya tugashi deb ko‘radi; Groups’da "Qayta urinish" tugmasi, forma qiymati saqlanadi, guruh yaratishda barqaror idempotency kaliti. Unit test manba kodidagi barcha `api('/...')` literal yo‘llarni tekshiradi. | 45 ta rol×sahifa (student/teacher/center admin/platform admin) 390 px: 0 ta HTML/4xx/5xx API javobi, 0 px gorizontal overflow. |
| A2 | Bot `/start` umumiy xato | Eski (tasdiqlanmagan) Telegram bog‘lanishli foydalanuvchida `get_or_create_telegram_user` → `TelegramIdentityUnverified` → `"Xatolik yuz berdi"`; join-link esa "avval /start" deb aylanma qilardi. Salomlashuv Markdown’da ism escape qilinmagan (`*`/`_` → Telegram BadRequest). | Holat klassifikatsiyasi (new / unverified / inactive / ok) hech narsa yaratmasdan; unverified → `/profile`dagi tasdiqlangan bog‘lash oqimiga tugma; inactive → izoh; HTML + `html.escape`; `test_<id>` deep link faqat `visible_tests` bo‘yicha ochiq testni ko‘rsatadi, `SITE_URL` ishlatadi. | `tests/test_bot_start_regressions.py` (8 ta ssenariy). |
| A3 | Admin test o‘chirish oynasi kontrasti | Modal/jadval qisman qattiq ranglarda; 1366 px’da 6 ta emoji-tugma sarlavha ustunini har so‘zda uzardi; fan xom kod (`uzbek`); dark’dagi xavfli tugma past kontrast; KPI raqamlari light’da 2.2–2.5:1. | Semantic tokenlar, "Savollar" + ⋯ menyu, telefonda kartochka, xavfli bulk tasdiq `danger`, matnlar uz/ru/en. | In-page WCAG audit: modal 0 xato (light/dark × 1366/360). |

## 2. Dizayn tizimi va kanallar

* `frontend/src/styles/grandec-tokens.css` — prototip palitrasi (jadvaldagi qiymatlar) mavjud
  semantic tokenlarga ulandi; barcha matn/fon juftliklari AA.
* Topilgan tizimli sabablar: aniqlanmagan CSS o‘zgaruvchilar (`--card-bg`, `--text`, `--primary`…)
  light’da navy fallback’ga tushardi; `!important` li eski `text-amber-*` shim pastki
  layer’da bo‘lib barcha `dark:` variantlarini yengardi; ~350 inline accent rang; global
  `html.light h1 {color:#0f172a}` kontekstli sarlavhalarni bosardi.
* Humo brendi (`Brand` komponenti): sidebar, mobil topbar, drawer, login/register/reset,
  verify, TMA header; 72/144 px derivativlar (4–24 KB) — asl `logo-mark.png` (543 KB) joyida.
* Landing prototip tartibida: taklif + test namunasi → 5 fan → yo‘nalishlar → tariflar
  (`/api/v1/billing/plans/`, Stars narxi bilan) → FAQ → real sharhlar (bo‘lsa).
* TMA: Telegram theme params saqlangan holda GRANDEC accentlari, header’da Humo, 320 px’da
  nav yorliqlari kesilmaydi.
* Imtihon (web): yuqori/pastki panel, chiqish oynasi, palitra, tanlangan javob — token.
* Deep link: `ProtectedRoute` endi `/login?next=<sahifa>`; `safeNext` faqat ichki yo‘l.

Kontrast auditi (`contrast.js`, ko‘rinadigan barcha matn, effektiv fon):
**120 ta sahifa × tema × kenglik tekshiruvi — 0 xato** (landing, login, TMA, 10 student,
6 teacher, 9 admin, center admin sahifalari; light/dark; 360 va 1366 px).
Landing 320/360/390/430/768/1024/1366/1440 px — overflow 0.

## 3. Besh fan: web, bot chat, Mini App

| Fan | Web (390 px, real API) | Bot chat (server attempt) | Web → bot resume | Mini App |
|---|---|---|---|---|
| Ingliz tili | `/english-exam/:id` ochiladi, xatosiz, overflow 0 (light/dark) | ✓ test | ✓ test | TMA testlar ro‘yxati ✓ (emulyatsiya) |
| Kimyo | start → save-answer 200 → submit 200 → `/results/:id` | ✓ | ✓ | ro‘yxat ✓ |
| Biologiya | ✓ (dark) | ✓ | ✓ | ✓ |
| Huquq | ✓ | ✓ | ✓ | ✓ |
| Ona tili | ✓ (dark) | ✓ | ✓ | ✓ |

Bot: eski "Chat Quiz" testlarni auditoriya/huquq siyosatisiz ro‘yxatlar, ID bo‘yicha istalgan
testni (guruh/PRO) ochar va holatni bot xotirasida saqlardi. Yangi
`apps/notifications/bot/chat_test.py` web servislarini ishlatadi: `visible_tests`,
`QuotaService` + `StartAttemptService`, `SaveAnswerService`, `SubmitAttemptService`
(deterministik idempotency kaliti), `AttemptDetailSerializer` (tartib, saqlangan javoblar,
kalitsiz). `tests/test_bot_chat_test_flow.py`: har fan bo‘yicha bitta Result, web→bot
davom ettirish, kech callback + ikki marta submit, guruh testi yashirin, begona attempt
yopiq, tasdiqlanmagan bog‘lanish.

Paywall: kimyo/biologiya/huquq testida "Ona tili mock testlar" yozilardi — fan bo‘yicha perklar.

## 4. Billing / Telegram Stars

Mavjud implementatsiya (payload/valyuta/summa/narx o‘zgarishi, charge ID bo‘yicha
idempotentlik, `/paysupport`) saqlandi. Qo‘shildi: pre-checkout’da to‘lovchi buyurtma egasi
bo‘lishi shart (forward qilingan invoice boshqa hisobdan to‘lanmaydi) + test.

## 5. Tezlik (lab, mobil profil)

412×823, CPU 4× sekin, ~1.6 Mbps / 150 ms, cache o‘chirilgan, production build, gzip,
3 ta yurish medianasi. Field (CrUX) ma’lumoti yo‘q — bular **lab o‘lchovi**.

| Sahifa (rol) | LCP oldin → keyin | CLS | Transfer KB | So‘rovlar |
|---|---|---|---|---|
| `/` landing (mehmon) | 3028 → **2468 ms** | 0 → 0 | 970 → **342** | 23 → 25 |
| `/tma` | 3596 → 3292 | 0 | 427 → 341 | 20 → 23 |
| `/dashboard` (talaba) | 4604 → 3692 | 0 | 1133 → 516 | 36 → 38 |
| `/tests` (talaba) | 3516 → 3168 | 0 | 964 → 347 | 28 → 30 |
| `/groups` (talaba) | 3340 → 2824 | 0 | 964 → 347 | 23 → 25 |
| `/panel/tests` (admin) | 3132 → 2708 | **0.286 → 0.005** | 955 → 338 | 19 → 21 |

Asosiy sabablar: 531 KB logotip 34–40 px’da; Google Identity skripti (~270 KB) har sahifada
(endi faqat Google login sozlangan bo‘lsa, talab bo‘yicha); ishlatilmagan Inter shrifti;
KPI qatori yuklanganda siljish. Talaba dashboard LCP hali 2.5 s’dan yuqori (asosiy JS
chunk + 7 ta API) — keyingi ish.

## 6. Testlar (shu commitda)

* Backend: `python manage.py check` ✓; `makemigrations --check` ✓ (migratsiya yo‘q);
  pytest SQLite **2078 passed**, 14 skipped (PG-only); PostgreSQL 16 **2093 passed, 0 skipped** (row-lock testlari bilan); `ruff check .` ✓.
* Frontend: `tsc -b` ✓, `oxlint` ✓ (0 warning), `npm test` **39/39**, `npm run build` ✓.
* Real-backend Playwright skriptlari (scratch): rol×sahifa crawl, kontrast auditi, 5 fan
  web oqimi, TMA, landing kengliklari, perf.

## 7. Qolgan bloklar (aniq)

1. **Telegram native**: real Android/iOS Telegram’da bot va Mini App smoke qilinmadi
   (qurilma yo‘q) — Mini App faqat brauzer emulyatsiyasida, Telegram initData’siz sessiya
   token bilan.
2. **Stars sandbox / real to‘lov**, staging merchant, staging loglari — kirish yo‘q.
3. **Bot avatar**: Humo aktivini BotFather’da o‘rnatish release handoff’da (`frontend/public/logo-mark.png`).
4. Prompt’dagi kattaroq mahsulot ishlari bu PR’ga kirmadi: kursxona "Darslar/Topshiriqlar"
   tablari va kurs modeli, Smart Builder qayta dizayni, PRO katalog boshqaruvi UI,
   entitlement holatlari yagona servisi, test ro‘yxatida fan/muallif/markaz filtrlari.
5. `TestDetail` rejim tanlash oynasi matni qisman inglizcha (i18n’ga ko‘chirilmagan).
6. Talaba dashboard LCP (3.7 s lab) — route-level split va API birlashtirish kerak.

## 8. Rollback

Faqat frontend + bot kodi, migratsiya yo‘q. Rollback = oldingi image tag
(`deploy.yml` workflow_dispatch, `sha-91a5216…`). Ma’lumot o‘zgarishi yo‘q.
