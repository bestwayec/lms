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
