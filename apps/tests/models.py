"""
Tests app — Test, Question, Choice, StudentAnswer, TestAttempt.

This is the heart of the platform. Key design decisions:

    1. TestAttempt is separate from TestAttemptAnswer so that partial saves
       (auto-save during a timed test) can be written row-by-row without
       locking the whole attempt.

    2. `time_limit_minutes` lives on the Test model, not on Attempt —
       an instructor sets the limit once; every attempt enforces it.

    3. `correct_answer` on Question is the *authoritative* answer.
       The student's picked option is stored in StudentAnswer. This
       decoupling means we can regrade or adjust scoring later.

    4. `points` on Question allows weighted scoring — a harder question
       can be worth more than a simple recall one.
"""

from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


# ---------------------------------------------------------------------------
# Test (quiz / exam)
# ---------------------------------------------------------------------------
class Test(models.Model):
    """
    A time-bound test that students can attempt.

    Relationships:
        course    — which course this test belongs to (optional: standalone).
        module    — optionally scoped to a specific module.
        questions — ordered set of questions (M2M through position).

    `time_limit_minutes`  — 0 means no time limit.
    `max_attempts`        — how many times a student can retake (0 = unlimited).
    `pass_percentage`     — minimum % to pass (used for certificate eligibility).
    """

    __test__ = False

    class Difficulty(models.TextChoices):
        EASY = "easy", _("Oson")
        MEDIUM = "medium", _("O'rta")
        HARD = "hard", _("Qiyin")

    class Status(models.TextChoices):
        DRAFT = "draft", _("Qoralama")
        REVIEW = "review", _("Ko'rib chiqilmoqda")
        PUBLISHED = "published", _("E'lon qilingan")
        ARCHIVED = "archived", _("Arxivlangan")

    class ScoringType(models.TextChoices):
        STANDARD = "STANDARD", _("Standart (Teng balli)")
        RASCH_DYNAMIC = "RASCH_DYNAMIC", _("Rasch (Dinamik qiyinlik)")

    scoring_type = models.CharField(
        _("baholash turi"),
        max_length=20,
        choices=ScoringType.choices,
        default=ScoringType.RASCH_DYNAMIC,
        db_index=True,
    )
    enable_rash = models.BooleanField(
        _("RASH baholash yoqilgan"),
        default=False,
        db_default=False,
        db_index=True,
    )

    class ExamType(models.TextChoices):
        GENERAL = "general", _("Umumiy test")
        IELTS_ACADEMIC = "ielts_academic", _("IELTS Academic")
        IELTS_GENERAL = "ielts_general", _("IELTS General")
        CEFR_MULTILEVEL = "cefr_multilevel", _("CEFR Multi-level (BMB)")
        NATIONAL_CERT = "national_cert", _("Milliy sertifikat (Ona tili)")
        TOPIC_PRACTICE = "topic_practice", _("Mavzuli mashq")

    exam_type = models.CharField(
        _("imtihon turi"),
        max_length=30,
        choices=ExamType.choices,
        default=ExamType.GENERAL,
        db_index=True,
    )
    topic_slug = models.SlugField(
        _("mavzu kodi"),
        max_length=100,
        blank=True,
        default="",
        db_default="",
        db_index=True,
        help_text=_("Mavzuli test to'plami tegishli bo'lgan kanonik mavzu kodi (masalan: fonetika, sintaksis)."),
    )
    class AssessmentCategory(models.TextChoices):
        TOPIC_TEST = "topic_test", _("Mavzulashtirilgan test")
        ATTESTATION = "attestation", _("Attestatsiya tayyorgarligi")
        FULL_MOCK = "full_mock", _("Full Mock")
        NATIONAL_CERT = "national_cert", _("Milliy sertifikat practice")
        CLASSROOM_QUIZ = "classroom_quiz", _("Oddiy sinf testi")

    assessment_category = models.CharField(
        _("baholash toifasi"),
        max_length=30,
        choices=AssessmentCategory.choices,
        default=AssessmentCategory.CLASSROOM_QUIZ,
        db_index=True,
        help_text=_(
            "Imtihon formati: mavzulashtirilgan, attestatsiya, full mock, milliy sertifikat yoki oddiy sinf testi."
        ),
    )
    subject = models.CharField(
        _("fan / yo'nalish"),
        max_length=20,
        choices=[
            ("uzbek", _("Ona tili va adabiyot")),
            ("english", _("Ingliz tili (IELTS & Multi-level)")),
            ("biology", _("Biologiya (Milliy sertifikat & DTM)")),
            ("chemistry", _("Kimyo (Milliy sertifikat & DTM)")),
            ("law", _("Huquqshunoslik (Yurisprudensiya & Konstitutsiya)")),
        ],
        default="uzbek",
        db_index=True,
    )
    title = models.CharField(_("sarlavha"), max_length=255)
    description = models.TextField(_("tavsif"), blank=True)
    course = models.ForeignKey(
        "courses.Course",
        on_delete=models.CASCADE,
        related_name="tests",
        verbose_name=_("kurs"),
    )
    module = models.ForeignKey(
        "courses.Module",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tests",
        verbose_name=_("modul"),
    )

    # -- Scoring & timing -----------------------------------------------------
    time_limit_minutes = models.PositiveIntegerField(
        _("vaqt cheklovi (daqiqa)"),
        default=0,
        help_text=_("0 = cheksiz vaqt."),
    )
    available_from = models.DateTimeField(
        _("boshlanish vaqti (ochilish)"),
        null=True,
        blank=True,
        help_text=_("Rejalashtirilgan ochilish vaqti (ushbu vaqtdan oldin test yechib bo'lmaydi)."),
    )
    available_until = models.DateTimeField(
        _("tugash vaqti (yopilish)"),
        null=True,
        blank=True,
        help_text=_("Test topshirishning oxirgi muddati (deadline)."),
    )
    scoring_profile = models.ForeignKey(
        "ExamScoringProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tests",
        verbose_name=_("skoring profili"),
        help_text=_(
            "Milliy imtihonlar uchun bog'langan konfiguratsiya. Bo'sh = legacy."
        ),
    )
    max_attempts = models.PositiveIntegerField(
        _("maksimal urinishlar"),
        default=1,
        help_text=_("0 = cheksiz urinishlar."),
    )
    pass_percentage = models.PositiveIntegerField(
        _("o'tish foizi (%)"),
        default=60,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    difficulty = models.CharField(
        _("qiyinlik darajasi"),
        max_length=10,
        choices=Difficulty.choices,
        default=Difficulty.MEDIUM,
    )

    # -- State ----------------------------------------------------------------
    status = models.CharField(
        _("holat"),
        max_length=12,
        choices=Status.choices,
        default=Status.PUBLISHED,
        db_index=True,
        help_text=_(
            "Qoralama — o'quvchilarga ko'rinmaydi; E'lon qilingan — ochiq; Arxivlangan — yashirin."
        ),
    )
    is_active = models.BooleanField(_("faolmi"), default=True)
    show_results_immediately = models.BooleanField(
        _("natijani darhol ko'rsatish"),
        default=True,
        help_text=_("Topshirgandan keyin natijani ko'rsatish."),
    )
    shuffle_questions = models.BooleanField(
        _("savollarni aralashtirish"),
        default=False,
    )
    shuffle_choices = models.BooleanField(
        _("variantlarni aralashtirish"),
        default=True,
    )
    shuffle_options = models.BooleanField(
        _("variantlarni deterministik aralashtirish"),
        default=False,
        db_default=False,
        help_text=_("Har bir urinish uchun deterministik variantlar tartibi (Anti-Cheat Lite)."),
    )
    max_tab_switches = models.PositiveSmallIntegerField(
        _("maksimal tab almashish chegarasi"),
        null=True,
        blank=True,
        help_text=_("Ixtiyoriy proktor chegarasi (masalan 3 yoki 5); bo'sh bo'lsa avto-topshirish yo'q."),
    )
    mock_code = models.CharField(
        _("mock kodi"),
        max_length=32,
        blank=True,
        null=True,
        unique=True,
        db_index=True,
        help_text=_(
            "O'quvchilar tezkor ulanishi uchun unikal kod (masalan: #MOCK-401)"
        ),
    )
    audio_url = models.CharField(
        _("Listening audio URL"),
        max_length=500,
        blank=True,
        default="",
        help_text=_("Listening testi uchun audio fayl manzili."),
    )
    is_strict_mode = models.BooleanField(
        _("Strict Exam Mode (Anti-Cheat)"),
        default=False,
        help_text=_(
            "Yoqilsa, o'quvchi oynadan chiqsa ogohlantiriladi va 3-urinishda test yakunlanadi."
        ),
    )
    strict_anti_cheat = models.BooleanField(
        _("qat'iy anti-cheat nazorati"),
        default=False,
        help_text=_("Vkladkani almashtirish yoki minimallashtirishni taqiqlash (3-ogohlantirishda avto-yakunlash)."),
    )

    class AccessType(models.TextChoices):
        PUBLIC = "PUBLIC", _("Ommaviy")
        PRO_ONLY = "PRO_ONLY", _("Faqat PRO")
        STUDENTS_ONLY = "STUDENTS_ONLY", _("Faqat o'quvchilarim")

    class AudienceMode(models.TextChoices):
        GROUP_ONLY = "GROUP_ONLY", _("Faqat guruh (Classroom)")
        GROUP_AND_SUBSCRIBERS = "GROUP_AND_SUBSCRIBERS", _("Guruh va obunachilar (PRO/Premium)")
        SUBSCRIBERS_ONLY = "SUBSCRIBERS_ONLY", _("Faqat obunachilar (PRO/Premium)")
        PUBLIC_FREE = "PUBLIC_FREE", _("Barcha uchun bepul")

    access_type = models.CharField(
        _("kirish huquqi"),
        max_length=20,
        choices=AccessType.choices,
        default=AccessType.PUBLIC,
        db_index=True,
    )
    audience_mode = models.CharField(
        _("auditoriya rejimi"),
        max_length=30,
        choices=AudienceMode.choices,
        default=AudienceMode.PUBLIC_FREE,
        db_index=True,
        help_text=_("Testning tarqatish auditoriyasi va obuna siyosati."),
    )
    is_free = models.BooleanField(
        _("bepul / demo testmi"),
        default=False,
        db_default=False,
        db_index=True,
        help_text=_("Faqat admin/ustoz tomonidan bepul yoki demo sifatida ochilgan testlar."),
    )
    assigned_group = models.ForeignKey(
        "courses.StudentGroup",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_tests",
        verbose_name=_("biriktirilgan guruh"),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_tests",
        verbose_name=_("yaratuvchi"),
    )
    assigned_teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_teacher_tests",
        verbose_name=_("biriktirilgan ustoz"),
        help_text=_("Test biriktirilgan ustoz (bonus banner va o'qituvchi hisobotlari uchun)."),
    )
    auto_archive_on_completion = models.BooleanField(
        _("barcha topshirgach avto-arxivlash"),
        default=False,
        help_text=_("Guruhdagi barcha o'quvchilar testni ishlab bo'lgach (yoki 24 soat o'tgach) avtomatik arxivlanadi."),
    )
    access_pin = models.CharField(
        _("kirish PIN kodi"),
        max_length=10,
        blank=True,
        default="",
        help_text=_("Ixtiyoriy 4 xonali PIN kod."),
    )
    content_version = models.PositiveIntegerField(
        _("kontent versiyasi"),
        default=1,
        db_default=1,
        help_text=_("Savol/matn/audio tuzilmasi o'zgarganda oshiriladigan versiya."),
    )
    is_keyless = models.BooleanField(
        _("kalitsiz shablonmi"),
        default=False,
        db_default=False,
        help_text=_("To'g'ri javob kalitlari kiritilmagan shablon testlar nashr qilinmaydi."),
    )
    spec_version = models.CharField(
        _("spetsifikatsiya versiyasi"),
        max_length=32,
        blank=True,
        default="",
        db_default="",
    )
    linked_essay_topic = models.ForeignKey(
        "essays.EssayTopic",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="linked_tests",
        verbose_name=_("biriktirilgan esse mavzusi"),
        help_text=_("Ixtiyoriy: Ona tili BMB test + esse yagona imtihon oqimi uchun."),
    )

    # -- Meta -----------------------------------------------------------------
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)

    class Meta:
        verbose_name = _("Test")
        verbose_name_plural = _("Testlar")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["course"], name="idx_test_course"),
            models.Index(fields=["is_active"], name="idx_test_active"),
            models.Index(
                fields=["subject", "is_active"], name="idx_test_subject_active"
            ),
        ]

    def __str__(self) -> str:
        return self.title

    @staticmethod
    def counted_questions_q() -> models.Q:
        """Questions a student sees as "N savol" (for Count(filter=...)).

        Speaking prompts are never counted; in CEFR Multi-level the Writing
        tasks are not counted either — "70 savol" means the L/R items.
        """
        return ~models.Q(questions__question_type="SPEAKING_PROMPT") & ~(
            models.Q(exam_type="cefr_multilevel") & models.Q(questions__question_type="written")
        )

    @property
    def total_questions(self) -> int:
        # When the queryset annotates total_questions (TestListView),
        # Django sets it via the property setter below — return that
        # annotated value instead of firing an extra COUNT query.
        if hasattr(self, "_annotated_total_questions"):
            return self._annotated_total_questions  # type: ignore[attr-defined]
        excluded = ["SPEAKING_PROMPT"]
        if self.exam_type == self.ExamType.CEFR_MULTILEVEL:
            excluded.append("written")
        return self.questions.exclude(question_type__in=excluded).count()

    @total_questions.setter
    def total_questions(self, value: int) -> None:
        self._annotated_total_questions = int(value)  # type: ignore[attr-defined]

    @property
    def total_points(self) -> int:
        """Sum of all question point values."""
        return self.questions.aggregate(total=models.Sum("points"))["total"] or 0

    @property
    def has_time_limit(self) -> bool:
        return bool(self.time_limit_minutes and self.time_limit_minutes > 0)

    @property
    def is_timed(self) -> bool:
        return self.has_time_limit

    @property
    def is_scheduled(self) -> bool:
        return bool(self.available_from or self.available_until)

    @property
    def access_code(self) -> str:
        """Alias for mock_code to maintain API parity with OMR sheet readers."""
        return self.mock_code or ""

    def save(self, *args, **kwargs) -> None:
        """Keep legacy `is_active` and `strict_anti_cheat` in sync and invalidate caches."""
        if self.strict_anti_cheat:
            self.is_strict_mode = True
        elif self.is_strict_mode:
            self.strict_anti_cheat = True
        self.is_active = self.status == self.Status.PUBLISHED
        super().save(*args, **kwargs)
        try:
            from django.core.cache import cache

            cache.delete("tma_tests_active_v1")
            if self.pk:
                cache.delete(f"grandec:mock_leaderboard_v1:{self.pk}")
            try:
                cache.incr("tma_tests_global_version")
            except Exception:
                cache.set("tma_tests_global_version", 2, timeout=None)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# ExamSection  (Milliy Sertifikat bo'limi: Reading / Language / ...)
# ---------------------------------------------------------------------------
class ExamSection(models.Model):
    """
    Configurable exam section inside a Test.

    Sections are optional: ordinary tests without sections keep working
    (their questions simply have section=NULL). Codes are free text so new
    exam layouts never require code changes; the four constants below are
    the conventional Milliy Sertifikat sections.
    """

    READING = "READING"
    LISTENING = "LISTENING"
    LANGUAGE = "LANGUAGE"
    LITERATURE = "LITERATURE"
    WRITING = "WRITING"

    test = models.ForeignKey(
        Test,
        on_delete=models.CASCADE,
        related_name="sections",
        verbose_name=_("test"),
    )
    name = models.CharField(_("bo'lim nomi"), max_length=120)
    code = models.CharField(
        _("bo'lim kodi"),
        max_length=20,
        help_text=_("Masalan: READING, LISTENING, LANGUAGE, LITERATURE, WRITING."),
    )
    audio_url = models.CharField(
        _("bo'lim audio URL"),
        max_length=500,
        blank=True,
        default="",
    )
    order = models.PositiveIntegerField(_("tartib"), default=0)
    stimulus_ref = models.CharField(
        _("stimulus identifikatori"),
        max_length=80,
        blank=True,
        default="",
        db_default="",
        db_index=True,
    )
    duration_minutes = models.PositiveIntegerField(
        _("bo'lim vaqti (daqiqa)"),
        default=0,
        help_text=_("0 = testning umumiy vaqti ishlatiladi."),
    )
    weight = models.DecimalField(
        _("vazn koeffitsiyenti"),
        max_digits=5,
        decimal_places=2,
        default=1,
        help_text=_("Agregat ballda bo'lim vazni (konfiguratsiya; rasmiy emas)."),
    )

    class Meta:
        verbose_name = _("Imtihon bo'limi")
        verbose_name_plural = _("Imtihon bo'limlari")
        ordering = ["order"]
        indexes = [
            models.Index(fields=["test", "order"], name="idx_section_test_order"),
        ]

    def __str__(self) -> str:
        return f"{self.test.title} — {self.name}"


# ---------------------------------------------------------------------------
# ReadingPassage  (bitta matn — bir nechta savol)
# ---------------------------------------------------------------------------
class ReadingPassage(models.Model):
    """
    First-class reading passage. One passage serves many questions of any
    type; the passage text is stored once and referenced, never duplicated
    into every question.
    """

    test = models.ForeignKey(
        Test,
        on_delete=models.CASCADE,
        related_name="passages",
        verbose_name=_("test"),
    )
    section = models.ForeignKey(
        ExamSection,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="passages",
        verbose_name=_("bo'lim"),
    )
    title = models.CharField(_("sarlavha"), max_length=255, blank=True)
    content = models.TextField(_("matn"))
    audio_url = models.CharField(
        _("audio URL"),
        max_length=500,
        blank=True,
        default="",
        help_text=_("Listening yoki audio-matn uchun mp3/wav havola."),
    )
    source = models.CharField(
        _("manba"),
        max_length=255,
        blank=True,
        help_text=_("Ixtiyoriy: muallif/manba izohi."),
    )
    order = models.PositiveIntegerField(_("tartib"), default=0)
    stimulus_ref = models.CharField(
        _("stimulus identifikatori"),
        max_length=80,
        blank=True,
        default="",
        db_default="",
        db_index=True,
    )

    class Meta:
        verbose_name = _("O'qish matni")
        verbose_name_plural = _("O'qish matnlari")
        ordering = ["order"]
        indexes = [
            models.Index(fields=["test", "order"], name="idx_passage_test_order"),
        ]

    def __str__(self) -> str:
        return self.title or f"Matn #{self.order}"


# ---------------------------------------------------------------------------
# Question
# ---------------------------------------------------------------------------
class ExamPart(models.Model):
    """One part of a CD-format section (e.g. Listening Part 4).

    Optional layer: legacy tests have no parts and keep working unchanged.
    """

    section = models.ForeignKey(
        ExamSection,
        on_delete=models.CASCADE,
        related_name="parts",
        verbose_name=_("bo'lim"),
    )
    number = models.CharField(_("qism raqami"), max_length=10, help_text=_("Masalan: 1, 2, 1.1"))
    title = models.CharField(_("sarlavha"), max_length=255, blank=True)
    instructions = models.TextField(_("ko'rsatma"), blank=True)
    audio = models.FileField(_("audio"), upload_to="exams/audio/", blank=True)
    order = models.PositiveIntegerField(_("tartib"), default=0)
    part_number = models.PositiveSmallIntegerField(_("raqamli qism tartibi"), null=True, blank=True)
    audio_play_limit = models.PositiveSmallIntegerField(
        _("audio eshitish limiti"),
        default=0,
        db_default=0,
        help_text=_("0 = cheklovsiz (mashq); 1 yoki 2 = rasmiy/nazoratli tinglash."),
    )
    transcript = models.TextField(_("audio transkripti"), blank=True, default="", db_default="")
    stimulus_ref = models.CharField(
        _("stimulus identifikatori"),
        max_length=80,
        blank=True,
        default="",
        db_default="",
        db_index=True,
    )

    class Meta:
        verbose_name = _("Imtihon qismi")
        verbose_name_plural = _("Imtihon qismlari")
        ordering = ["section", "order"]

    def __str__(self) -> str:
        return f"{self.section.code} Part {self.number}"


class QuestionGroup(models.Model):
    """Questions sharing one instruction, answer rule, text or picture."""

    part = models.ForeignKey(
        ExamPart,
        on_delete=models.CASCADE,
        related_name="groups",
        verbose_name=_("qism"),
    )
    title = models.CharField(_("sarlavha"), max_length=255, blank=True)
    instructions = models.TextField(_("ko'rsatma"), blank=True)
    answer_rule = models.CharField(
        _("javob qoidasi"),
        max_length=120,
        blank=True,
        help_text=_("Masalan: ONE WORD and/or A NUMBER"),
    )
    passage = models.ForeignKey(
        ReadingPassage,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="groups",
        verbose_name=_("matn"),
    )
    image = models.FileField(_("rasm"), upload_to="exams/images/", blank=True, help_text=_("PNG, JPG yoki SVG"))
    options_label = models.CharField(_("variantlar sarlavhasi"), max_length=120, blank=True)
    each_option_once = models.BooleanField(_("har variant bir marta"), default=False)
    order = models.PositiveIntegerField(_("tartib"), default=0)
    stimulus_ref = models.CharField(
        _("stimulus identifikatori"),
        max_length=80,
        blank=True,
        default="",
        db_default="",
        db_index=True,
    )
    content_layout = models.CharField(
        _("kontent joylashuvi"),
        max_length=32,
        blank=True,
        default="",
        db_default="",
    )

    class Meta:
        verbose_name = _("Savollar guruhi")
        verbose_name_plural = _("Savollar guruhlari")
        ordering = ["part", "order"]

    def __str__(self) -> str:
        return f"{self.part} · {self.title or self.order}"


class StudioDraftRevision(models.Model):
    test = models.ForeignKey(Test, on_delete=models.CASCADE, related_name="studio_draft_revisions")
    saved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    snapshot = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["test", "-id"], name="tests_studio_revision_idx")]


class Question(models.Model):
    """
    A single question inside a test.

    `correct_option` — FK to the correct Choice. Set by the instructor.
    `points`         — weight for this question in scoring.
    `explanation`    — shown after submission (if `show_results_immediately`).

    Milliy Sertifikat types: SINGLE/MULTIPLE/TEXT are the legacy objective
    types. GAP_FILL/MATCHING are objective with their own relational answer
    keys (GapBlank / MatchingPrompt+Option+Pair). WRITTEN is long-form and is
    never auto-graded — it bridges to the canonical essay engine.
    """

    class QuestionType(models.TextChoices):
        # Official CD-IELTS & CEFR Exam Question Types
        MULTIPLE_CHOICE = "MULTIPLE_CHOICE", _("Multiple Choice (A, B, C, D)")
        INLINE_GAP_FILL = "INLINE_GAP_FILL", _("Inline Gap Fill (Matn ichida to'ldirish)")
        MAP_LABELING = "MAP_LABELING", _("Map / Diagram Labeling (Xaritadagi joylar)")
        HEADING_MATCHING = "HEADING_MATCHING", _("Headings Matching (Paragraf sarlavhalari)")
        MATCHING = "MATCHING", _("Statements Matching (Matnlarga moslashtirish)")
        TRUE_FALSE_NOT_GIVEN = "TRUE_FALSE_NOT_GIVEN", _("True / False / No Information")
        SHORT_ANSWER = "SHORT_ANSWER", _("Short Answer (Qisqa javob)")
        SPEAKING_PROMPT = "SPEAKING_PROMPT", _("Speaking prompt (og'zaki javob)")

        # Science & Law Exam Question Types (BMB & DTM Standards)
        MATCHING_MATRIX = "matching_matrix", _("Moslashtirish matritsasi (33–35: 1, 2, 3 -> A-F)")
        DUAL_OPEN_CALC = "dual_open_calc", _("Ikki qismli ochiq masala (36–45: a va b qism)")
        LEGAL_CASE_STUDY = "legal_case_study", _("Huquqiy kazus / situatsion tahlil")

        # Backward compatibility / legacy types
        SINGLE_CHOICE = "single", _("Bitta to'g'ri javob (Legacy)")
        LEGACY_MULTIPLE = "multiple", _("Ko'p to'g'ri javob (Legacy)")
        TEXT_MATCH = "text", _("Matnli javob (Legacy)")
        GAP_FILL = "gap_fill", _("Bo'shliqni to'ldirish (Legacy)")
        LEGACY_MATCHING = "matching", _("Moslashtirish (Legacy)")
        WRITTEN = "written", _("Yozma ish / Esse")

    test = models.ForeignKey(
        Test,
        on_delete=models.CASCADE,
        related_name="questions",
        verbose_name=_("test"),
    )
    section = models.ForeignKey(
        "ExamSection",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="questions",
        verbose_name=_("bo'lim"),
        help_text=_("Bo'sh bo'lsa — bo'limsiz oddiy test savoli (backward compat)."),
    )
    group = models.ForeignKey(
        QuestionGroup,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="questions",
        verbose_name=_("guruh"),
        help_text=_("CD-format: qism ichidagi savollar guruhi. Eski testlarda bo'sh."),
    )
    reading_passage = models.ForeignKey(
        "ReadingPassage",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="questions",
        verbose_name=_("matn (passage)"),
        help_text=_("Bir matnga bir nechta savol biriktirilishi mumkin."),
    )
    passage = models.TextField(
        _("kontekst matni (passage)"),
        blank=True,
        help_text=_(
            "Savol ustida ko'rsatiladigan matn/parcha (matnli tahlil savollari uchun)."
        ),
    )
    text = models.TextField(_("savol matni"))
    question_type = models.CharField(
        _("savol turi"),
        max_length=32,
        choices=QuestionType.choices,
        default=QuestionType.SINGLE_CHOICE,
    )
    correct_text = models.CharField(
        _("to'g'ri javob matni"),
        max_length=500,
        blank=True,
        help_text=_(
            "Matnli javob savollari uchun — kutilayotgan javob (katta-kichik harf farqi hisobga olinmaydi)."
        ),
    )
    points = models.PositiveIntegerField(
        _("ball"),
        default=1,
        validators=[MinValueValidator(1)],
    )
    max_score = models.DecimalField(
        _("maksimal ball"),
        max_digits=5,
        decimal_places=1,
        null=True,
        blank=True,
    )
    evidence_text = models.TextField(
        _("dalil matni"),
        blank=True,
        default="",
        db_default="",
        help_text=_("Mashq/tahlil rejimida javob dalili."),
    )
    audio_start_sec = models.FloatField(
        _("audio boshlanish soniyasi"),
        null=True,
        blank=True,
    )
    cefr_level = models.CharField(
        _("CEFR darajasi"),
        max_length=8,
        blank=True,
        default="",
        db_default="",
    )
    skill_tags = models.JSONField(
        _("ko'nikma teglari"),
        default=list,
        db_default=[],
        blank=True,
    )
    explanation = models.TextField(
        _("tushuntirish"),
        blank=True,
        help_text=_("Javob topshirilgandan keyin ko'rsatiladi."),
    )
    evidence = models.TextField(
        _("matndan dalil"),
        blank=True,
        help_text=_("Ixtiyoriy: javobni isbotlovchi matndagi jumla (natija sahifasida ko'rsatiladi)."),
    )
    class ExplanationStatus(models.TextChoices):
        APPROVED = "approved", _("Tasdiqlangan")
        DRAFT = "draft", _("Qoralama (AI tayyorlagan)")

    explanation_status = models.CharField(
        _("tushuntirish holati"),
        max_length=16,
        choices=ExplanationStatus.choices,
        default=ExplanationStatus.APPROVED,
        help_text=_("Qoralama tushuntirish admin tasdiqlamaguncha o'quvchiga 'AI tayyorlagan' belgisi bilan ko'rsatiladi."),
    )
    needs_review = models.BooleanField(
        _("ko'rib chiqish kerak"),
        default=False,
        help_text=_("Foydalanuvchilardan 3 va undan ko'p shikoyat tushganda avtomatik belgilanadi."),
    )
    total_attempts = models.PositiveIntegerField(
        _("jami urinishlar soni"),
        default=0,
        help_text=_("Ushbu savolga berilgan barcha javoblar soni (Rasch uchun)."),
    )
    correct_attempts = models.PositiveIntegerField(
        _("to'g'ri urinishlar soni"),
        default=0,
        help_text=_("Ushbu savolga berilgan to'g'ri javoblar soni (Rasch uchun)."),
    )
    current_rasch_weight = models.FloatField(
        _("joriy Rasch vazni (ball)"),
        default=2.0,
        help_text=_("Rasch IRT 1PL modeli bo'yicha dinamik savol vazni (0.5 - 10.0)."),
    )
    difficulty_logit = models.FloatField(
        _("qiyinlik logiti (beta)"),
        default=0.0,
        help_text=_("Rasch logit qiyinlik koeffitsiyenti ln((1-P)/P)."),
    )
    position = models.PositiveIntegerField(_("tartib raqami"), default=0)
    config = models.JSONField(
        _("sozlama"),
        default=dict,
        blank=True,
        help_text=_(
            "Ixtiyoriy: partial_credit (gap/matching qisman ball), "
            "case_sensitive, min_words/max_words (written yo'riqnoma)."
        ),
    )

    class Meta:
        verbose_name = _("Savol")
        verbose_name_plural = _("Savollar")
        ordering = ["position"]
        indexes = [
            models.Index(fields=["test", "position"], name="idx_question_test_pos"),
            models.Index(fields=["section", "position"], name="idx_question_sect_pos"),
            models.Index(fields=["reading_passage"], name="idx_question_passage"),
        ]

    def __str__(self) -> str:
        short = self.text[:60]
        return f"Q{self.position}: {short}…"


# ---------------------------------------------------------------------------
# Choice  (answer options for a question)
# ---------------------------------------------------------------------------
class Choice(models.Model):
    """
    A single answer option for a Question.

    The instructor creates 2–6 choices per question and marks one (or more
    for multi-choice) as correct via `Question.correct_option` FK.
    """

    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="choices",
        verbose_name=_("savol"),
    )
    text = models.CharField(_("javob varianti"), max_length=500)
    is_correct = models.BooleanField(_("to'g'ri javobmi"), default=False)
    position = models.PositiveIntegerField(_("tartib raqami"), default=0)

    class Meta:
        verbose_name = _("Variant")
        verbose_name_plural = _("Variantlar")
        ordering = ["position"]
        unique_together = ("question", "text")

    def __str__(self) -> str:
        return f"[{'✓' if self.is_correct else '✗'}] {self.text}"


# ---------------------------------------------------------------------------
# TestAttempt  (a student's session taking a test)
# ---------------------------------------------------------------------------
class TestAttempt(models.Model):
    """
    Records one attempt by a student on a test.

    Lifecycle:
        1. Student clicks "Start test" → Attempt created (status=IN_PROGRESS).
        2. Student submits answers → status=COMPLETED.
        3. If time runs out → Celery beat or submit handler sets TIMEOUT.

    `started_at` / `completed_at` let us enforce `time_limit_minutes`.
    """

    __test__ = False

    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", _("Davom etmoqda")
        COMPLETED = "completed", _("Tugallangan")
        TIMEOUT = "timeout", _("Vaqt tugadi")
        CANCELLED = "cancelled", _("Bekor qilingan")
        PENDING_GRADING = "pending_grading", _("Baholanmoqda (yozma kutilmoqda)")

    # Attempt lifecycle (single source of truth):
    #   IN_PROGRESS → COMPLETED | TIMEOUT | PENDING_GRADING | CANCELLED
    #   PENDING_GRADING → COMPLETED (finalize, idempotent)
    # Terminal: COMPLETED, TIMEOUT, CANCELLED (no transitions out).
    STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
        Status.IN_PROGRESS: frozenset(
            {
                Status.COMPLETED,
                Status.TIMEOUT,
                Status.PENDING_GRADING,
                Status.CANCELLED,
            }
        ),
        Status.PENDING_GRADING: frozenset({Status.COMPLETED}),
        Status.COMPLETED: frozenset(),
        Status.TIMEOUT: frozenset(),
        Status.CANCELLED: frozenset(),
    }

    test = models.ForeignKey(
        Test,
        on_delete=models.CASCADE,
        related_name="attempts",
        verbose_name=_("test"),
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="test_attempts",
        verbose_name=_("o'quvchi"),
    )
    status = models.CharField(
        _("holat"),
        max_length=20,
        choices=Status.choices,
        default=Status.IN_PROGRESS,
    )

    # -- Timing ---------------------------------------------------------------
    started_at = models.DateTimeField(_("boshlangan"), auto_now_add=True)
    completed_at = models.DateTimeField(
        _("tugallangan"),
        null=True,
        blank=True,
    )
    deadline_at = models.DateTimeField(
        _("muddat (server)"),
        null=True,
        blank=True,
        db_index=True,
    )
    paused_at = models.DateTimeField(
        _("to'xtatilgan vaqt"),
        null=True,
        blank=True,
    )
    total_paused_seconds = models.PositiveIntegerField(
        _("jami pauza (soniya)"),
        default=0,
        db_default=0,
    )
    extra_seconds = models.IntegerField(
        _("qo'shilgan vaqt (soniya)"),
        default=0,
        db_default=0,
    )
    is_untimed = models.BooleanField(
        _("vaqtsiz rejim"),
        default=False,
        db_default=False,
    )

    # -- Scoring (denormalized for fast reads) --------------------------------
    score = models.DecimalField(
        _("yig'indi ball"),
        max_digits=7,
        decimal_places=2,
        default=0,
    )
    percentage = models.DecimalField(
        _("foiz"),
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    is_passed = models.BooleanField(_("o'tdimi"), default=False)

    # -- Anti-cheat (Strict Exam Mode) ----------------------------------------
    violation_count = models.PositiveSmallIntegerField(
        _("qoidabuzarliklar soni (tab switch)"),
        default=0,
    )
    cheating_detected = models.BooleanField(
        _("ko'chirishga urinish qayd etildimi"),
        default=False,
        db_index=True,
    )
    violation_logs = models.JSONField(
        _("qoidabuzarliklar tarixi"),
        default=list,
        blank=True,
    )
    shuffle_seed = models.PositiveIntegerField(
        _("aralashtirish seed"),
        null=True,
        blank=True,
        help_text=_("Har bir urinish uchun deterministik savol/variant tartibi urug'i."),
    )
    integrity_score = models.PositiveSmallIntegerField(
        _("halollik reytingi (0–100)"),
        default=100,
        db_default=100,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    tab_switch_count = models.PositiveSmallIntegerField(
        _("tab almashishlar soni"),
        default=0,
        db_default=0,
    )
    copy_attempt_count = models.PositiveSmallIntegerField(
        _("nusxa olish urinishlari soni"),
        default=0,
        db_default=0,
    )
    integrity_events = models.JSONField(
        _("halollik hodisalari"),
        default=list,
        db_default=[],
        blank=True,
    )
    auto_submitted_for_integrity = models.BooleanField(
        _("halollik chegarasi sabab avto-topshirildi"),
        default=False,
        db_default=False,
    )

    class Mode(models.TextChoices):
        STRICT = "strict", _("Strict Exam Mode (Rasmiy Imtihon)")
        PRACTICE = "practice", _("Practice / Study Mode (O'rganish)")

    trial_part = models.ForeignKey(
        "ExamPart",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="trial_attempts",
        verbose_name=_("bepul sinov qismi"),
        help_text=_("Bepul sinov: faqat shu qism ochiladi va baholanadi."),
    )
    is_preview = models.BooleanField(
        _("preview (sinov) rejimi"),
        default=False,
        db_index=True,
        help_text=_("Admin/ustoz sinovi: statistika, reyting va vedomostga tushmaydi."),
    )
    access_source = models.CharField(
        _("kirish manbasi"),
        max_length=30,
        default="unknown",
        blank=True,
        db_index=True,
        help_text=_("Klassrum, obuna, ommaviy, muallif yoki admin orqali kirilgani."),
    )
    is_classroom_entitlement = models.BooleanField(
        _("klassrum huquqi"),
        default=False,
        db_index=True,
        help_text=_("Ushbu urinish ustoz guruhi yoki dars topshirig'i orqali (bepul) berilganmi."),
    )
    classroom_group = models.ForeignKey(
        "courses.StudentGroup",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="classroom_attempts",
        verbose_name=_("klassrum guruhi"),
    )
    classroom_assignment = models.ForeignKey(
        "courses.Homework",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="classroom_attempts",
        verbose_name=_("klassrum vazifasi"),
    )
    # Superadmin void: the attempt no longer counts toward results, ratings or
    # attempt limits. Answers and the original result stay for the audit trail.
    voided_at = models.DateTimeField(_("bekor qilingan vaqt"), null=True, blank=True, editable=False)
    void_reason = models.CharField(
        _("bekor qilish sababi"), max_length=500, blank=True, default="", db_default="", editable=False,
    )
    mode = models.CharField(
        _("rejim"),
        max_length=20,
        choices=Mode.choices,
        default=Mode.STRICT,
        db_index=True,
    )
    study_mode = models.CharField(
        _("o'qish rejimi"),
        max_length=24,
        blank=True,
        default="strict",
        db_default="strict",
        db_index=True,
    )
    session_token = models.CharField(
        _("sessiya kaliti"),
        max_length=64,
        blank=True,
        default="",
        db_default="",
        db_index=True,
    )
    last_revision = models.PositiveIntegerField(
        _("oxirgi reviziya"),
        default=0,
        db_default=0,
    )
    content_version = models.PositiveIntegerField(
        _("kontent versiyasi"),
        default=1,
        db_default=1,
    )
    spec_version = models.CharField(
        _("spetsifikatsiya versiyasi"),
        max_length=32,
        blank=True,
        default="",
        db_default="",
    )
    section_deadlines = models.JSONField(
        _("bo'lim muddatlari"),
        default=dict,
        db_default={},
        blank=True,
    )
    media_state = models.JSONField(
        _("media va sinxron holati"),
        default=dict,
        db_default={},
        blank=True,
    )
    rash_objective_categories = models.JSONField(default=dict, db_default={}, blank=True)
    objective_awards = models.JSONField(default=dict, db_default={}, blank=True)
    raw_score = models.PositiveIntegerField(
        _("xom ball (to'g'ri javoblar soni)"),
        default=0,
    )
    band_score = models.DecimalField(
        _("overall band"),
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
    )
    cefr_level = models.CharField(
        _("CEFR darajasi"),
        max_length=10,
        blank=True,
        default="",
    )
    rasch_score = models.DecimalField(
        _("Rasch dinamik balli"),
        max_digits=7,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text=_("Rasch IRT modeli bo'yicha hisoblangan dinamik umumiy ball."),
    )
    rasch_grade = models.CharField(
        _("Rasch darajasi"),
        max_length=10,
        blank=True,
        default="",
        help_text=_("Rasch dinamik bali bo'yicha daraja (A+, A, B+, B, C+, C, Fail)."),
    )
    rasch_mode = models.CharField(
        _("Rasch rejimi"),
        max_length=16,
        blank=True,
        default="",
        help_text=_(
            "official = tasdiqlangan profil; practice = mashq (rasmiy emas); "
            "uncalibrated = kalibratsiya kerak (baho berilmaydi). Bo'sh = eski yozuv."
        ),
    )

    @property
    def rasch_grade_label(self) -> str:
        from apps.tests.rasch_engine import rasch_grade_label

        return rasch_grade_label(self.rasch_grade, self.rasch_mode)
    section_scores = models.JSONField(
        _("bo'limlar ballari"),
        default=dict,
        blank=True,
    )
    teacher_comment = models.TextField(
        _("ustoz izohi"),
        blank=True,
        default="",
    )
    teacher_overridden = models.BooleanField(
        _("ustoz tomonidan tahrirlangan"),
        default=False,
    )
    graded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="graded_attempts",
        verbose_name=_("tekshirgan ustoz"),
    )

    class Meta:
        verbose_name = _("Test urinishi")
        verbose_name_plural = _("Test urinishlari")
        ordering = ["-started_at"]
        # NOTE: unique_together removed — business logic enforces max_attempts.
        constraints = [
            # One active attempt per (test, student) — enforced at DB level so
            # concurrent start requests cannot create duplicates. Application
            # checks remain for friendly errors; this is the safety net.
            models.UniqueConstraint(
                fields=["test", "student"],
                condition=models.Q(status="in_progress"),
                name="uniq_attempt_test_student_in_progress",
            ),
        ]
        indexes = [
            models.Index(fields=["test", "student"], name="idx_attempt_test_student"),
            models.Index(fields=["status"], name="idx_attempt_status"),
            # Composite: timeout checker + dashboard queries
            models.Index(
                fields=["status", "student", "started_at"],
                name="idx_att_status_stu_time",
            ),
            # Composite: active attempt lookup
            models.Index(
                fields=["test", "student", "status"],
                name="idx_att_test_stu_status",
            ),
            # Partial index: Celery expired-attempt sweep
            models.Index(
                fields=["deadline_at"],
                condition=models.Q(status="in_progress"),
                name="idx_att_dl_in_progress",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.student} — {self.test} [{self.get_status_display()}]"

    # -- Business helpers -----------------------------------------------------
    @property
    def deadline(self):
        """Server cut-off: explicit deadline_at (if set) or derived start + limit / window."""
        if self.is_untimed:
            return None
        candidates = []
        if self.test.has_time_limit and self.started_at:
            candidates.append(self.started_at + timezone.timedelta(minutes=self.test.time_limit_minutes))
        if self.test.available_until:
            candidates.append(self.test.available_until)
        derived = min(candidates) if candidates else None
        if self.deadline_at is not None:
            ms = self.media_state if isinstance(self.media_state, dict) else {}
            if (
                derived is not None
                and self.total_paused_seconds == 0
                and self.extra_seconds == 0
                and not ms.get("time_control_override")
            ):
                return min(self.deadline_at, derived)
            return self.deadline_at
        return derived

    @property
    def is_paused(self) -> bool:
        return self.paused_at is not None

    @property
    def is_time_expired(self) -> bool:
        """Check if allowed time has elapsed (never expires while paused or untimed)."""
        if self.is_untimed or self.paused_at is not None:
            return False
        deadline = self.deadline
        return deadline is not None and timezone.now() > deadline

    @property
    def remaining_seconds(self) -> int | None:
        """Seconds left for this attempt (frozen while paused, None if untimed)."""
        if self.is_untimed:
            return None
        deadline = self.deadline
        if deadline is None:
            return None
        anchor = self.paused_at if self.paused_at is not None else timezone.now()
        delta = deadline - anchor
        return max(0, int(delta.total_seconds()))

    @property
    def expiry_reason(self) -> str:
        """Distinguish scheduled exam window expiry from per-attempt timer expiry."""
        now = timezone.now()
        timer_deadline = (
            self.started_at + timezone.timedelta(minutes=self.test.time_limit_minutes)
            if self.test.has_time_limit and self.started_at
            else None
        )
        window_deadline = self.test.available_until
        if window_deadline is not None and now > window_deadline:
            if timer_deadline is None or window_deadline <= timer_deadline:
                return "scheduled_deadline_passed"
        if timer_deadline is not None and now > timer_deadline:
            return "timer_expired"
        return ""



# ---------------------------------------------------------------------------
# StudentAnswer  (individual answer to a question within an attempt)
# ---------------------------------------------------------------------------
class StudentAnswer(models.Model):
    """
    Records which choice(s) a student selected for a specific question
    during a specific attempt.

    For `single` questions, exactly one choice is FK'd.
    For `multiple` questions, a comma-separated string of choice IDs is stored
    in `selected_choices_raw` — or better, use the M2M below.

    Using a separate model (instead of JSON) makes analytics queries trivial.
    """

    attempt = models.ForeignKey(
        TestAttempt,
        on_delete=models.CASCADE,
        related_name="answers",
        verbose_name=_("urinish"),
    )
    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="student_answers",
        verbose_name=_("savol"),
    )
    selected_choices = models.ManyToManyField(
        Choice,
        related_name="selected_by",
        blank=True,
        verbose_name=_("tanlangan variantlar"),
    )
    text_answer = models.CharField(
        _("matnli javob"),
        max_length=500,
        blank=True,
        help_text=_("Matnli javob savollari uchun o'quvchining kiritgan matni."),
    )
    written_text = models.TextField(
        _("yozma ish matni"),
        blank=True,
        default="",
        help_text=_(
            "WRITTEN savol qoralamasi (autosave). Baholash esse dvigateli orqali."
        ),
    )
    written_word_count = models.PositiveIntegerField(
        _("yozma so'zlar soni"),
        default=0,
    )
    is_correct = models.BooleanField(
        _("to'g'rimi"),
        null=True,
        blank=True,
        help_text=_("Tekshirilgandan keyin o'rnatiladi."),
    )
    ai_feedback = models.JSONField(
        _("AI dalilli xulosasi"),
        default=dict,
        blank=True,
    )
    revision = models.PositiveIntegerField(
        _("javob reviziyasi"),
        default=0,
        db_default=0,
    )
    annotations = models.JSONField(
        _("izoh va ajratishlar"),
        default=dict,
        db_default={},
        blank=True,
    )
    time_spent_ms = models.PositiveIntegerField(
        _("sarflangan vaqt (ms)"),
        default=0,
        db_default=0,
    )
    change_count = models.PositiveSmallIntegerField(
        _("javob o'zgartirish soni"),
        default=0,
        db_default=0,
    )
    first_choice_correct = models.BooleanField(
        _("birinchi tanlov to'g'rimi"),
        null=True,
        blank=True,
    )
    first_answer_snapshot = models.JSONField(
        _("birinchi javob nusxasi"),
        default=dict,
        db_default={},
        blank=True,
    )
    answered_at = models.DateTimeField(_("javob berilgan"), auto_now=True)

    class Meta:
        verbose_name = _("O'quvchi javobi")
        verbose_name_plural = _("O'quvchi javoblari")
        unique_together = ("attempt", "question")
        indexes = [
            models.Index(
                fields=["attempt", "question"],
                name="idx_answer_attempt_q",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.attempt} — Q{self.question.position}"


# ---------------------------------------------------------------------------
# GapBlank  (bitta bo'shliq — bir nechta qabul javobi)
# ---------------------------------------------------------------------------
class GapBlank(models.Model):
    """
    One blank inside a GAP_FILL question. Several rows may share the same
    position — each row is one accepted answer for that blank.
    """

    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="gap_blanks",
        verbose_name=_("savol"),
    )
    position = models.PositiveIntegerField(
        _("bo'shliq tartibi"),
        default=0,
        help_text=_("Matndagi ___ markerlar ketma-ketligi (0 dan boshlanadi)."),
    )
    answer_text = models.CharField(
        _("qabul javob"),
        max_length=200,
        help_text=_("Bitta qabul qilinadigan javob varianti."),
    )

    class Meta:
        verbose_name = _("Bo'shliq javobi")
        verbose_name_plural = _("Bo'shliq javoblari")
        ordering = ["position"]
        indexes = [
            models.Index(fields=["question", "position"], name="idx_gap_q_pos"),
        ]

    def __str__(self) -> str:
        return f"Q{self.question_id}[{self.position}]: {self.answer_text}"


class GapResponse(models.Model):
    """Student's response for one blank (upsert by answer+blank)."""

    answer = models.ForeignKey(
        StudentAnswer,
        on_delete=models.CASCADE,
        related_name="gap_responses",
        verbose_name=_("javob"),
    )
    blank_position = models.PositiveIntegerField(_("bo'shliq tartibi"))
    response_text = models.CharField(_("o'quvchi javobi"), max_length=200, blank=True)

    class Meta:
        verbose_name = _("Bo'shliq javobi (o'quvchi)")
        verbose_name_plural = _("Bo'shliq javoblari (o'quvchi)")
        unique_together = ("answer", "blank_position")

    def __str__(self) -> str:
        return f"A{self.answer_id}[{self.blank_position}]: {self.response_text}"


# ---------------------------------------------------------------------------
# Matching  (prompt ↔ option, to'g'ri bog'lanish alohida)
# ---------------------------------------------------------------------------
class MatchingPrompt(models.Model):
    """Left side of a matching pair (numbered, deterministic order)."""

    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="matching_prompts",
        verbose_name=_("savol"),
    )
    text = models.CharField(_("so'rov matni"), max_length=500)
    position = models.PositiveIntegerField(_("tartib"), default=0)

    class Meta:
        verbose_name = _("Moslashtirish so'rovi")
        verbose_name_plural = _("Moslashtirish so'rovlari")
        ordering = ["position"]
        indexes = [
            models.Index(fields=["question", "position"], name="idx_mprompt_q_pos"),
        ]

    def __str__(self) -> str:
        return f"Q{self.question_id} P{self.position}: {self.text[:40]}"


class MatchingOption(models.Model):
    """Right side of a matching pair (stable id, display order shufflable)."""

    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="matching_options",
        verbose_name=_("savol"),
    )
    text = models.CharField(_("variant matni"), max_length=500)
    position = models.PositiveIntegerField(_("tartib"), default=0)

    class Meta:
        verbose_name = _("Moslashtirish varianti")
        verbose_name_plural = _("Moslashtirish variantlari")
        ordering = ["position"]
        indexes = [
            models.Index(fields=["question", "position"], name="idx_mopt_q_pos"),
        ]

    def __str__(self) -> str:
        return f"Q{self.question_id} O{self.position}: {self.text[:40]}"


class MatchingPair(models.Model):
    """Correct mapping: prompt → option (answer key, never sent to students)."""

    prompt = models.OneToOneField(
        MatchingPrompt,
        on_delete=models.CASCADE,
        related_name="correct_pair",
        verbose_name=_("so'rov"),
    )
    correct_option = models.ForeignKey(
        MatchingOption,
        on_delete=models.CASCADE,
        related_name="correct_for",
        verbose_name=_("to'g'ri variant"),
    )

    class Meta:
        verbose_name = _("To'g'ri moslik")
        verbose_name_plural = _("To'g'ri mosliklar")

    def __str__(self) -> str:
        return f"P{self.prompt_id} → O{self.correct_option_id}"


class MatchingResponse(models.Model):
    """Student's mapping for one prompt (upsert by answer+prompt)."""

    answer = models.ForeignKey(
        StudentAnswer,
        on_delete=models.CASCADE,
        related_name="matching_responses",
        verbose_name=_("javob"),
    )
    prompt = models.ForeignKey(
        MatchingPrompt,
        on_delete=models.CASCADE,
        related_name="responses",
        verbose_name=_("so'rov"),
    )
    selected_option = models.ForeignKey(
        MatchingOption,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("tanlangan variant"),
    )

    class Meta:
        verbose_name = _("Moslik javobi (o'quvchi)")
        verbose_name_plural = _("Moslik javoblari (o'quvchi)")
        unique_together = ("answer", "prompt")

    def __str__(self) -> str:
        return f"A{self.answer_id} P{self.prompt_id} → O{self.selected_option_id}"


# ---------------------------------------------------------------------------
# ExamWrittenBridge  (TestAttempt/answer ↔ canonical EssaySubmission)
# ---------------------------------------------------------------------------
class ExamWrittenBridge(models.Model):
    """
    Idempotent link between an exam WRITTEN answer and the ONE canonical
    essay submission that grades it. The essay engine stays the single
    source of truth — no grading is duplicated inside apps/tests.
    """

    attempt = models.ForeignKey(
        TestAttempt,
        on_delete=models.CASCADE,
        related_name="written_bridges",
        verbose_name=_("urinish"),
    )
    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="written_bridges",
        verbose_name=_("savol"),
    )
    answer = models.OneToOneField(
        StudentAnswer,
        on_delete=models.CASCADE,
        related_name="written_bridge",
        verbose_name=_("javob"),
    )
    essay_submission = models.OneToOneField(
        "essays.EssaySubmission",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="exam_bridge",
        verbose_name=_("esse topshirig'i"),
    )
    rubric_version = models.CharField(
        _("rubrika versiyasi"),
        max_length=40,
        blank=True,
        default="",
    )
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)

    class Meta:
        verbose_name = _("Yozma ko'prik (imtihon→esse)")
        verbose_name_plural = _("Yozma ko'priklar (imtihon→esse)")
        unique_together = ("attempt", "question")
        indexes = [
            models.Index(fields=["attempt", "question"], name="idx_bridge_att_q"),
        ]

    def __str__(self) -> str:
        return f"Bridge A{self.attempt_id} Q{self.question_id} → E{self.essay_submission_id}"


# ---------------------------------------------------------------------------
# AttemptSectionProgress  (bo'lim vaqti server-side)
# ---------------------------------------------------------------------------
class AttemptSectionProgress(models.Model):
    """Per-section timer state for one attempt (server is the authority)."""

    attempt = models.ForeignKey(
        TestAttempt,
        on_delete=models.CASCADE,
        related_name="section_progress",
        verbose_name=_("urinish"),
    )
    section = models.ForeignKey(
        ExamSection,
        on_delete=models.CASCADE,
        related_name="attempt_progress",
        verbose_name=_("bo'lim"),
    )
    started_at = models.DateTimeField(_("boshlangan"), auto_now_add=True)
    completed_at = models.DateTimeField(
        _("tugallangan"),
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = _("Bo'lim jarayoni")
        verbose_name_plural = _("Bo'lim jarayonlari")
        unique_together = ("attempt", "section")

    @property
    def is_expired(self) -> bool:
        """True when the section's own duration has elapsed."""
        if not self.section.duration_minutes:
            return False
        if self.completed_at:
            return True
        deadline = self.started_at + timezone.timedelta(
            minutes=self.section.duration_minutes
        )
        return timezone.now() > deadline

    @property
    def remaining_seconds(self) -> int | None:
        """Seconds left in this section, or None when untimed."""
        if not self.section.duration_minutes:
            return None
        if self.completed_at:
            return 0
        deadline = self.started_at + timezone.timedelta(
            minutes=self.section.duration_minutes
        )
        return max(0, int((deadline - timezone.now()).total_seconds()))

    def __str__(self) -> str:
        return f"A{self.attempt_id} S{self.section_id}"


# ---------------------------------------------------------------------------
# ExamScoringProfile  (konfiguratsiya; rasmiy qiymatlar EMAS)
# ---------------------------------------------------------------------------
class ExamScoringProfile(models.Model):
    """
    Configurable aggregate scoring profile.

    Weights/thresholds are DATA, not code — no official Uzbek scoring
    coefficients are hardcoded anywhere. A Result pins the profile+version
    it was computed with so future rule changes never rewrite history.
    """

    name = models.CharField(_("nom"), max_length=120)
    version = models.CharField(_("versiya"), max_length=40)
    is_active = models.BooleanField(_("faolmi"), default=True)
    is_verified = models.BooleanField(
        _("tasdiqlanganmi"),
        default=False,
        help_text=_(
            "Faqat tasdiqlangan profil rasmiy sertifikat huquqini beradi. "
            "Tasdiqlanmagan profil bilan ballar hisoblanadi, lekin sertifikat "
            "berilmaydi (placeholder 60 ham ishlamaydi)."
        ),
    )
    weights = models.JSONField(
        _("bo'lim vaznlari"),
        default=dict,
        blank=True,
        help_text=_('Masalan: {"READING": 1, "WRITING": 2}. Bo\'sh = teng vazn.'),
    )
    certificate_min_percentage = models.PositiveIntegerField(
        _("sertifikat minimal foizi"),
        default=60,
    )
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)

    class Meta:
        verbose_name = _("Skoring profili")
        verbose_name_plural = _("Skoring profillari")
        unique_together = ("name", "version")
        ordering = ["-created_at"]

    def weight_for(self, section_code: str) -> float:
        """Weight for a section code; 1.0 when unconfigured (equal weights)."""
        try:
            return float(self.weights.get(section_code, 1))
        except (TypeError, ValueError):
            return 1.0

    def __str__(self) -> str:
        return f"{self.name} {self.version}"


# ---------------------------------------------------------------------------
# Learning path: persistent goals and spaced-repetition review cards
# ---------------------------------------------------------------------------
class LearningGoal(models.Model):
    """A student's own target for one subject; progress is measured from real results."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="learning_goals",
    )
    subject = models.CharField(_("fan"), max_length=20)
    target_percentage = models.PositiveSmallIntegerField(_("maqsad foizi"), default=80)
    weekly_tests = models.PositiveSmallIntegerField(_("haftalik testlar"), default=3)
    target_date = models.DateField(_("maqsad sanasi"), null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "subject"], name="uniq_learning_goal_subject")]


class ReviewCard(models.Model):
    """Leitner box for a question the student answered wrongly in a released result."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="review_cards",
    )
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="review_cards")
    subject = models.CharField(_("fan"), max_length=20, db_index=True)
    box = models.PositiveSmallIntegerField(_("quti"), default=1)
    due_at = models.DateTimeField(_("takrorlash vaqti"), db_index=True)
    reviews = models.PositiveIntegerField(default=0)
    lapses = models.PositiveIntegerField(default=0)
    last_reviewed_at = models.DateTimeField(null=True, blank=True)
    is_bookmarked = models.BooleanField(default=False)
    is_resolved = models.BooleanField(default=False)
    resolved_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "question"], name="uniq_review_card")]
        indexes = [models.Index(fields=["student", "due_at"], name="review_card_due_idx")]


class RashExamPackage(models.Model):
    """Provenance for a reviewed Rasch mock or practice package built on a canonical Test."""

    class Mode(models.TextChoices):
        PRACTICE = "practice", "Practice"
        FULL = "full", "Full mock"

    class SourceOrigin(models.TextChoices):
        MANIFEST = "manifest", "Private manifest"
        BUILDER = "builder", "Smart RASH Builder"
        UNIVERSAL_IMPORT = "universal_import", "Universal RASH Import"
        LEGACY_CONVERSION = "legacy_conversion", "Legacy Uzbek conversion"
        STUDIO_PACKAGE = "studio_package", "Smart Builder Studio"
        CONVERTER_IMPORT = "converter_import", "Intelligent Converter"

    identifier = models.SlugField(max_length=64)
    test = models.OneToOneField(Test, on_delete=models.CASCADE, related_name="rash_package")
    subject = models.CharField(max_length=20, default="uzbek", db_index=True)
    profile_key = models.CharField(max_length=48, blank=True, default="")
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.PRACTICE)
    source_origin = models.CharField(max_length=24, choices=SourceOrigin.choices, default=SourceOrigin.MANIFEST)
    revision = models.CharField(max_length=64)
    source_digest = models.CharField(max_length=64)
    manifest_digest = models.CharField(max_length=64)
    attribution = models.CharField(max_length=255)
    library_order = models.PositiveSmallIntegerField(default=0)
    editorial_issues = models.JSONField(default=list)
    scoring_policy = models.JSONField(default=dict, blank=True)
    distribution_confirmed = models.BooleanField(default=False)
    classroom_distribution_confirmed = models.BooleanField(default=False)
    review_confirmed = models.BooleanField(default=False)
    rubric_approved_at = models.DateTimeField(null=True, blank=True, editable=False)
    rubric_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    rubric_approval_reference = models.CharField(max_length=500, blank=True, default="")
    published_at = models.DateTimeField(null=True, editable=False)
    superseded_at = models.DateTimeField(null=True, editable=False)
    supersedes = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="successor")
    essay_topic = models.ForeignKey(
        "essays.EssayTopic", null=True, blank=True, on_delete=models.SET_NULL, related_name="rash_packages",
    )

    class Meta:
        ordering = ("library_order", "pk")
        constraints = [models.UniqueConstraint(fields=("identifier", "mode"), condition=models.Q(superseded_at__isnull=True),
                                              name="unique_rash_active_library_mode")]

    def __str__(self):
        return f"{self.identifier} · {self.subject} · {self.mode} · {self.revision}"

    @property
    def is_ready(self):
        return self.superseded_at is None and self.distribution_confirmed and self.review_confirmed and not self.editorial_issues

    @property
    def is_released(self):
        return self.is_ready and bool(self.published_at)


class RashImportRecord(models.Model):
    """Audit trail for universal RASH import previews, transactional imports, and rollbacks."""

    class Status(models.TextChoices):
        PREVIEWED = "previewed", "Previewed"
        IMPORTED = "imported", "Imported as draft"
        ROLLED_BACK = "rolled_back", "Rolled back"
        FAILED = "failed", "Failed"

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="rash_import_records")
    source_format = models.CharField(max_length=24)
    filename = models.CharField(max_length=255, blank=True, default="")
    source_digest = models.CharField(max_length=64, db_index=True)
    manifest_digest = models.CharField(max_length=64, blank=True, default="")
    mode = models.CharField(max_length=10, choices=RashExamPackage.Mode.choices, default=RashExamPackage.Mode.PRACTICE)
    dry_run = models.BooleanField(default=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PREVIEWED)
    package = models.ForeignKey(RashExamPackage, null=True, blank=True, on_delete=models.SET_NULL, related_name="import_records")
    summary = models.JSONField(default=dict, blank=True)
    issues = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    rolled_back_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")


class RashExternalEssayScore(models.Model):
    """Unverified student claim and separately attributed teacher decision."""

    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting teacher review"
        APPROVED = "approved", "Teacher verified"
        REJECTED = "rejected", "Rejected by reviewer"

    attempt = models.OneToOneField(TestAttempt, on_delete=models.CASCADE, related_name="rash_external_essay")
    claim = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    verified_score = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    comment = models.CharField(max_length=500, blank=True)
    exceptional_decision = models.CharField(max_length=32, blank=True, default="")
    evidence_file = models.FileField(upload_to="essays/private/evidence/", null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(claim__isnull=True) | models.Q(claim__range=(0, 24)), name="rash_external_claim_range"),
            models.CheckConstraint(condition=models.Q(verified_score__isnull=True) | models.Q(verified_score__range=(0, 24)),
                                   name="rash_external_verified_range"),
            models.CheckConstraint(
                condition=models.Q(status="approved", verified_score__isnull=False) |
                models.Q(status__in=("pending", "rejected"), verified_score__isnull=True),
                name="rash_external_verification_consistency",
            ),
        ]


class RashEditorialDecision(models.Model):
    """Append-only review of a source issue on one immutable manifest."""

    class Decision(models.TextChoices):
        ACCEPT = "accept", "Approve proposed correction"
        REJECT = "reject", "Request another correction"

    package = models.ForeignKey(RashExamPackage, on_delete=models.PROTECT, related_name="editorial_decisions")
    issue = models.CharField(max_length=300)
    proposal = models.CharField(max_length=1000)
    decision = models.CharField(max_length=10, choices=Decision.choices)
    reason = models.CharField(max_length=500)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    manifest_digest = models.CharField(max_length=64, editable=False)
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-decided_at", "-pk")


class RashCalibration(models.Model):
    """Approved reference distribution and item parameters for one manifest."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        SUPERSEDED = "superseded", "Superseded"

    package = models.ForeignKey(RashExamPackage, on_delete=models.PROTECT, related_name="calibrations")
    subject = models.CharField(max_length=20, default="uzbek", db_index=True)
    version = models.SlugField(max_length=45)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT, db_index=True)
    model_type = models.CharField(max_length=24, default="rasch_1pl")
    dataset_digest = models.CharField(max_length=64)
    reference = models.CharField(max_length=500)
    mean = models.DecimalField(max_digits=14, decimal_places=10)
    standard_deviation = models.DecimalField(max_digits=14, decimal_places=10)
    difficulties = models.JSONField()
    diagnostics = models.JSONField()
    eligible_count = models.PositiveIntegerField()
    synthetic = models.BooleanField(default=False)
    approved_at = models.DateTimeField(null=True, editable=False)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    rejected_at = models.DateTimeField(null=True, blank=True, editable=False)
    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    rejection_reason = models.CharField(max_length=500, blank=True, default="")
    superseded_at = models.DateTimeField(null=True, blank=True, editable=False)
    superseded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("package", "version"), name="unique_rash_calibration_version"),
            models.CheckConstraint(condition=models.Q(standard_deviation__gt=0), name="rash_reference_positive_sd"),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            immutable_fields = (
                "approved_at",
                "package_id",
                "subject",
                "version",
                "model_type",
                "dataset_digest",
                "mean",
                "standard_deviation",
                "difficulties",
                "eligible_count",
                "synthetic",
            )
            existing = RashCalibration.objects.filter(pk=self.pk).values(*immutable_fields).first()
            if existing and existing["approved_at"] is not None:
                for field_name in immutable_fields:
                    if getattr(self, field_name) != existing[field_name]:
                        raise ValueError("Approved calibration snapshots are immutable; create a new version instead.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.package} · {self.version}"


class RashResultRevision(models.Model):
    """A history of grading inputs and provisional or finalized mock scores."""

    class State(models.TextChoices):
        PRACTICE = "practice", "Objective practice"
        PENDING_ESSAY = "pending_essay", "Essay score pending"
        REJECTED_ESSAY = "rejected_essay", "External essay score rejected"
        PENDING_CALIBRATION = "calibration_pending", "Calibration pending"
        INVALID_SCALE = "scale_review_pending", "Score scale review pending"
        FINAL = "final", "Calibrated mock grade"

    result = models.ForeignKey("results.Result", on_delete=models.CASCADE, related_name="rash_revisions")
    calibration = models.ForeignKey(RashCalibration, null=True, on_delete=models.PROTECT, related_name="result_revisions")
    number = models.PositiveIntegerField()
    policy_version = models.CharField(max_length=45)
    state = models.CharField(max_length=25, choices=State.choices)
    scoring_tier = models.CharField(max_length=48, blank=True, default="")
    objective_steps = models.JSONField(default=list, db_default=[], blank=True)
    objective_raw = models.PositiveSmallIntegerField()
    essay_raw = models.DecimalField(max_digits=4, decimal_places=1, null=True)
    theta = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    person_se = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    objective_standardized = models.DecimalField(max_digits=6, decimal_places=2, null=True)
    essay_standardized = models.DecimalField(max_digits=6, decimal_places=2, null=True)
    score = models.DecimalField(max_digits=6, decimal_places=2, null=True)
    level = models.CharField(max_length=2, blank=True)
    official_national_equivalence = models.BooleanField(default=False)
    essay_revision = models.PositiveIntegerField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-number",)
        constraints = [models.UniqueConstraint(fields=("result", "number"), name="unique_rash_result_revision")]


class ConversionJob(models.Model):
    """An owned, restartable converter job with a bounded number of inputs."""

    class Status(models.TextChoices):
        QUEUED = "queued"
        RUNNING = "running"
        COMPLETE = "complete"
        FAILED = "failed"
        CANCELLED = "cancelled"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversion_jobs")
    request_key = models.UUIDField()
    input_digest = models.CharField(max_length=64)
    subject = models.CharField(max_length=20)
    mode = models.CharField(max_length=12)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.QUEUED, db_index=True)
    run_id = models.UUIDField(null=True)
    expires_at = models.DateTimeField(null=True)
    completed_sources = models.PositiveSmallIntegerField(default=0)
    total_sources = models.PositiveSmallIntegerField()
    retries = models.PositiveSmallIntegerField(default=0)
    lease_recoveries = models.PositiveSmallIntegerField(default=0)
    error_code = models.CharField(max_length=48, blank=True)
    output = models.JSONField(default=dict, blank=True)
    review_draft = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("owner", "request_key"), name="uniq_converter_request")]


class ConversionSource(models.Model):
    job = models.ForeignKey(ConversionJob, on_delete=models.CASCADE, related_name="sources")
    position = models.PositiveSmallIntegerField()
    filename = models.CharField(max_length=200)
    size = models.PositiveIntegerField()
    is_key = models.BooleanField(default=False)
    content = models.BinaryField(null=True, editable=False)
    extraction = models.JSONField(default=dict, blank=True)
    pdf_pages = models.JSONField(default=list, blank=True)
    page_metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("position",)
        constraints = [models.UniqueConstraint(fields=("job", "position"), name="uniq_converter_source_position")]


# ---------------------------------------------------------------------------
# Teacher-Issued Free Access Codes (Unlock Teacher's Tests for Free)
# ---------------------------------------------------------------------------
class TeacherTestAccessCode(models.Model):
    """High-entropy code issued by a teacher to unlock their test(s) for free.

    - If ``test`` is set: unlocks ONLY that specific test.
    - If ``test`` is NULL: unlocks ALL published tests authored by ``teacher``.
    """

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="issued_test_access_codes",
        verbose_name=_("ustoz"),
    )
    test = models.ForeignKey(
        Test,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="teacher_access_codes",
        verbose_name=_("test"),
        help_text=_("Bo'sh qoldirilsa, ustozning barcha testlarini ochadi."),
    )
    target_group = models.ForeignKey(
        "courses.StudentGroup",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="teacher_access_codes",
        verbose_name=_("biriktirilgan guruh"),
        help_text=_("Kod kiritilganda o'quvchi avtomatik ushbu guruhga qo'shiladi."),
    )
    code = models.CharField(
        _("kirish kodi"),
        max_length=32,
        unique=True,
        db_index=True,
    )
    max_uses = models.PositiveIntegerField(
        _("maksimal foydalanish"),
        null=True,
        blank=True,
        help_text=_("Bo'sh = cheksiz foydalanish."),
    )
    uses_count = models.PositiveIntegerField(_("ishlatilgan soni"), default=0)
    expires_at = models.DateTimeField(_("amal qilish muddati"), null=True, blank=True)
    is_active = models.BooleanField(_("faolmi"), default=True, db_index=True)
    note = models.CharField(_("izoh"), max_length=160, blank=True, default="")
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)

    class Meta:
        verbose_name = _("Ustoz bepul kirish kodi")
        verbose_name_plural = _("Ustoz bepul kirish kodlari")
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["teacher", "is_active"], name="idx_ttac_teacher_active"),
            models.Index(fields=["test", "is_active"], name="idx_ttac_test_active"),
        ]

    def save(self, *args, **kwargs) -> None:
        if self.code:
            self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    @property
    def is_expired(self) -> bool:
        return bool(self.expires_at and self.expires_at <= timezone.now())

    @property
    def is_exhausted(self) -> bool:
        return self.max_uses is not None and self.uses_count >= self.max_uses

    @property
    def is_redeemable(self) -> bool:
        return bool(self.is_active and not self.is_expired and not self.is_exhausted)

    def __str__(self) -> str:
        scope = f"test:{self.test_id}" if self.test_id else f"teacher:{self.teacher_id}:all"
        return f"{self.code} ({scope})"


class TeacherTestAccessRedemption(models.Model):
    """Records one student's redemption of a teacher-issued free access code."""

    access_code = models.ForeignKey(
        TeacherTestAccessCode,
        on_delete=models.CASCADE,
        related_name="redemptions",
        verbose_name=_("kirish kodi"),
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="teacher_test_redemptions",
        verbose_name=_("o'quvchi"),
    )
    redeemed_at = models.DateTimeField(_("ishlatilgan vaqt"), auto_now_add=True)

    class Meta:
        verbose_name = _("Ustoz kodi ishlatilishi")
        verbose_name_plural = _("Ustoz kodi ishlatilishlari")
        ordering = ["-redeemed_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["access_code", "student"],
                name="uniq_teacher_code_student_redemption",
            )
        ]
        indexes = [
            models.Index(fields=["student", "access_code"], name="idx_ttar_student_code"),
        ]

    def __str__(self) -> str:
        return f"{self.student_id} -> {self.access_code_id}"


# ---------------------------------------------------------------------------
# Smart Error Notebook (Xatolar daftari) — Spaced Repetition (1d -> 3d -> 7d -> Mastered)
# ---------------------------------------------------------------------------
class ErrorNotebookEntry(models.Model):
    """Per-user spaced-repetition mistake entry auto-enrolled on wrong exam answers.

    Mastery progression:
    - Stage 0 -> correct -> Stage 1 (+1d)
    - Stage 1 -> correct -> Stage 2 (+3d)
    - Stage 2 -> correct -> Stage 3 (+7d, is_mastered=True)
    - Wrong at any stage -> reset to Stage 0 (+1d, wrong_count += 1, is_mastered=False)
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="error_notebook_entries",
        verbose_name=_("foydalanuvchi"),
    )
    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="error_notebook_entries",
        verbose_name=_("savol"),
    )
    source_test = models.ForeignKey(
        Test,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="error_notebook_entries",
        verbose_name=_("manba test"),
    )
    last_attempt = models.ForeignKey(
        TestAttempt,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="error_notebook_entries",
        verbose_name=_("oxirgi urinish"),
    )
    wrong_count = models.PositiveIntegerField(_("xato soni"), default=1)
    mastery_stage = models.PositiveSmallIntegerField(_("o'zlashtirish bosqichi"), default=0)
    next_review_at = models.DateTimeField(_("keyingi takrorlash"), db_index=True)
    is_mastered = models.BooleanField(_("o'zlashtirilgan"), default=False, db_index=True)
    last_reminded_at = models.DateTimeField(_("oxirgi eslatma"), null=True, blank=True)
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)

    class Meta:
        verbose_name = _("Xatolar daftari yozuvi")
        verbose_name_plural = _("Xatolar daftari yozuvlari")
        ordering = ["next_review_at", "-updated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "question"],
                name="uniq_error_notebook_user_question",
            )
        ]
        indexes = [
            models.Index(
                fields=["user", "is_mastered", "next_review_at"],
                name="idx_errnb_user_due",
            ),
            models.Index(
                fields=["is_mastered", "next_review_at"],
                name="idx_errnb_global_due",
            ),
        ]

    def __str__(self) -> str:
        return f"ErrorNotebook(u={self.user_id}, q={self.question_id}, stage={self.mastery_stage})"


# ---------------------------------------------------------------------------
# Feature #4: Umumrespublika Jonli Mock & QR-Verified Official Certificates
# ---------------------------------------------------------------------------
class NationalMockEvent(models.Model):
    """Scheduled nationwide live mock exam with post-close cohort 1PL+PCM Rasch calibration."""

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", _("Rejalashtirilgan")
        LIVE = "live", _("Jonli")
        GRADING = "grading", _("Baholanmoqda")
        PUBLISHED = "published", _("E'lon qilingan")

    title = models.CharField(_("sarlavha"), max_length=255)
    test = models.ForeignKey(
        Test,
        on_delete=models.CASCADE,
        related_name="national_mock_events",
        verbose_name=_("test"),
    )
    subject = models.CharField(
        _("fan"),
        max_length=32,
        default="uzbek",
        db_default="uzbek",
        db_index=True,
    )
    starts_at = models.DateTimeField(_("boshlanish vaqti"), db_index=True)
    ends_at = models.DateTimeField(_("tugash vaqti"), db_index=True)
    status = models.CharField(
        _("holat"),
        max_length=20,
        choices=Status.choices,
        default=Status.SCHEDULED,
        db_default=Status.SCHEDULED,
        db_index=True,
    )
    is_free = models.BooleanField(
        _("bepulmi"),
        default=True,
        db_default=True,
    )
    participant_count = models.PositiveIntegerField(
        _("ishtirokchilar soni"),
        default=0,
        db_default=0,
    )
    finalized_at = models.DateTimeField(_("yakunlangan vaqt"), null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_national_mocks",
        verbose_name=_("yaratuvchi"),
    )
    calibration_summary = models.JSONField(
        _("Rasch kalibratsiya xulosasi"),
        default=dict,
        db_default={},
        blank=True,
    )
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)

    class Meta:
        verbose_name = _("Umumrespublika jonli mock")
        verbose_name_plural = _("Umumrespublika jonli mocklar")
        ordering = ["-starts_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ends_at__gt=models.F("starts_at")),
                name="chk_national_mock_window_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "starts_at"], name="idx_natmock_status_start"),
            models.Index(fields=["subject", "-starts_at"], name="idx_natmock_subj_start"),
        ]

    def __str__(self) -> str:
        return f"NationalMock({self.pk}: {self.title} [{self.status}])"


class NationalMockRegistration(models.Model):
    """One student's registration, single official attempt, and finalized Rasch ranking for a National Mock."""

    class Region(models.TextChoices):
        UNSPECIFIED = "", _("Ko'rsatilmagan")
        TASHKENT_CITY = "tashkent_city", _("Toshkent shahri")
        TASHKENT = "tashkent", _("Toshkent viloyati")
        SAMARKAND = "samarkand", _("Samarqand viloyati")
        BUKHARA = "bukhara", _("Buxoro viloyati")
        ANDIJAN = "andijan", _("Andijon viloyati")
        FERGANA = "fergana", _("Farg'ona viloyati")
        NAMANGAN = "namangan", _("Namangan viloyati")
        KASHKADARYA = "kashkadarya", _("Qashqadaryo viloyati")
        SURKHANDARYA = "surkhandarya", _("Surxondaryo viloyati")
        KHOREZM = "khorezm", _("Xorazm viloyati")
        NAVOI = "navoi", _("Navoiy viloyati")
        JIZZAKH = "jizzakh", _("Jizzax viloyati")
        SYRDARYA = "syrdarya", _("Sirdaryo viloyati")
        KARAKALPAKSTAN = "karakalpakstan", _("Qoraqalpog'iston Respublikasi")

    event = models.ForeignKey(
        NationalMockEvent,
        on_delete=models.CASCADE,
        related_name="registrations",
        verbose_name=_("mock tadbiri"),
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="national_mock_registrations",
        verbose_name=_("foydalanuvchi"),
    )
    region = models.CharField(
        _("hudud"),
        max_length=32,
        choices=Region.choices,
        blank=True,
        default="",
        db_default="",
    )
    attempt = models.OneToOneField(
        TestAttempt,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="national_mock_registration",
        verbose_name=_("rasmiy urinish"),
    )
    rasch_score = models.DecimalField(
        _("Rasch balli"),
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
    )
    rasch_grade = models.CharField(
        _("Milliy Sertifikat darajasi"),
        max_length=12,
        blank=True,
        default="",
        db_default="",
    )
    percentile = models.DecimalField(
        _("foizlik o'rin (percentile)"),
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    republic_rank = models.PositiveIntegerField(
        _("Respublika reytingi"),
        null=True,
        blank=True,
        db_index=True,
    )
    region_rank = models.PositiveIntegerField(
        _("Hudud reytingi"),
        null=True,
        blank=True,
    )
    registered_at = models.DateTimeField(_("ro'yxatdan o'tgan vaqt"), auto_now_add=True)
    finalized_at = models.DateTimeField(_("yakunlangan vaqt"), null=True, blank=True)

    class Meta:
        verbose_name = _("Umumrespublika mock ro'yxatdan o'tishi")
        verbose_name_plural = _("Umumrespublika mock ro'yxatdan o'tishlari")
        ordering = ["republic_rank", "-rasch_score", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "user"],
                name="uniq_national_mock_event_user",
            ),
        ]
        indexes = [
            models.Index(fields=["event", "republic_rank"], name="idx_natmock_reg_rep_rank"),
            models.Index(fields=["event", "region", "region_rank"], name="idx_natmock_reg_region_rank"),
        ]

    def __str__(self) -> str:
        return f"NationalMockReg(event={self.event_id}, user={self.user_id}, rank={self.republic_rank})"


class ExamResultCertificate(models.Model):
    """HMAC-SHA256 signed QR-verifiable official result certificate (`grandec.uz/verify/<code>`)."""

    verification_code = models.CharField(
        _("tekshiruv kodi"),
        max_length=24,
        unique=True,
        db_index=True,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="exam_result_certificates",
        verbose_name=_("foydalanuvchi"),
    )
    attempt = models.OneToOneField(
        TestAttempt,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="qr_certificate",
        verbose_name=_("urinish"),
    )
    result = models.OneToOneField(
        "results.Result",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="qr_certificate",
        verbose_name=_("natija"),
    )
    national_mock_event = models.ForeignKey(
        NationalMockEvent,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="certificates",
        verbose_name=_("umumrespublika mock"),
    )
    display_name = models.CharField(_("ko'rsatiladigan ism"), max_length=150)
    exam_title = models.CharField(_("imtihon nomi"), max_length=255)
    subject = models.CharField(_("fan"), max_length=32, default="uzbek", db_default="uzbek")
    rasch_score = models.DecimalField(
        _("Rasch balli"),
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
    )
    percentage = models.DecimalField(
        _("foiz"),
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        db_default=Decimal("0.00"),
    )
    grade = models.CharField(_("daraja"), max_length=12, blank=True, default="", db_default="")
    percentile = models.DecimalField(
        _("foizlik o'rin"),
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    republic_rank = models.PositiveIntegerField(_("Respublika o'rni"), null=True, blank=True)
    region = models.CharField(_("hudud"), max_length=32, blank=True, default="", db_default="")
    region_rank = models.PositiveIntegerField(_("Hudud o'rni"), null=True, blank=True)
    issued_at = models.DateTimeField(_("berilgan sana"), default=timezone.now)
    hmac_signature = models.CharField(_("HMAC-SHA256 imzo"), max_length=64, db_index=True)
    is_revoked = models.BooleanField(_("bekor qilinganmi"), default=False, db_default=False)
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)

    class Meta:
        verbose_name = _("QR-tasdiqlangan natija sertifikati")
        verbose_name_plural = _("QR-tasdiqlangan natija sertifikatlari")
        ordering = ["-issued_at", "-id"]
        indexes = [
            models.Index(fields=["user", "-issued_at"], name="idx_qrcert_user_issued"),
        ]

    def __str__(self) -> str:
        return f"ExamResultCertificate({self.verification_code} — {self.display_name})"


# ---------------------------------------------------------------------------
# Feature #5: Zero-Waste Shared Cached AI Question Explanations
# ---------------------------------------------------------------------------
class QuestionExplanationCache(models.Model):
    """Shared DB cache for AI question explanations, invalidated automatically via content_hash."""

    class Lang(models.TextChoices):
        UZ = "uz", "O'zbek"
        RU = "ru", "Русский"
        EN = "en", "English"

    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="explanation_caches",
        verbose_name=_("savol"),
    )
    lang = models.CharField(
        _("til"),
        max_length=5,
        choices=Lang.choices,
        default=Lang.UZ,
        db_default=Lang.UZ,
        db_index=True,
    )
    content_hash = models.CharField(_("savol tarkibi xeshi"), max_length=64, db_index=True)
    explanation_md = models.TextField(_("tushuntirish matni"))
    model_used = models.CharField(_("AI model"), max_length=120, blank=True, default="", db_default="")
    prompt_version = models.CharField(
        _("prompt versiyasi"),
        max_length=24,
        default="v1",
        db_default="v1",
    )
    hit_count = models.PositiveIntegerField(_("keshdan foydalanish soni"), default=0, db_default=0)
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)

    class Meta:
        verbose_name = _("AI savol tushuntirish keshi")
        verbose_name_plural = _("AI savol tushuntirish keshlari")
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["question", "lang", "content_hash", "prompt_version"],
                name="uniq_question_explanation_cache",
            ),
        ]
        indexes = [
            models.Index(
                fields=["question", "lang", "prompt_version"],
                name="idx_qexplain_lookup",
            ),
        ]

    def __str__(self) -> str:
        return f"QExplainCache(q={self.question_id}, lang={self.lang}, hits={self.hit_count})"

