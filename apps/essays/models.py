"""
Essays app — Ona tili Esse Tekshirish va Ustoz Nazorati.

Models:
    EssayTopic          — mavzu tanlash (title, word limits, time limit)
    EssaySubmission     — esse matni, holat (DRAFT → GRADED → PENDING_TEACHER → TEACHER_REVIEWED)
    EssayCriterionScore — 12-mezon baholash (har biri max 2 ball, jami 24)
    EssayGradingCache   — LLM baholash keshi (determinizm uchun)
    AIEvaluation        — Legacy AI bahosi (eski BMB 30-ballik, backward compat)
    TeacherReview       — ustoz bahosi (12-mezon, 24 ball)

12-Mezon Baholash Shkalasi (24 ball):
    Har bir mezon: 0 / 0.5 / 1 / 1.5 / 2 ball
    Jami: 12 × 2 = 24 ball
"""

from decimal import Decimal

from django.conf import settings
from django.contrib.auth.hashers import check_password, identify_hasher, make_password
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


# Valid criterion IDs for the 12-mezon grading rubric
VALID_CRITERION_IDS = set(range(1, 13))  # {1, 2, ..., 12}


def default_rubric_scale_descriptors() -> list[dict]:
    """Default band descriptors for a dynamic rubric criterion (0–3, 4–7, 8–10)."""
    return [
        {"min": 0, "max": 3, "label": "Past", "description": "Kamqarli bajarilgan."},
        {"min": 4, "max": 7, "label": "O'rta", "description": "Qoniqarli, lekin kamtarilarga ega."},
        {"min": 8, "max": 10, "label": "Yuqori", "description": "A'lo, to'liq va sodoq bajarilgan."},
    ]


def is_password_hashed(value: str) -> bool:
    """True when `value` already looks like a Django password hash.

    Uses identify_hasher() so every configured hasher (pbkdf2, argon2,
    bcrypt, scrypt — and md5 in the test settings) is recognized. A plain
    new password never parses as a hash, so it gets hashed on save.
    """
    try:
        identify_hasher(value)
    except ValueError:
        return False
    return True


# ---------------------------------------------------------------------------
# EssayTopic  (essay writing topics)
# ---------------------------------------------------------------------------


class EssayTopic(models.Model):
    """
    A writing topic/prompt for essays.

    Teachers create topics; students choose one and write an essay.
    """

    class Category(models.TextChoices):
        ONA_TILI = "ona_tili", _("Ona tili")
        ADABIYOT = "adabiyot", _("Adabiyot")
        TARIX = "tarix", _("Tarix")
        UMUMIY = "umumiy", _("Umumiy")
        IELTS_TASK1 = "ielts_task1", _("IELTS Writing Task 1")
        IELTS_TASK2 = "ielts_task2", _("IELTS Writing Task 2")
        MULTILEVEL = "multilevel", _("Multi-level Writing")

    class RubricType(models.TextChoices):
        BMB_12 = "bmb_12", _("BMB 12 mezon (Ona tili)")
        IELTS_TASK1 = "ielts_task1", _("IELTS Writing Task 1 (150+ so'z, Band 1.0–9.0)")
        IELTS_TASK2 = "ielts_task2", _("IELTS Writing Task 2 (250+ so'z, Band 1.0–9.0)")
        MULTILEVEL_V2 = "multilevel_v2", _("CEFR Multi-level Writing v2 (5/5/6 · /16)")

    subject = models.CharField(
        _("fan / yo'nalish"),
        max_length=20,
        choices=[
            ("uzbek", _("Ona tili va adabiyot")),
            ("english", _("Ingliz tili (IELTS & Multi-level)")),
        ],
        default="uzbek",
        db_index=True,
    )
    rubric_type = models.CharField(
        _("baholash mezoni turi"),
        max_length=20,
        choices=RubricType.choices,
        default=RubricType.BMB_12,
    )
    task_subtype = models.CharField(
        _("topshiriq turi"),
        max_length=24,
        blank=True,
        default="",
        db_default="",
        help_text=_("academic_task1, general_task1, task2, bmb_1_1, bmb_1_2, bmb_2"),
    )
    stimulus_image = models.FileField(
        _("stimul rasmi (grafik/jadval)"),
        upload_to="essays/stimuli/%Y/%m/",
        blank=True,
        null=True,
    )
    stimulus_data = models.JSONField(
        _("stimul ma'lumotlari"),
        default=dict,
        db_default={},
        blank=True,
    )
    title = models.CharField(_("sarlavha"), max_length=300)
    description = models.TextField(
        _("tavsif / ko'rsatma"),
        help_text=_("O'quvchiga esse yozish uchun ko'rsatma."),
    )
    category = models.CharField(
        _("kategoriya"),
        max_length=20,
        choices=Category.choices,
        default=Category.ONA_TILI,
    )
    word_limit_min = models.PositiveIntegerField(
        _("minimal so'zlar soni"),
        default=200,
    )
    word_limit_max = models.PositiveIntegerField(
        _("maksimal so'zlar soni"),
        default=500,
    )
    time_limit_minutes = models.PositiveIntegerField(
        _("vaqt cheklovi (daqiqa)"),
        default=60,
    )
    sample_outline = models.TextField(
        _("namuna reja (outline)"),
        blank=True,
        help_text=_(
            "O'quvchiga ko'rsatiladigan namunaviy reja/kirish-ma'no-xulosa struktura."
        ),
    )
    grammar_strictness = models.PositiveSmallIntegerField(
        _("grammatika talabchanligi (%)"),
        default=50,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text=_("AI baholashda grammatika mezonining talabchanlik darajasi."),
    )
    national_cert_scale = models.BooleanField(
        _("Milliy sertifikat shkalasi"),
        default=False,
        help_text=_(
            "Yoqilganda — Milliy sertifikat ball shkalasi bo'yicha baholanadi."
        ),
    )
    password = models.CharField(
        _("parol"),
        max_length=128,
        blank=True,
        default="",
        help_text=_(
            "O'quvchi esse yozishni boshlash uchun kiritishi kerak bo'lgan parol. Bo'sh = parolsiz."
        ),
    )
    is_active = models.BooleanField(_("faolmi"), default=True)
    dynamic_rubric = models.ForeignKey(
        "EssayRubric",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="topics",
        verbose_name=_("dinamik baholash rubrikasi"),
        help_text=_("Ixtiyoriy: dinamik mezonlar va few-shot namunalar bilan AI baholash qoidasi."),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_essay_topics",
        verbose_name=_("yaratgan o'qituvchi"),
    )
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)

    class Meta:
        verbose_name = _("Esse mavzusi")
        verbose_name_plural = _("Esse mavzulari")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["is_active"], name="idx_essaytopic_active"),
            models.Index(
                fields=["subject", "is_active"], name="idx_essaytopic_subj_act"
            ),
        ]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs):
        """Parolni hash qilib saqlash (agar yangi qo'shilgan bo'lsa)."""
        if self.password and not is_password_hashed(self.password):
            self.password = make_password(self.password)
        super().save(*args, **kwargs)

    def check_password(self, raw_password: str) -> bool:
        """Parolni tekshirish (oddiy matn vs hash)."""
        if not self.password:
            return True  # parol o'rnatilmagan = har doim to'g'ri
        return check_password(raw_password, self.password)


# ---------------------------------------------------------------------------
# EssayAssignment  (teacher assigns a topic to one group)
# ---------------------------------------------------------------------------


class EssayAssignment(models.Model):
    """An explicit teacher→group assignment of an essay topic.

    Group-essay reporting must NOT be inferred from mere group membership: a
    student can belong to several groups, and an essay written for one group
    is not automatically "for" the others. This row is the explicit context a
    submission attaches to, and it is also what makes "not submitted yet"
    counts meaningful (expected roster minus submissions).
    """

    topic = models.ForeignKey(
        EssayTopic,
        on_delete=models.CASCADE,
        related_name="assignments",
        verbose_name=_("esse mavzusi"),
    )
    group = models.ForeignKey(
        "courses.StudentGroup",
        on_delete=models.CASCADE,
        related_name="essay_assignments",
        verbose_name=_("guruh"),
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="essay_assignments",
        verbose_name=_("tayinlagan o'qituvchi"),
    )
    due_at = models.DateTimeField(_("muddat"), null=True, blank=True)
    instructions = models.TextField(_("qo'shimcha ko'rsatma"), blank=True)
    is_active = models.BooleanField(_("faolmi"), default=True)
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)

    class Meta:
        verbose_name = _("Esse topshirig'i")
        verbose_name_plural = _("Esse topshiriqlari")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["topic", "group"],
                name="uniq_essay_assignment_topic_group",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.topic_id} → group {self.group_id}"

    def expected_students(self):
        """Current roster of the assigned group (membership is live)."""
        return self.group.students.filter(is_active=True, role="student")


# ---------------------------------------------------------------------------
# EssaySubmission  (student essay)
# ---------------------------------------------------------------------------


class EssaySubmission(models.Model):
    """
    A student's essay submission.

    Lifecycle:
        1. DRAFT          — o'quvchi yozmoqda (autosave)
        2. AI_EVALUATED   — AI tomonidan baholandi
        3. PENDING_TEACHER — o'quvchi ustoz tekshiruvini so'radi
        4. TEACHER_REVIEWED — ustoz yakuniy bahoni qo'ydi
    """

    class Status(models.TextChoices):
        DRAFT = "draft", _("Qoralama")
        PENDING = "pending", _("Baholanmoqda")
        AI_PENDING = "ai_pending", _("AI baholash kutilyapti")
        GRADED = "graded", _("Baholandi")
        AI_GRADED = "ai_graded", _("AI baholagan")
        ERROR = "error", _("Xatolik")
        # Legacy statuses (kept for backward compatibility)
        AI_EVALUATED = "ai_evaluated", _("AI baholadi")
        PENDING_TEACHER = "pending_teacher", _("Ustoz tekshirishi kutilmoqda")
        TEACHER_REVIEWED = "teacher_reviewed", _("Ustoz bahosi tayyor")

    # Central status-transition policy (single source of truth).
    # Every status change must go through transition_to() or an atomic
    # conditional update honouring this map — never assign .status blindly.
    STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
        Status.DRAFT: frozenset(
            {Status.PENDING, Status.AI_PENDING, Status.PENDING_TEACHER, Status.GRADED, Status.ERROR}
        ),
        Status.PENDING: frozenset(
            {
                Status.GRADED,
                Status.ERROR,
                Status.PENDING_TEACHER,
            }
        ),
        Status.AI_PENDING: frozenset(
            {Status.AI_GRADED, Status.ERROR, Status.PENDING_TEACHER}
        ),
        Status.AI_GRADED: frozenset(
            {Status.PENDING_TEACHER, Status.GRADED, Status.TEACHER_REVIEWED}
        ),
        Status.ERROR: frozenset({Status.DRAFT}),
        Status.PENDING_TEACHER: frozenset(
            {
                Status.DRAFT,
                Status.GRADED,
                Status.AI_EVALUATED,
                Status.TEACHER_REVIEWED,
            }
        ),
        Status.GRADED: frozenset(
            {
                Status.PENDING_TEACHER,
                Status.TEACHER_REVIEWED,
            }
        ),
        Status.AI_EVALUATED: frozenset(
            {
                Status.PENDING_TEACHER,
                Status.TEACHER_REVIEWED,
            }
        ),
        Status.TEACHER_REVIEWED: frozenset(),
    }

    def transition_to(self, new_status: str) -> None:
        """Validate and assign a new status (caller still saves).

        Raises:
            ValueError: when the transition is not in STATUS_TRANSITIONS.
        """
        allowed = self.STATUS_TRANSITIONS.get(self.status, frozenset())
        if new_status not in allowed:
            raise ValueError(
                f"Esse holatini {self.status!r} dan {new_status!r} ga "
                f"o'tkazib bo'lmaydi."
            )
        self.status = new_status

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="essay_submissions",
        verbose_name=_("o'quvchi"),
    )
    topic = models.ForeignKey(
        EssayTopic,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submissions",
        verbose_name=_("esse mavzusi"),
    )
    custom_title = models.CharField(
        _("o'quvchi mavzusi"),
        max_length=200,
        blank=True,
        default="",
        help_text=_("Mavzu tanlanmagan esse uchun o'quvchi yozgan sarlavha."),
    )
    essay_text = models.TextField(
        _("esse matni"),
        blank=True,
        default="",
    )
    word_count = models.PositiveIntegerField(_("so'zlar soni"), default=0)
    status = models.CharField(
        _("holat"),
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    # -- Grading results (12-mezon system) ----------------------------------
    raw_result = models.JSONField(
        _("xom AI natijasi (JSON)"),
        default=dict,
        blank=True,
        help_text=_("LLM dan kelgan to'liq JSON javob."),
    )
    total_score = models.DecimalField(
        _("umumiy ball"),
        max_digits=4,
        decimal_places=1,
        default=0,
    )
    max_score = models.PositiveSmallIntegerField(
        _("maksimal ball"),
        default=20,
    )
    summary = models.TextField(
        _("xulosa"),
        blank=True,
        default="",
    )
    error_message = models.TextField(
        _("xatolik xabari"),
        blank=True,
        default="",
    )
    grading_started_at = models.DateTimeField(
        _("AI baholash boshlangan vaqt"),
        null=True,
        blank=True,
        db_index=True,
        help_text=_(
            "AI grading dispatch vaqti. PENDING holati cheksiz qolmasligi "
            "uchun ishlatiladi."
        ),
    )
    is_off_topic = models.BooleanField(
        _("mavzudan chetda"),
        default=False,
        help_text=_("Essa berilgan mavzuga mos yozilmaganmi."),
    )
    is_completely_off_topic = models.BooleanField(
        _("butunlay mavzudan chetda"),
        default=False,
        db_index=True,
        help_text=_("Esse berilgan mavzuga mutlaqo aloqasi bo'lmaganda True (0 ball)."),
    )

    class TopicStatus(models.TextChoices):
        ON_TOPIC = "on_topic", _("Mavzuga mos")
        PARTIALLY_OFF_TOPIC = "partially_off_topic", _("Qisman chetlashgan")
        COMPLETELY_OFF_TOPIC = "completely_off_topic", _("Butunlay chetlashgan")

    topic_status = models.CharField(
        _("mavzuga moslik holati"),
        max_length=32,
        choices=TopicStatus.choices,
        default=TopicStatus.ON_TOPIC,
        db_index=True,
        help_text=_(
            "Esse mavzuga qanchalik mosligi: on_topic, partially_off_topic, completely_off_topic."
        ),
    )
    topic_match_reason = models.TextField(
        _("mavzu moslik sababi"),
        blank=True,
        default="",
        help_text=_("LLM tomonidan berilgan izoh: nega mos yoki mos emas."),
    )

    # -- AI Grading provenance (shared cache) --------------------------------
    class GradingSource(models.TextChoices):
        AI = "ai", _("AI baholash")
        CACHE = "cache", _("Saqlangan AI baholash natijasi")
        MOCK = "mock", _("Sinov rejimi (AI emas)")

    class CacheScope(models.TextChoices):
        """Assessment policy for cross-account grade reuse.

        Only ``PRACTICE`` is cacheable by default; supervised/restricted/
        official assessments are graded per student and never share a grade.
        """

        PRACTICE = "practice", _("Amaliy topshiriq")
        EXAM = "exam", _("Nazorat/eksamen")
        HIGH_STAKES = "high_stakes", _("Yuqori ahamiyatli (Milliy Sertifikat)")

    class Source(models.TextChoices):
        """Which channel created the submission (for teacher reporting)."""

        WEB = "web", _("Veb-sayt")
        TELEGRAM = "telegram", _("Telegram bot")
        TMA = "tma", _("Telegram Mini App")
        EXAM = "exam", _("Milliy imtihon ko'prigi")

    class GroupVisibility(models.TextChoices):
        """Whether a submission may appear in a teacher's group report.

        ``ASSIGNMENT_ONLY`` is the default and the privacy-safe choice: a
        submission shows up only through an explicit
        :class:`EssayAssignment`. ``GROUP_VISIBLE`` is an explicit opt-in for
        general essays the student wants their teacher groups to see.
        """

        ASSIGNMENT_ONLY = "assignment_only", _("Faqat tayinlangan topshiriq")
        GROUP_VISIBLE = "group_visible", _("Guruhga ko'rinadi")
        PRIVATE = "private", _("Maxfiy (guruhga ko'rinmaydi)")

    grading_source = models.CharField(
        _("baholash manbasi"),
        max_length=16,
        choices=GradingSource.choices,
        default=GradingSource.AI,
        help_text=_(
            "Baholash qanday olindi: haqiqiy AI javobi, umumiy keshlangan "
            "natija yoki sinov rejimi."
        ),
    )
    grading_cache_key = models.CharField(
        _("baholash kesh kaliti"),
        max_length=64,
        blank=True,
        default="",
        help_text=_(
            "Baholash konteksti bo'yicha kesh kaliti (foydalanuvchiga "
            "ko'rsatilmaydi). Kutayotgan submissionlarni topish uchun."
        ),
    )
    grading_cache = models.ForeignKey(
        "EssayGradingCache",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reusing_submissions",
        verbose_name=_("ishlatilgan kesh yozuvi"),
        help_text=_("Qayta ishlatilgan umumiy AI baholash natijasi."),
    )
    cache_scope = models.CharField(
        _("baholash siyosati"),
        max_length=16,
        choices=CacheScope.choices,
        default=CacheScope.PRACTICE,
        help_text=_(
            "Cross-account kesh ruxsat etilgan kontekst (practice) yoki "
            "taqiqlangan kontekst (exam/high_stakes)."
        ),
    )

    # -- Provenance & teacher-group visibility ------------------------------
    source = models.CharField(
        _("yuborilgan kanal"),
        max_length=16,
        choices=Source.choices,
        default=Source.WEB,
        db_index=True,
        help_text=_("Esse qaysi kanaldan yuborilgan: veb-sayt, bot, TMA."),
    )
    assignment = models.ForeignKey(
        EssayAssignment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submissions",
        verbose_name=_("topshiriq"),
        help_text=_("O'qituvchi guruhga tayinlagan topshiriq (bo'lsa)."),
    )
    group_visibility = models.CharField(
        _("guruhga ko'rinishi"),
        max_length=20,
        choices=GroupVisibility.choices,
        default=GroupVisibility.ASSIGNMENT_ONLY,
        help_text=_(
            "Teacher guruh hisobotida qanday ko'rinadi. Standart — faqat "
            "tayinlangan topshiriq bo'yicha (maxfiylik uchun xavfsiz)."
        ),
    )

    # -- Teacher Review Request (student-initiated) -------------------------
    class AppealStatus(models.TextChoices):
        NONE = "none", _("Yo'q")
        SUBMITTED = "submitted", _("Apellatsiya topshirildi")
        AWAITING_REVIEWER = "awaiting_reviewer", _("Tekshiruvchi kutilmoqda")
        UNDER_REVIEW = "under_review", _("Ko'rib chiqilmoqda")
        RESOLVED = "resolved", _("Hal qilindi")
        WITHDRAWN = "withdrawn", _("Qaytarib olindi")

    appeal_status = models.CharField(
        _("apellatsiya holati"),
        max_length=30,
        choices=AppealStatus.choices,
        default=AppealStatus.NONE,
        db_index=True,
    )
    appeal_criteria = models.JSONField(
        _("e'tiroz bildirilgan mezonlar"),
        default=list,
        blank=True,
    )
    appeal_resolved_at = models.DateTimeField(
        _("apellatsiya hal qilingan vaqt"),
        null=True,
        blank=True,
    )
    teacher_review_requested = models.BooleanField(
        _("ustoz tekshiruvi so'ralgan"),
        default=False,
        help_text=_(
            "O'quvchi AI bahosiga rozi bo'lmadi va ustozdan tekshirishni so'radi."
        ),
    )
    teacher_review_requested_at = models.DateTimeField(
        _("tekshirish so'ralgan vaqt"),
        null=True,
        blank=True,
    )
    teacher_review_reason = models.TextField(
        _("tekshirish so'rab sabab"),
        blank=True,
        default="",
        help_text=_("O'quvchi nima uchun AI bahosiga rozi emasligini yozgan."),
    )

    # -- Assigned Reviewer (escalation) -------------------------------------
    assigned_reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_essay_reviews",
        verbose_name=_("tayinlangan tekshiruvchi"),
        help_text=_("Guruh o'qituvchisi yoki admin — avtomatik tayinlanadi."),
    )

    # -- Final Score (teacher override) --------------------------------------
    final_score = models.DecimalField(
        _("o'qituvchi yakuniy bali"),
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
        help_text=_(
            "O'qituvchi tomonidan tasdiqlangan yakuniy ball (agar mavjud bo'lsa)."
        ),
    )

    graded_at = models.DateTimeField(
        _("baholangan"),
        null=True,
        blank=True,
    )

    # -- Auto-submit --------------------------------------------------------
    auto_submitted = models.BooleanField(
        _("avtomatik yuborilgan"),
        default=False,
        help_text=_("Vaqt tugagani sababli avtomatik yuborilganmi."),
    )

    # -- AI Improved Version -------------------------------------------------
    improved_content = models.TextField(
        _("AI yaxshilangan versiya"),
        blank=True,
        default="",
        help_text=_(
            "AI tomonidan yaratilgan yaxshilangan esse versiyasi "
            "(qayta yaratilishining oldini olish uchun saqlanadi)."
        ),
    )
    improved_at = models.DateTimeField(
        _("yaxshilangan vaqti"),
        null=True,
        blank=True,
    )

    # -- Timestamps ---------------------------------------------------------
    password_verified_at = models.DateTimeField(
        _("parol tasdiqlangan"),
        null=True,
        blank=True,
        help_text=_("Parol to'g'ri kiritilgan vaqt. Taymer shu paytdan boshlanadi."),
    )
    submitted_at = models.DateTimeField(_("topshirilgan"), null=True, blank=True)
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)

    class Meta:
        verbose_name = _("Esse topshirish")
        verbose_name_plural = _("Esse topshirishlar")
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["student", "status"], name="idx_essay_stu_status"),
            models.Index(fields=["topic", "status"], name="idx_essay_topic_status"),
            # Celery beat auto-submit scan (runs every 2 minutes)
            models.Index(
                fields=["status", "auto_submitted", "password_verified_at"],
                name="idx_essay_auto_submit",
            ),
            # Teacher review queue lookups
            models.Index(
                fields=["assigned_reviewer", "status"],
                name="idx_essay_reviewer_status",
            ),
            models.Index(
                fields=["teacher_review_requested", "status"],
                name="idx_essay_reviewreq_status",
            ),
            models.Index(fields=["graded_at"], name="idx_essay_graded_at"),
            # Waiting submissions for one shared cache key (leader completes →
            # followers apply the canonical evaluation).
            models.Index(
                fields=["grading_cache_key", "status"],
                name="idx_essay_cachekey_status",
            ),
        ]
        constraints = []

    def __str__(self) -> str:
        topic_title = self.topic.title if self.topic else "(no topic)"
        return f"{self.student} — {topic_title} [{self.get_status_display()}]"

    @property
    def score_percentage(self) -> float:
        """Ball foizi (0-100) — effective_score (final_score yoki total_score) asosida."""
        score = self.effective_score
        if score is None or self.max_score == 0:
            return 0.0
        return round(float(score) / self.max_score * 100, 1)

    @property
    def is_passed(self) -> bool:
        """60% dan yuqori ball olganmi."""
        return self.score_percentage >= 60.0

    @property
    def effective_score(self) -> Decimal | None:
        """Foydalanilishi kerak bo'lgan ball: o'qituvchi bali (agar bor) yoki AI bali."""
        if self.final_score is not None:
            return self.final_score
        if self.total_score is None:
            return None
        if self.status in (
            self.Status.GRADED,
            self.Status.AI_GRADED,
            self.Status.AI_EVALUATED,
            self.Status.TEACHER_REVIEWED,
        ):
            # NOTE: explicit status check — Decimal("0") is falsy but a real
            # 0/24 grade must stay 0, not become None (ungraded).
            return self.total_score
        # Zero is a valid score — use `is not None`, never truthiness.
        return self.total_score

    @property
    def converted_score(self):
        """Xom ballni umumiy shkalaga (default 75) o'girish.

        Tartibi:
            1. O'qituvchi bali (final_score) — agar tasdiqlangan bo'lsa
            2. Mavzudan chetga chiqish — ESSAY_OFF_TOPIC_SCORE (35)
            3. AI bali (total_score) — odatdagi hisob
        Formula: score / max_score * TARGET_SCALE
        """
        # 1. Teacher's final score takes priority
        if self.final_score is not None:
            if not self.max_score:
                return None
            target = getattr(settings, "ESSAY_TARGET_SCALE", 75)
            return round(float(self.final_score) / self.max_score * target)
        # 2. Completely off-topic override -> strictly 0
        if (
            getattr(self, "is_completely_off_topic", False)
            or getattr(self, "topic_status", "")
            == self.TopicStatus.COMPLETELY_OFF_TOPIC
            or (self.total_score is not None and self.total_score == 0)
        ):
            return 0
        # 3. Partially off-topic override -> strictly capped between 2 and 35
        if (
            self.is_off_topic
            or getattr(self, "topic_status", "") == self.TopicStatus.PARTIALLY_OFF_TOPIC
        ):
            if self.total_score is None or not self.max_score:
                return getattr(settings, "ESSAY_OFF_TOPIC_SCORE", 35)
            target = getattr(settings, "ESSAY_TARGET_SCALE", 75)
            raw_converted = round(float(self.total_score) / self.max_score * target)
            return max(
                2, min(raw_converted, getattr(settings, "ESSAY_OFF_TOPIC_SCORE", 35))
            )
        # 4. Standard AI score
        if self.total_score is None or not self.max_score:
            return None
        target = getattr(settings, "ESSAY_TARGET_SCALE", 75)
        return round(float(self.total_score) / self.max_score * target)

    @property
    def remaining_seconds(self) -> int:
        """Qolgan vaqt (soniyalarda) — server-side hisob. Manfiy bo'lsa = vaqt tugagan."""
        from django.utils import timezone as tz

        if self.topic is None:
            # No topic → no time limit. Return 0 only when there is no active
            # timer start; callers must check is_expired (False) not this value.
            # Use a day-scale default once the timer has started so polling UIs
            # do not show an instant timeout.
            if not self.password_verified_at:
                return 0
            elapsed = (tz.now() - self.password_verified_at).total_seconds()
            return max(0, int(3600 - elapsed))
        if not self.password_verified_at:
            return self.topic.time_limit_minutes * 60
        elapsed = (tz.now() - self.password_verified_at).total_seconds()
        limit = self.topic.time_limit_minutes * 60
        return max(0, int(limit - elapsed))

    @property
    def is_expired(self) -> bool:
        """Vaqt tugaganmi (server-side)."""
        # Topic-less submissions have no time limit — never expire solely
        # because the nullable topic relationship is absent.
        if self.topic is None:
            return False
        # A zero-minute limit means the essay is unlimited. Keep
        # remaining_seconds at zero for clients so they do not show a fake
        # countdown, but do not treat that value as an expired submission.
        if self.topic.time_limit_minutes <= 0:
            return False
        return self.remaining_seconds <= 0

    @property
    def is_within_word_limit(self) -> bool:
        """So'zlar soni chegarada ekanligini tekshirish."""
        if not self.topic:
            return True
        return self.topic.word_limit_min <= self.word_count <= self.topic.word_limit_max

    @property
    def word_status(self) -> str:
        """So'zlar soni holati."""
        if not self.topic:
            return "ok"
        if self.word_count < self.topic.word_limit_min:
            return "under"
        elif self.word_count > self.topic.word_limit_max:
            return "over"
        return "ok"

    @property
    def appeal_reason(self) -> str:
        """Alias for teacher_review_reason for consistent appeal reporting."""
        return self.teacher_review_reason or ""


# ---------------------------------------------------------------------------
# AIEvaluation  (AI pre-grading results)
# ---------------------------------------------------------------------------


class AIEvaluation(models.Model):
    """
    AI-generated evaluation of an essay.

    Stores BMB criteria scores and detected errors in JSON format.

    criteria_scores format:
    {
        "topic_coverage": 8,        // Mavzuning yoritilishi (max 10)
        "argumentation": 6,         // Dalillash va asoslash (max 8)
        "grammar_spelling": 7,      // Grammatika, orfografiya (max 8)
        "style_vocabulary": 3,      // Uslub va lug'at (max 4)
        "total": 24,
        "max_total": 30,
        "percentage": 80.0
    }

    detected_errors format:
    [
        {"type": "spelling", "word": "xatolik", "suggestion": "xato", "line": 3},
        {"type": "grammar", "text": "...", "suggestion": "...", "line": 5},
        {"type": "punctuation", "text": "...", "suggestion": "...", "line": 7}
    ]
    """

    submission = models.OneToOneField(
        EssaySubmission,
        on_delete=models.CASCADE,
        related_name="ai_evaluation",
        verbose_name=_("esse topshirish"),
    )
    criteria_scores = models.JSONField(
        _("mezon bo'yicha ballar (JSON)"),
        default=dict,
        help_text=_("BMB mezonlari bo'yicha ballar."),
    )
    total_score = models.DecimalField(
        _("umumiy ball"),
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(30)],
    )
    detected_errors = models.JSONField(
        _("aniqlangan xatolar (JSON)"),
        default=list,
    )
    feedback_text = models.TextField(
        _("AI feedback"),
        blank=True,
        default="",
        help_text=_("AI tomonidan berilgan umumiy tahlil va tavsiyalar."),
    )
    model_used = models.CharField(
        _("AI model"),
        max_length=50,
        default="gpt-4o-mini",
        blank=True,
    )
    evaluated_at = models.DateTimeField(_("baholangan"), auto_now_add=True)

    class Meta:
        verbose_name = _("AI bahosi")
        verbose_name_plural = _("AI baholari")

    def __str__(self) -> str:
        return f"AI: {self.submission} — {self.total_score}/30"


# ---------------------------------------------------------------------------
# TeacherReview  (human review)
# ---------------------------------------------------------------------------


class TeacherReview(models.Model):
    """
    Teacher's final review and scoring.

    The teacher can:
        - Accept or modify AI scores
        - Add their own feedback
        - Override the final grade
    """

    submission = models.OneToOneField(
        EssaySubmission,
        on_delete=models.CASCADE,
        related_name="teacher_review",
        verbose_name=_("esse topshirish"),
    )
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="essay_reviews",
        verbose_name=_("tekshirgan o'qituvchi"),
        help_text=_("O'qituvchi o'chirilganda tarix saqlanib qoladi (SET_NULL)."),
    )
    criteria_scores = models.JSONField(
        _("ustoz mezon ballari (JSON)"),
        default=dict,
        help_text=_("O'qituvchi tomonidan belgilangan ballar."),
    )
    final_score = models.DecimalField(
        _("yakuniy ball"),
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(75)],
    )
    teacher_comments = models.TextField(
        _("ustoz izohi"),
        blank=True,
        default="",
    )
    criterion_feedback = models.JSONField(
        _("mezon bo'yicha izohlar (JSON)"),
        default=dict,
        blank=True,
    )
    annotations = models.JSONField(
        _("matn ichidagi izohlar (JSON)"),
        default=list,
        blank=True,
    )
    exceptional_decision = models.CharField(
        _("maxsus baholash qarori"),
        max_length=32,
        blank=True,
        default="",
    )
    exceptional_reason = models.CharField(
        _("maxsus qaror asosi"),
        max_length=500,
        blank=True,
        default="",
    )
    voice_feedback = models.FileField(
        _("ustoz audio mulohazasi"),
        upload_to="essays/audio/%Y/%m/",
        blank=True,
        null=True,
    )
    voice_duration_seconds = models.PositiveIntegerField(
        _("audio davomiyligi (soniya)"),
        default=0,
        blank=True,
    )
    reviewed_at = models.DateTimeField(_("tekshirilgan"), auto_now_add=True)

    class Meta:
        verbose_name = _("Ustoz bahosi")
        verbose_name_plural = _("Ustoz baholari")

    def __str__(self) -> str:
        teacher = self.teacher or "—"
        return f"{teacher}: {self.submission} — {self.final_score}/24"


class EssayReviewerAssessment(models.Model):
    """Independent per-reviewer 24-point assessment for multi-reviewer RASH grading."""

    submission = models.ForeignKey(
        EssaySubmission,
        on_delete=models.CASCADE,
        related_name="reviewer_assessments",
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="essay_reviewer_assessments",
    )
    rubric_version = models.CharField(max_length=45, default="grandec-rash-24-v1")
    criteria_scores = models.JSONField(default=dict)
    criterion_feedback = models.JSONField(default=dict, blank=True)
    annotations = models.JSONField(default=list, blank=True)
    final_score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(24)],
    )
    teacher_comments = models.TextField(blank=True, default="")
    exceptional_decision = models.CharField(max_length=32, blank=True, default="")
    exceptional_reason = models.CharField(max_length=500, blank=True, default="")
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("submission", "reviewer"),
                condition=models.Q(reviewer__isnull=False),
                name="unique_essay_reviewer_assessment",
            ),
        ]

    def __str__(self) -> str:
        return f"Reviewer {self.reviewer_id} -> submission {self.submission_id} ({self.final_score}/24)"


# ---------------------------------------------------------------------------
# EssayCriterionScore  (12-mezon grading rubric)
# ---------------------------------------------------------------------------


class EssayGradingCache(models.Model):
    """
    Shared, cross-account persistent cache of validated AI essay grades.

    ``cache_key`` (stored in the legacy column name ``text_hash``) is a
    context-aware fingerprint: normalized essay text **plus** every grading
    input that can change the evaluation (topic, rubric version, prompt
    version, provider/model chain, language, scoring configuration, cache
    scope, schema version). Two identical essays with a different rubric or
    topic therefore never share a grade.

    The row is also the distributed lock: ``status`` + ``lease_owner`` +
    ``lease_expires_at`` implement leader/follower coordination so exactly one
    paid AI request runs per cache key (see apps/essays/services.py).

    No student identity, teacher note or submission metadata is ever stored
    here: only the canonical validated AI evaluation needed to reproduce it.
    """

    class Status(models.TextChoices):
        PENDING = "pending", _("Navbatda")
        PROCESSING = "processing", _("Baholanmoqda")
        COMPLETED = "completed", _("Yakunlangan")
        FAILED = "failed", _("Xatolik")

    #: Bumped whenever the persisted payload schema changes incompatibly.
    #: Rows written under an older schema are never reused.
    CACHE_SCHEMA_VERSION = 2

    text_hash = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        verbose_name=_("kesh kaliti"),
        help_text=_(
            "Context-aware HMAC fingerprint of the normalized essay and its "
            "full grading context (rubric, prompt, model, topic, scope)."
        ),
    )
    essay_text = models.TextField(
        verbose_name=_("esse matni"),
        help_text=_("Audit/debug uchun saqlanadi."),
    )
    raw_result = models.JSONField(
        verbose_name=_("xom AI natijasi (JSON)"),
        default=dict,
        blank=True,
    )
    total_score = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        default=0,
        verbose_name=_("umumiy ball"),
    )
    max_score = models.PositiveSmallIntegerField(
        default=20,
        verbose_name=_("maksimal ball"),
    )
    hit_count = models.PositiveIntegerField(
        default=1,
        verbose_name=_("ishlatilgan soni"),
        help_text=_(
            "Necha marta ishlatilgani: 1 — dastlabki AI baholash, keyingilari "
            "qayta ishlatish (reuse_count = hit_count - 1)."
        ),
    )
    # -- Lifecycle / distributed lock ---------------------------------------
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.COMPLETED,
        db_index=True,
        verbose_name=_("holat"),
    )
    lease_owner = models.CharField(
        max_length=64,
        blank=True,
        default="",
        verbose_name=_("ijara egasi"),
        help_text=_("Leader jarayon tokeni (bo'sh bo'lsa ijara yo'q)."),
    )
    lease_expires_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name=_("ijara tugash vaqti"),
    )
    failure_count = models.PositiveSmallIntegerField(
        default=0,
        verbose_name=_("xatolik soni"),
    )
    error_summary = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name=_("xatolik qisqacha"),
    )
    waiting_count = models.PositiveIntegerField(
        default=0,
        verbose_name=_("kutayotgan yuborishlar"),
        help_text=_("Shu kalit uchun natijani kutayotgan submissionlar."),
    )
    invalidated_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("bekor qilingan"),
    )
    invalidated_reason = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name=_("bekor qilish sababi"),
    )
    # -- Identity / provenance (never contains student identity) -------------
    text_fingerprint = models.CharField(
        max_length=64,
        blank=True,
        default="",
        db_index=True,
        verbose_name=_("matn barmoqizi"),
        help_text=_("Faqat matn bo'yicha fingerprint (diagnostika uchun)."),
    )
    grading_context_fingerprint = models.CharField(
        max_length=64,
        blank=True,
        default="",
        db_index=True,
        verbose_name=_("kontekst barmoqizi"),
        help_text=_("Baholash konteksti (rubrika/prompt/model/mavzu) barmoqizi."),
    )
    grading_context = models.JSONField(
        default=dict,
        blank=True,
        verbose_name=_("baholash konteksti"),
        help_text=_(
            "Baholash identifikatori: rubrika, prompt, model, til, scope "
            "(shaxsiy ma'lumot saqlanmaydi)."
        ),
    )
    rubric_version = models.CharField(
        max_length=64,
        blank=True,
        default="",
        verbose_name=_("rubrika versiyasi"),
    )
    prompt_version = models.CharField(
        max_length=32,
        blank=True,
        default="",
        verbose_name=_("prompt versiyasi"),
    )
    model_identifier = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name=_("model identifikatori"),
    )
    provider = models.CharField(
        max_length=32,
        blank=True,
        default="",
        verbose_name=_("provider"),
    )
    cache_schema_version = models.PositiveSmallIntegerField(
        default=CACHE_SCHEMA_VERSION,
        verbose_name=_("kesh sxemasi versiyasi"),
    )
    completed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("yakunlangan vaqt"),
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name=_("yaratilgan"),
    )
    last_used_at = models.DateTimeField(
        auto_now=True,
        verbose_name=_("oxirgi ishlatilgan"),
        help_text=_("Oxirgi marta keshdan foydalanilgan vaqt (last_accessed_at)."),
    )

    class Meta:
        verbose_name = _("Baholash keshi")
        verbose_name_plural = _("Baholash keshlari")
        ordering = ["-hit_count", "-last_used_at"]
        indexes = [
            models.Index(fields=["status", "lease_expires_at"]),
            models.Index(fields=["cache_schema_version", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"Cache {self.text_hash[:12]}… — {self.total_score}/{self.max_score} (×{self.hit_count})"

    # -- Compatibility aliases for the documented cache vocabulary -----------
    @property
    def cache_key(self) -> str:
        """The context-aware cache key (legacy column name is ``text_hash``)."""
        return self.text_hash

    @property
    def raw_score(self):
        """Raw rubric score; ``0`` is a valid, cacheable score."""
        return self.total_score

    @property
    def reuse_count(self) -> int:
        """How many times this evaluation was reused by another submission."""
        return max(self.hit_count - 1, 0)

    @property
    def last_accessed_at(self):
        return self.last_used_at

    @property
    def short_hash(self) -> str:
        """Hashning qisqartirilgan ko'rinishi (birinchi 12 belgi)."""
        return self.text_hash[:12]

    def is_reusable(self, *, now=None) -> bool:
        """A completed, schema-current, non-invalidated evaluation.

        The payload itself is additionally re-validated by the service layer
        before it is served, and an incompatible ``cache_schema_version`` is
        treated as invalid so it is re-graded instead of reused.
        """
        return (
            self.status == self.Status.COMPLETED
            and self.invalidated_at is None
            and self.cache_schema_version >= self.CACHE_SCHEMA_VERSION
            and bool(self.raw_result)
        )

    def lease_is_active(self, *, now=None) -> bool:
        now = now or timezone.now()
        return (
            self.status == self.Status.PROCESSING
            and bool(self.lease_owner)
            and self.lease_expires_at is not None
            and self.lease_expires_at > now
        )


class EssayRewriteCache(models.Model):
    """Persistent cache of improved essay text, keyed by essay + grading context."""

    text_hash = models.CharField(max_length=64, unique=True, db_index=True)
    essay_text = models.TextField()
    improved_content = models.TextField()
    hit_count = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Yaxshilangan esse keshi")
        verbose_name_plural = _("Yaxshilangan esse keshlari")
        ordering = ["-hit_count", "-last_used_at"]

    def __str__(self) -> str:
        return f"Rewrite cache {self.text_hash[:12]}… (×{self.hit_count})"


# ---------------------------------------------------------------------------
# Valid criterion IDs for the 12-mezon grading rubric
# ---------------------------------------------------------------------------
VALID_CRITERION_IDS = set(range(1, 13))  # {1, 2, ..., 12}


class EssayCriterionScore(models.Model):
    """
    Individual criterion score for the 12-mezon grading rubric.

    Each essay submission can have up to 12 criterion scores,
    each scored on a {0, 0.5, 1, 1.5, 2} scale (max 2 points each).
    Total max score: 12 × 2 = 24.
    """

    CRITERION_NAMES = {
        1: "Mavzuning to'liq va teran ochib berilishi",
        2: "Fikrning mantiqiy izchilligi va kompozitsion yaxlitlik",
        3: "Dalillash mahorati va misollar keltirilishi",
        4: "Publitsistik uslub me'yorlariga rioya qilingani",
        5: "So'z qo'llash aniqligi va boy lug'at zaxirasi",
        6: "Grammatik qoidalarga rioya etilgani",
        7: "Imlo (orfografiya) to'g'riligi va xatolar tahlili",
        8: "Tinish belgilari (punktuatsiya) to'g'ri qo'llangani",
        9: "Uslubiy xatolar va takrorlarning mavjud emasligi",
        10: "Matnning o'ziga xosligi va mustaqil fikrlash darajasi",
        11: "Matn hajmi",
        12: "Xulosaning asosli va tugallangan bo'lishi",
    }
    CRITERION_MAX_SCORES = {
        1: Decimal("2.0"),
        2: Decimal("2.0"),
        3: Decimal("2.0"),
        4: Decimal("1.5"),
        5: Decimal("1.5"),
        6: Decimal("1.5"),
        7: Decimal("2.0"),
        8: Decimal("1.5"),
        9: Decimal("1.5"),
        10: Decimal("1.5"),
        11: Decimal("1.5"),
        12: Decimal("1.5"),
    }

    IELTS_CRITERION_NAMES = {
        1: "Task Achievement / Task Response",
        2: "Coherence and Cohesion",
        3: "Lexical Resource",
        4: "Grammatical Range and Accuracy",
    }

    VALID_SCORES = {0, 0.5, 1, 1.5, 2}
    IELTS_VALID_SCORES = {Decimal(str(i * 0.5)) for i in range(0, 19)} | {
        i * 0.5 for i in range(0, 19)
    }

    submission = models.ForeignKey(
        EssaySubmission,
        on_delete=models.CASCADE,
        related_name="criteria",
        verbose_name=_("esse topshirish"),
    )
    criterion_id = models.PositiveSmallIntegerField(
        _("mezon raqami"),
        validators=[MinValueValidator(1), MaxValueValidator(12)],
        help_text=_("Mezon raqami (1-12)."),
    )
    name = models.CharField(
        _("mezon nomi"),
        max_length=100,
    )
    score = models.DecimalField(
        _("ball"),
        max_digits=3,
        decimal_places=1,
        validators=[MinValueValidator(0), MaxValueValidator(9)],
    )
    reason = models.TextField(
        _("izoh"),
        blank=True,
        default="",
    )

    class Meta:
        verbose_name = _("Mezon bali")
        verbose_name_plural = _("Mezon ballari")
        ordering = ["criterion_id"]
        unique_together = ("submission", "criterion_id")
        indexes = [
            models.Index(
                fields=["submission", "criterion_id"],
                name="idx_crit_sub_criterion",
            ),
        ]

    def __str__(self) -> str:
        is_ielts = self.name in self.IELTS_CRITERION_NAMES.values() or (
            self.submission_id
            and getattr(self.submission, "topic", None)
            and (
                self.submission.topic.subject == "english"
                or str(self.submission.topic.rubric_type).startswith("ielts")
            )
        )
        if is_ielts:
            return f"{self.name}: Band {self.score}/9.0"
        max_s = self.CRITERION_MAX_SCORES.get(self.criterion_id, Decimal("2.0"))
        return f"{self.name}: {self.score}/{max_s}"

    def clean(self):
        """Validate score is in allowed set {0, 0.5, 1, 1.5, 2} (or Band 0.0-9.0 for IELTS)."""
        from django.core.exceptions import ValidationError

        is_ielts = self.name in self.IELTS_CRITERION_NAMES.values() or (
            self.submission_id
            and getattr(self.submission, "topic", None)
            and (
                self.submission.topic.subject == "english"
                or str(self.submission.topic.rubric_type).startswith("ielts")
            )
        )
        if is_ielts:
            if (
                self.score not in self.IELTS_VALID_SCORES
                or self.score < 0
                or self.score > Decimal("9.0")
            ):
                raise ValidationError(
                    f"IELTS Band ball {self.score} yaroqsiz (0.0 dan 9.0 gacha 0.5 qadam bilan)."
                )
            return
        max_s = self.CRITERION_MAX_SCORES.get(self.criterion_id, Decimal("2.0"))
        if self.score not in self.VALID_SCORES or self.score > max_s:
            raise ValidationError(
                f"Ball {self.score} yaroqsiz (maksimal: {max_s}). Ruxsat etilgan ballar: {self.VALID_SCORES}"
            )


# ---------------------------------------------------------------------------
# AIConfig  (admin-editable AI router configuration, overrides .env)
# ---------------------------------------------------------------------------


class AIConfig(models.Model):
    """
    Admin-editable AI configuration stored in the database, overriding .env.

    This is the single source of truth for OpenRouter model selection:
    AI_TEXT_PRIMARY, AI_ESSAY_PRIMARY, AI_VISION_OCR, AI_FALLBACK_MODELS,
    AI_TIMEOUT_SECONDS, AI_DAILY_LIMIT.

    Only one row is expected (singleton pattern enforced by application logic).
    Admins can swap model slugs without redeploying, then click "Test connection"
    to verify the new model works before it is used by the AI router.
    """

    class Provider(models.TextChoices):
        OPENROUTER = "openrouter", _("OpenRouter")
        GROQ = "groq", _("Groq")

    # -- Singleton -----------------------------------------------------------
    is_active = models.BooleanField(
        _("faol"), default=True, help_text=_("Faqat bitta faol konfiguratsiya bo'ladi.")
    )
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ai_config_updates",
        verbose_name=_("yangilangan foydalanuvchi"),
    )

    # -- Primary models (env fallback when DB value is empty) ----------------
    ai_text_primary = models.CharField(
        _("AI matn modeli (primary)"),
        max_length=255,
        blank=True,
        default="",
        help_text=_(
            "OpenRouter model slug (masalan: nemotron-3-ultra). "
            ".env: AI_TEXT_PRIMARY. Bo'sh bo'lsa .env'dan o'qiladi."
        ),
    )
    ai_essay_primary = models.CharField(
        _("AI esse modeli (primary)"),
        max_length=255,
        blank=True,
        default="",
        help_text=_(
            "Essе baholash uchun OpenRouter model slug. "
            ".env: AI_ESSAY_PRIMARY (yoki ESSAY_DYNAMIC_AI_MODEL)."
        ),
    )
    ai_vision_ocr = models.CharField(
        _("AI vision/OCR modeli"),
        max_length=255,
        blank=True,
        default="",
        help_text=_(
            "OCR va tasvir tahlili uchun OpenRouter model slug. "
            ".env: AI_VISION_OCR."
        ),
    )

    # -- Fallback chain (ordered, DB overrides env) --------------------------
    ai_fallback_models = models.JSONField(
        _("AI fallback model zanjiri"),
        default=list,
        blank=True,
        help_text=_(
            "OpenRouter model sluglar ro'yxati (tartiblangan). "
            ".env: AI_FALLBACK_MODELS. Bo'sh bo'lfaql beacon faqat primary ishlatiladi."
        ),
    )

    # -- Timeouts / limits ----------------------------------------------------
    ai_timeout_seconds = models.PositiveIntegerField(
        _("AI so'rov timeouti (soniya)"),
        default=30,
        help_text=_(
            "OpenRouter so'rovi uchun READ timeout (sekundda). "
            ".env: AI_TIMEOUT_SECONDS."
        ),
    )
    ai_daily_limit = models.PositiveIntegerField(
        _("kunlik AI so'rov chegarasi"),
        default=0,
        help_text=_(
            "Kuniga mahall AI so'rovlar soni. 0 = chegara yo'q. "
            ".env: AI_DAILY_LIMIT."
        ),
    )

    class Meta:
        verbose_name = _("AI konfiguratsiyasi")
        verbose_name_plural = _("AI konfiguratsiyasi")

    def __str__(self) -> str:
        return f"AIConfig ({self.pk}) — yangilangan {self.updated_at:%d.%m.%Y %H:%M}"

    @classmethod
    def get_solo(cls) -> "AIConfig":
        """Return the active singleton config, creating defaults if none exist."""
        obj = cls.objects.filter(is_active=True).order_by("-updated_at").first()
        if obj is None:
            obj = cls.objects.create(is_active=True)
        return obj

    @property
    def text_primary(self) -> str:
        """DB value or env fallback."""
        from django.conf import settings as _s

        return (
            self.ai_text_primary
            or getattr(_s, "AI_TEXT_PRIMARY", "")
            or getattr(_s, "AI_EVALUATION_MODEL", "")
            or ""
        )

    @property
    def essay_primary(self) -> str:
        """DB value or env fallback (bridges ESSAY_DYNAMIC_AI_MODEL)."""
        from django.conf import settings as _s

        return (
            self.ai_essay_primary
            or getattr(_s, "AI_ESSAY_PRIMARY", "")
            or getattr(_s, "ESSAY_DYNAMIC_AI_MODEL", "")
            or getattr(_s, "OPENROUTER_AI_MODEL", "")
            or ""
        )

    @property
    def vision_ocr(self) -> str:
        """DB value or env fallback."""
        from django.conf import settings as _s

        return (
            self.ai_vision_ocr
            or getattr(_s, "AI_VISION_OCR", "")
            or getattr(_s, "OPENROUTER_VISION_MODEL", "")
            or ""
        )

    @property
    def fallback_models(self) -> list[str]:
        """DB value or env fallback."""
        from django.conf import settings as _s

        if self.ai_fallback_models:
            return [str(m).strip() for m in self.ai_fallback_models if str(m).strip()]
        env_fallbacks = getattr(_s, "AI_FALLBACK_MODELS", []) or []
        return [str(m).strip() for m in env_fallbacks if str(m).strip()]

    @property
    def timeout_seconds(self) -> int:
        from django.conf import settings as _s

        return self.ai_timeout_seconds or getattr(
            _s, "AI_TIMEOUT_SECONDS", 30
        )

    @property
    def daily_limit(self) -> int:
        from django.conf import settings as _s

        return self.ai_daily_limit or getattr(_s, "AI_DAILY_LIMIT", 0)


# ---------------------------------------------------------------------------
# AICallLog  (zero-PII audit log for every outbound AI call)
# ---------------------------------------------------------------------------


class AICallLog(models.Model):
    """
    Audit log of every outbound AI router call.

    Zero PII: never stores student names, emails, phone numbers or Telegram IDs.
    Fields: task_type, model_used, fallback_used, latency_ms, status,
    error_code, prompt_tokens, completion_tokens.
    """

    class Status(models.TextChoices):
        OK = "ok", _("Muvaffaqiyat")
        ERROR = "error", _("Xatolik")
        RATE_LIMITED = "rate_limited", _("Chegara tugagan")
        FALLBACK = "fallback", _("Fallback modelga o'tildi")

    class TaskType(models.TextChoices):
        ESSAY_GRADING = "essay_grading", _("Esse baholash")
        ESSAY_RESULT_ANALYSIS = "essay_result_analysis", _("Esse natija tahlili")
        EXAM_RESULT_ANALYSIS = "exam_result_analysis", _("Imtihon natija tahlili")
        TEXT_GENERATION = "text_generation", _("Matn yaratish")
        VISION_OCR = "vision_ocr", _("Vision / OCR")

    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True, db_index=True)
    task_type = models.CharField(
        _("vazifa turi"),
        max_length=32,
        choices=TaskType.choices,
        db_index=True,
    )
    model_used = models.CharField(
        _("ishlatilgan model"),
        max_length=255,
        db_index=True,
        help_text=_("Asl modelsi (fallbackdan oldin)."),
    )
    fallback_used = models.BooleanField(
        _("fallback ishlatildi"),
        default=False,
        help_text=_("Asl model ishlamagan holda fallback modelga o'tilganmi."),
    )
    fallback_model = models.CharField(
        _("fallback model"),
        max_length=255,
        blank=True,
        default="",
        help_text=_("Agar fallback bo'lsa, qaysi model ishlatildi."),
    )
    latency_ms = models.PositiveIntegerField(
        _("javob vaqti (ms)"),
        help_text=_("So'rovdan javob gacha o'tgan vaqt (millisekundda)."),
    )
    status = models.CharField(
        _("holat"),
        max_length=16,
        choices=Status.choices,
        db_index=True,
    )
    error_code = models.CharField(
        _("xatolik kodi"),
        max_length=32,
        blank=True,
        default="",
        help_text=_("HTTP status yoki provider xato kodi (masalan: 429, 500, 400)."),
    )
    prompt_tokens = models.PositiveIntegerField(
        _("prompt tokenlar"),
        default=0,
        help_text=_("Kirish tokenlari soni (PII-siz)."),
    )
    completion_tokens = models.PositiveIntegerField(
        _("javob tokenlar"),
        default=0,
        help_text=_("Chiqish tokenlari soni (PII-siz)."),
    )
    total_tokens = models.PositiveIntegerField(
        _("jami tokenlar"),
        default=0,
        help_text=_("prompt_tokens + completion_tokens."),
    )

    class Meta:
        verbose_name = _("AI so'rov logi")
        verbose_name_plural = _("AI so'rov loglari")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["task_type", "status", "created_at"]),
            models.Index(fields=["model_used", "created_at"]),
        ]

    def __str__(self) -> str:
        return (
            f"{self.get_task_type_display()} — {self.model_used} "
            f"({self.get_status_display()}, {self.latency_ms}ms)"
        )

    def save(self, *args, **kwargs):
        if not self.total_tokens:
            self.total_tokens = self.prompt_tokens + self.completion_tokens
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# EssayRubric  (admin-editable dynamic essay grading rubric)
# ---------------------------------------------------------------------------


class EssayRubric(models.Model):
    """
    Admin-editable dynamic essay grading rubric.

    Defines criteria, max scores, scale descriptors and few-shot samples
    used by the AI rubric grader. One rubric can be shared across many
    EssayTopic rows via EssayTopic.dynamic_rubric.
    """

    class Subject(models.TextChoices):
        UZBEK = "uzbek", _("Ona tili va adabiyot")
        ENGLISH = "english", _("Ingliz tili")
        GENERAL = "general", _("Umumiy")

    class Language(models.TextChoices):
        UZ = "uz", _("O'zbekcha")
        EN = "en", _("English")
        RU = "ru", _("Русский")

    name = models.CharField(_("rubrika nomi"), max_length=150)
    slug = models.SlugField(_("kalit (slug)"), max_length=80, unique=True)
    subject = models.CharField(
        _("fan / yo'nalish"),
        max_length=20,
        choices=Subject.choices,
        default=Subject.UZBEK,
        db_index=True,
    )
    description = models.TextField(_("tavsif"), blank=True, default="")
    system_instructions = models.TextField(
        _("qo'shimcha AI ko'rsatmalari"),
        blank=True,
        default="",
        help_text=_(
            "System prompt ichidagi rubrikaga oid qo'shimcha qoidalar "
            "(Prompt Caching uchun o'zgarmas qism)."
        ),
    )
    language = models.CharField(
        _("izoh tili"),
        max_length=10,
        choices=Language.choices,
        default=Language.UZ,
    )
    include_corrected_essay_default = models.BooleanField(
        _("tahrirlangan esseni sukut bo'yicha qaytarish"),
        default=False,
        help_text=_(
            "Yoqilganda — foydalanuvchi tarifi tekshirilmagan hollarda ham "
            "corrected_essay qaytariladi."
        ),
    )
    version = models.PositiveIntegerField(_("versiya"), default=1)
    is_active = models.BooleanField(_("faolmi"), default=True, db_index=True)
    is_default = models.BooleanField(_("asosiy rubrikami"), default=False, db_index=True)
    created_at = models.DateTimeField(_("yaratilgan"), auto_now_add=True)
    updated_at = models.DateTimeField(_("yangilangan"), auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_essay_rubrics",
        verbose_name=_("yaratgan admin"),
    )

    class Meta:
        verbose_name = _("Dinamik esse rubrikasi")
        verbose_name_plural = _("Dinamik esse rubrikalari")
        ordering = ["-is_default", "-updated_at"]
        indexes = [
            models.Index(
                fields=["subject", "is_active", "is_default"],
                name="idx_rubric_subj_act_def",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} (v{self.version})"


class EssayRubricCriterion(models.Model):
    """Individual criterion within a dynamic essay rubric."""

    rubric = models.ForeignKey(
        EssayRubric,
        on_delete=models.CASCADE,
        related_name="criteria",
        verbose_name=_("rubrika"),
    )
    code = models.SlugField(
        _("mezon kodi"),
        max_length=40,
        help_text=_(
            "JSON javobidagi barqaror kalit, masalan: topic_coverage, grammar."
        ),
    )
    name = models.CharField(_("mezon nomi"), max_length=150)
    description = models.TextField(_("tavsif / ko'rsatma"), blank=True, default="")
    max_score = models.DecimalField(
        _("maksimal ball"),
        max_digits=5,
        decimal_places=2,
        default=Decimal("10.00"),
        validators=[MinValueValidator(Decimal("0.50")), MaxValueValidator(Decimal("100.00"))],
    )
    scale_descriptors = models.JSONField(
        _("baholash shkalasi (0–3, 4–7, 8–10)"),
        default=default_rubric_scale_descriptors,
        blank=True,
        help_text=_(
            "JSON ro'yxat: [{\"min\": 0, \"max\": 3, \"label\": \"Past\", \"description\": \"...\"}, ...]"
        ),
    )
    order = models.PositiveSmallIntegerField(_("tartib"), default=1)
    is_active = models.BooleanField(_("faolmi"), default=True)

    class Meta:
        verbose_name = _("Rubrika mezoni")
        verbose_name_plural = _("Rubrika mezonlari")
        ordering = ["order", "pk"]
        unique_together = ("rubric", "code")
        indexes = [
            models.Index(fields=["rubric", "code"], name="uniq_rubric_criterion_code"),
        ]

    def __str__(self) -> str:
        return f"{self.rubric.slug} / {self.code}"


class EssayRubricSample(models.Model):
    """Few-shot calibration sample essay for a dynamic rubric."""

    class ScoreLevel(models.TextChoices):
        LOW = "low", _("Past (0–3)")
        MID = "mid", _("O'rta (4–7)")
        HIGH = "high", _("Yuqori (8–10)")

    rubric = models.ForeignKey(
        EssayRubric,
        on_delete=models.CASCADE,
        related_name="samples",
        verbose_name=_("rubrika"),
    )
    title = models.CharField(_("namuna sarlavhasi"), max_length=150)
    score_level = models.CharField(
        _("daraja"),
        max_length=20,
        choices=ScoreLevel.choices,
        default=ScoreLevel.HIGH,
    )
    essay_text = models.TextField(_("namuna esse matni"))
    expected_scores = models.JSONField(
        _("kutilgan ballar (JSON)"),
        default=dict,
        blank=True,
        help_text=_('Masalan: {"topic_coverage": 9, "grammar": 8}'),
    )
    expected_feedback = models.TextField(
        _("kutilgan izoh"), blank=True, default=""
    )
    order = models.PositiveSmallIntegerField(_("tartib"), default=1)
    is_active = models.BooleanField(_("faolmi"), default=True)

    class Meta:
        verbose_name = _("Namuna esse (few-shot)")
        verbose_name_plural = _("Namuna esselar (few-shot)")
        ordering = ["order", "pk"]

    def __str__(self) -> str:
        return f"{self.title} ({self.get_score_level_display()})"
