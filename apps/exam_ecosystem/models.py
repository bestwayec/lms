"""Models for GRANDEC Test Ecosystem 2.0 (Sprint 1 foundation)."""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _


def default_duration_presets() -> list[int]:
    return [30, 45, 60, 90, 120, 150, 180]


class SubjectExamProfile(models.Model):
    """Admin-controlled registry defining exam rules, durations, and tools per subject."""

    subject_code = models.SlugField(
        _("fan kodi"),
        max_length=32,
        unique=True,
        db_index=True,
    )
    title_uz = models.CharField(_("nomi (UZ)"), max_length=120)
    title_ru = models.CharField(_("nomi (RU)"), max_length=120)
    title_en = models.CharField(_("nomi (EN)"), max_length=120)
    has_essay_module = models.BooleanField(
        _("esse moduli yoqilganmi"),
        default=False,
        help_text=_("Faqat ona_tili va ingliz_tili uchun True bo'lishi kerak."),
    )
    default_rasch_duration_minutes = models.PositiveSmallIntegerField(
        _("standart Rasch vaqti (daqiqa)"),
        default=120,
        validators=[MinValueValidator(5), MaxValueValidator(360)],
    )
    allowed_duration_presets = models.JSONField(
        _("ruxsat etilgan vaqt presetlari"),
        default=default_duration_presets,
        blank=True,
    )
    allow_custom_duration = models.BooleanField(
        _("ixtiyoriy vaqt (5–360) ruxsati"),
        default=True,
    )
    allow_unlimited_practice = models.BooleanField(
        _("vaqtsiz mashq ruxsati"),
        default=True,
    )
    exam_structure_json = models.JSONField(
        _("imtihon tuzilmasi"),
        default=dict,
        blank=True,
    )
    cbt_tools_json = models.JSONField(
        _("CBT vositalari"),
        default=dict,
        blank=True,
    )
    is_active = models.BooleanField(_("faolmi"), default=True, db_index=True)
    sort_order = models.PositiveSmallIntegerField(_("tartib"), default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Fan imtihon profili")
        verbose_name_plural = _("Fan imtihon profillari")
        ordering = ["sort_order", "subject_code"]

    def __str__(self) -> str:
        return f"{self.subject_code} ({self.title_uz})"

    def localized_title(self, lang: str = "uz") -> str:
        if lang == "ru":
            return self.title_ru or self.title_uz
        if lang == "en":
            return self.title_en or self.title_uz
        return self.title_uz


class UnifiedExamResult(models.Model):
    """Canonical Single Source of Truth for all exam, drill, live, and essay results."""

    class SourceMode(models.TextChoices):
        RASCH_MOCK = "rasch_mock", _("Rasch Mock")
        PIN_LIVE = "pin_live", _("PIN Live")
        TOPIC_DRILL = "topic_drill", _("Mavzuli mashq")
        ESSAY = "essay", _("Esse")

    class Status(models.TextChoices):
        IN_PROGRESS = "IN_PROGRESS", _("Jarayonda")
        SUBMITTED = "SUBMITTED", _("Topshirilgan")
        AI_PENDING = "AI_PENDING", _("AI baholash kutilyapti")
        GRADED = "GRADED", _("Baholangan")
        GRADING_FAILED_RETRYABLE = "GRADING_FAILED_RETRYABLE", _("Qayta urinish mumkin")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="unified_exam_results",
        verbose_name=_("o'quvchi"),
    )
    center = models.ForeignKey(
        "organizations.LearningCenter",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unified_exam_results",
        verbose_name=_("o'quv markazi"),
    )
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supervised_unified_results",
        verbose_name=_("ustoz"),
    )
    group = models.ForeignKey(
        "courses.StudentGroup",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unified_exam_results",
        verbose_name=_("guruh"),
    )
    subject_code = models.CharField(_("fan kodi"), max_length=32, db_index=True)
    source_mode = models.CharField(
        _("manba turi"),
        max_length=20,
        choices=SourceMode.choices,
        default=SourceMode.RASCH_MOCK,
        db_index=True,
    )
    status = models.CharField(
        _("holat"),
        max_length=32,
        choices=Status.choices,
        default=Status.SUBMITTED,
        db_index=True,
    )
    title = models.CharField(_("sarlavha"), max_length=255, blank=True, default="")
    exam = models.ForeignKey(
        "tests.Test",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unified_results",
    )
    attempt = models.ForeignKey(
        "tests.TestAttempt",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unified_results",
    )
    essay_submission = models.ForeignKey(
        "essays.EssaySubmission",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unified_results",
    )
    source_key = models.CharField(
        _("idempotent kalit"),
        max_length=120,
        unique=True,
        help_text=_("Masalan: attempt:123 yoki essay:456"),
    )

    raw_score = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"))
    max_score = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"))
    score_pct = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0.00"))
    accuracy_pct = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0.00"))
    rasch_theta = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True)
    rasch_se = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True)
    t_score_75 = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    grade_label = models.CharField(max_length=24, blank=True, default="")
    calibration_mode = models.CharField(max_length=24, blank=True, default="practice")
    explanation_json = models.JSONField(default=dict, blank=True)
    missed_item_ids = models.JSONField(default=list, blank=True)
    weak_topic_ids = models.JSONField(default=list, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Yagona imtihon natijasi")
        verbose_name_plural = _("Yagona imtihon natijalari")
        ordering = ["-completed_at", "-id"]
        indexes = [
            models.Index(
                fields=["user", "subject_code", "-completed_at"],
                name="idx_unires_user_subj_dt",
            ),
            models.Index(
                fields=["exam", "status", "completed_at"],
                name="idx_unires_exam_stat_dt",
            ),
            models.Index(
                fields=["center", "subject_code", "-completed_at"],
                name="idx_unires_ctr_subj_dt",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.source_key} [{self.subject_code}] {self.grade_label or self.status}"


class LivePinSession(models.Model):
    """Real-time 6-digit PIN live exam session with frozen snapshot & event sequence."""

    class Status(models.TextChoices):
        LOBBY_OPEN = "LOBBY_OPEN", _("Lobi ochiq")
        LOBBY_LOCKED = "LOBBY_LOCKED", _("Lobi yopilgan")
        RUNNING = "RUNNING", _("Jarayonda")
        PAUSED = "PAUSED", _("To'xtatilgan")
        ENDED = "ENDED", _("Yakunlangan")
        CALIBRATED = "CALIBRATED", _("Rasch kalibrlangan")

    ACTIVE_STATUSES = (
        Status.LOBBY_OPEN,
        Status.LOBBY_LOCKED,
        Status.RUNNING,
        Status.PAUSED,
    )

    pin_code = models.CharField(_("6 xonali PIN"), max_length=6, db_index=True)
    host_teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="hosted_live_sessions",
    )
    center = models.ForeignKey(
        "organizations.LearningCenter",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="live_pin_sessions",
    )
    group = models.ForeignKey(
        "courses.StudentGroup",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="live_pin_sessions",
    )
    test = models.ForeignKey(
        "tests.Test",
        on_delete=models.CASCADE,
        related_name="live_pin_sessions",
    )
    subject_code = models.CharField(max_length=32, db_index=True)
    title = models.CharField(max_length=255)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.LOBBY_OPEN,
        db_index=True,
    )

    # Flexible timing
    duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    is_untimed = models.BooleanField(default=False)
    started_at = models.DateTimeField(null=True, blank=True)
    deadline_at = models.DateTimeField(null=True, blank=True)
    paused_at = models.DateTimeField(null=True, blank=True)
    total_paused_seconds = models.PositiveIntegerField(default=0)
    extra_seconds = models.IntegerField(default=0)
    ended_at = models.DateTimeField(null=True, blank=True)

    # Anti-cheat & settings
    shuffle_questions = models.BooleanField(default=True)
    shuffle_options = models.BooleanField(default=True)
    reveal_answers = models.BooleanField(default=False)

    # Immutable snapshot of questions & keys at session creation
    frozen_snapshot_json = models.JSONField(default=dict, blank=True)
    event_seq = models.PositiveIntegerField(default=0)
    calibration_summary_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("PIN Live sessiya")
        verbose_name_plural = _("PIN Live sessiyalar")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["pin_code"],
                condition=models.Q(status__in=["LOBBY_OPEN", "LOBBY_LOCKED", "RUNNING", "PAUSED"]),
                name="uniq_active_live_pin_code",
            ),
        ]

    def __str__(self) -> str:
        return f"PIN {self.pin_code} — {self.title} [{self.status}]"


class LivePinParticipant(models.Model):
    """Student participant inside a LivePinSession with deterministic HMAC order."""

    class Status(models.TextChoices):
        JOINED = "JOINED", _("Qo'shilgan")
        IN_PROGRESS = "IN_PROGRESS", _("Yechmoqda")
        SUBMITTED = "SUBMITTED", _("Topshirgan")
        KICKED = "KICKED", _("Chiqarilgan")

    session = models.ForeignKey(
        LivePinSession,
        on_delete=models.CASCADE,
        related_name="participants",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="live_pin_participations",
    )
    attempt = models.ForeignKey(
        "tests.TestAttempt",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="live_pin_participants",
    )
    display_name = models.CharField(max_length=160)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.JOINED,
        db_index=True,
    )
    joined_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    question_order_json = models.JSONField(default=list, blank=True)
    option_orders_json = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = _("PIN Live ishtirokchi")
        verbose_name_plural = _("PIN Live ishtirokchilar")
        constraints = [
            models.UniqueConstraint(
                fields=["session", "user"],
                name="uniq_live_session_user",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.display_name} @ PIN {self.session.pin_code} [{self.status}]"


class LivePinEvent(models.Model):
    """Monotonically sequenced event log powering WS resync & HTTP polling fallback."""

    class EventType(models.TextChoices):
        LOBBY_UPDATE = "LOBBY_UPDATE", "LOBBY_UPDATE"
        SESSION_STARTED = "SESSION_STARTED", "SESSION_STARTED"
        SESSION_PAUSED = "SESSION_PAUSED", "SESSION_PAUSED"
        SESSION_RESUMED = "SESSION_RESUMED", "SESSION_RESUMED"
        TIME_EXTENDED = "TIME_EXTENDED", "TIME_EXTENDED"
        PARTICIPANT_SUBMITTED = "PARTICIPANT_SUBMITTED", "PARTICIPANT_SUBMITTED"
        PARTICIPANT_KICKED = "PARTICIPANT_KICKED", "PARTICIPANT_KICKED"
        SESSION_ENDED = "SESSION_ENDED", "SESSION_ENDED"
        SESSION_CALIBRATED = "SESSION_CALIBRATED", "SESSION_CALIBRATED"

    session = models.ForeignKey(
        LivePinSession,
        on_delete=models.CASCADE,
        related_name="events",
    )
    seq = models.PositiveIntegerField()
    event_type = models.CharField(max_length=32, choices=EventType.choices)
    payload_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("PIN Live hodisa")
        verbose_name_plural = _("PIN Live hodisalar")
        ordering = ["seq"]
        indexes = [
            models.Index(fields=["session", "seq"], name="idx_live_evt_sess_seq"),
        ]

    def __str__(self) -> str:
        return f"#{self.seq} {self.event_type} (PIN {self.session.pin_code})"


class StudentTopicMastery(models.Model):
    """Per-student, per-topic mastery tracker using EWMA (alpha=0.4) + uncertainty Elo."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="topic_masteries",
    )
    subject_code = models.CharField(max_length=32, db_index=True)
    topic_slug = models.SlugField(max_length=100)
    topic_title = models.CharField(max_length=200)
    section_title = models.CharField(max_length=160, blank=True, default="")
    mastery_score = models.FloatField(default=0.0)
    elo_theta = models.FloatField(default=0.0)
    attempts_count = models.PositiveIntegerField(default=0)
    correct_sum = models.FloatField(default=0.0)
    last_practiced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("Mavzu o'zlashtirish darajasi")
        verbose_name_plural = _("Mavzu o'zlashtirish darajalari")
        constraints = [
            models.UniqueConstraint(
                fields=["user", "subject_code", "topic_slug"],
                name="uniq_student_subject_topic_mastery",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "subject_code", "mastery_score"],
                name="idx_mastery_user_subj_score",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user_id}:{self.subject_code}:{self.topic_slug} ({self.mastery_score:.2f})"


class TopicHomeworkAssignment(models.Model):
    """Lightweight post-exam weak-topic homework assignment for a teacher's group."""

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="assigned_topic_homeworks",
    )
    group = models.ForeignKey(
        "courses.StudentGroup",
        on_delete=models.CASCADE,
        related_name="topic_homeworks",
    )
    center = models.ForeignKey(
        "organizations.LearningCenter",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="topic_homeworks",
    )
    source_test = models.ForeignKey(
        "tests.Test",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="derived_topic_homeworks",
    )
    source_live_session = models.ForeignKey(
        LivePinSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="derived_topic_homeworks",
    )
    subject_code = models.CharField(max_length=32, db_index=True)
    title = models.CharField(max_length=255)
    topic_slugs_json = models.JSONField(default=list, blank=True)
    question_count = models.PositiveIntegerField(default=15)
    difficulty = models.CharField(max_length=20, default="mixed")
    due_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("Mavzuli uy vazifasi")
        verbose_name_plural = _("Mavzuli uy vazifalari")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title} ({self.group_id})"


class CurriculumTopic(models.Model):
    """Admin-managed canonical or custom curriculum topic per subject."""

    subject_code = models.CharField(_("fan kodi"), max_length=32, db_index=True)
    slug = models.SlugField(_("mavzu kodi"), max_length=100, db_index=True)
    title_uz = models.CharField(_("nomi (UZ)"), max_length=200)
    title_ru = models.CharField(_("nomi (RU)"), max_length=200, blank=True, default="", db_default="")
    title_en = models.CharField(_("nomi (EN)"), max_length=200, blank=True, default="", db_default="")
    section_title = models.CharField(_("bo'lim / kategoriya"), max_length=160, blank=True, default="", db_default="")
    sort_order = models.PositiveSmallIntegerField(_("tartib"), default=100, db_default=100)
    is_active = models.BooleanField(_("faolmi"), default=True, db_default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("O'quv dasturi mavzusi")
        verbose_name_plural = _("O'quv dasturi mavzulari")
        ordering = ["subject_code", "sort_order", "slug"]
        constraints = [
            models.UniqueConstraint(
                fields=["subject_code", "slug"],
                name="uniq_curriculum_topic_subject_slug",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.subject_code}:{self.slug} — {self.title_uz}"

    def localized_title(self, lang: str = "uz") -> str:
        if lang == "ru":
            return self.title_ru or self.title_uz
        if lang == "en":
            return self.title_en or self.title_uz
        return self.title_uz
