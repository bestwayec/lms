from django.contrib import admin

from .models import SubjectExamProfile, UnifiedExamResult


@admin.register(SubjectExamProfile)
class SubjectExamProfileAdmin(admin.ModelAdmin):
    list_display = (
        "subject_code",
        "title_uz",
        "has_essay_module",
        "default_rasch_duration_minutes",
        "allow_custom_duration",
        "allow_unlimited_practice",
        "is_active",
        "sort_order",
    )
    list_filter = ("has_essay_module", "is_active")
    search_fields = ("subject_code", "title_uz", "title_ru", "title_en")
    ordering = ("sort_order", "subject_code")


@admin.register(UnifiedExamResult)
class UnifiedExamResultAdmin(admin.ModelAdmin):
    list_display = (
        "source_key",
        "user",
        "subject_code",
        "source_mode",
        "status",
        "grade_label",
        "score_pct",
        "completed_at",
    )
    list_filter = ("subject_code", "source_mode", "status")
    search_fields = ("source_key", "title", "user__email")
    raw_id_fields = ("user", "center", "teacher", "group", "exam", "attempt", "essay_submission")
