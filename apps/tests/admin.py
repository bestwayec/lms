"""Admin configuration for tests app."""

from django.contrib import admin
from django import forms
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.http import urlencode

from .models import (
    AttemptSectionProgress,
    Choice,
    ExamScoringProfile,
    ExamSection,
    ExamWrittenBridge,
    GapBlank,
    GapResponse,
    MatchingOption,
    MatchingPair,
    MatchingPrompt,
    MatchingResponse,
    Question,
    RashCalibration,
    RashEditorialDecision,
    RashExamPackage,
    RashImportRecord,
    ReadingPassage,
    StudentAnswer,
    Test,
    TestAttempt,
)


class RashSuperuserAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RashExamPackage)
class RashExamPackageAdmin(RashSuperuserAdmin):
    list_display = ("identifier", "mode", "source_origin", "revision", "review_confirmed", "distribution_confirmed", "published_at")
    fields = ("identifier", "mode", "source_origin", "test", "revision", "source_digest", "manifest_digest", "attribution",
              "review_confirmed", "distribution_confirmed", "classroom_distribution_confirmed",
              "scoring_policy", "rubric_approved_at", "rubric_approved_by", "rubric_approval_reference",
              "published_at", "supersedes", "superseded_at", "issue_review")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    @admin.display(description="Editorial issues")
    def issue_review(self, obj):
        url = reverse("admin:tests_rasheditorialdecision_add")
        return format_html_join(
            "",
            "<p>{} <a href='{}?package={}&amp;issue={}'>Record decision</a></p>",
            ((issue, url, obj.pk, urlencode({"value": issue}).removeprefix("value="))
             for issue in obj.editorial_issues),
        )


@admin.register(RashImportRecord)
class RashImportRecordAdmin(RashSuperuserAdmin):
    list_display = ("id", "filename", "source_format", "mode", "dry_run", "status", "actor", "created_at")
    list_filter = ("source_format", "mode", "status", "dry_run")
    fields = ("actor", "source_format", "filename", "source_digest", "manifest_digest", "mode",
              "dry_run", "status", "package", "summary", "issues", "created_at", "rolled_back_at")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False


class RashEditorialDecisionForm(forms.ModelForm):
    class Meta:
        model = RashEditorialDecision
        fields = ("package", "issue", "proposal", "decision", "reason")

    def clean(self):
        data = super().clean()
        package = data.get("package")
        if package and data.get("issue") not in package.editorial_issues:
            self.add_error("issue", "Select an issue recorded in the current source manifest.")
        return data


@admin.register(RashEditorialDecision)
class RashEditorialDecisionAdmin(RashSuperuserAdmin):
    form = RashEditorialDecisionForm
    list_display = ("package", "issue", "decision", "reviewer", "decided_at")
    readonly_fields = ("reviewer", "manifest_digest", "decided_at")

    def has_add_permission(self, request):
        return request.user.is_superuser

    def save_model(self, request, obj, form, change):
        obj.reviewer = request.user
        obj.manifest_digest = obj.package.manifest_digest
        super().save_model(request, obj, form, change)


@admin.register(RashCalibration)
class RashCalibrationAdmin(RashSuperuserAdmin):
    list_display = ("package", "version", "eligible_count", "synthetic", "approved_at", "approved_by")
    list_filter = ("synthetic", "approved_at")
    fields = ("package", "version", "dataset_digest", "reference", "mean", "standard_deviation",
              "eligible_count", "diagnostics", "difficulties", "synthetic", "approved_at", "approved_by")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False


class ChoiceInline(admin.TabularInline):
    model = Choice
    extra = 2
    ordering = ["position"]


class GapBlankInline(admin.TabularInline):
    model = GapBlank
    extra = 1
    ordering = ["position"]


class MatchingPromptInline(admin.TabularInline):
    model = MatchingPrompt
    extra = 2
    ordering = ["position"]


class MatchingOptionInline(admin.TabularInline):
    model = MatchingOption
    extra = 2
    ordering = ["position"]


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("text", "test", "question_type", "points", "position")
    list_filter = ("question_type", "test")
    search_fields = ("text",)

    def get_inlines(self, request, obj=None):
        if obj is None:
            return [ChoiceInline]
        qtype = str(obj.question_type)
        if qtype in ("gap_fill", "INLINE_GAP_FILL", "text", "SHORT_ANSWER"):
            return [GapBlankInline]
        if qtype in ("matching",):
            return [MatchingPromptInline, MatchingOptionInline]
        if qtype in (
            "single",
            "multiple",
            "MULTIPLE_CHOICE",
            "MAP_LABELING",
            "HEADING_MATCHING",
            "MATCHING",
            "TRUE_FALSE_NOT_GIVEN",
        ):
            return [ChoiceInline]
        return [ChoiceInline]


@admin.register(Test)
class TestAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "course",
        "difficulty",
        "status",
        "time_limit_minutes",
        "max_attempts",
        "is_active",
        "scoring_profile",
    )
    list_filter = ("status", "difficulty", "is_active", "course")
    search_fields = ("title", "description", "subject")
    actions = ["archive_selected_tests", "restore_selected_tests"]

    @admin.action(description="Tanlangan testlarni arxivlash")
    def archive_selected_tests(self, request, queryset):
        for test in queryset:
            test.status = "archived"
            test.is_active = False
            test.save(update_fields=["status", "is_active", "updated_at"])
        self.message_user(request, "Testlar muvaffaqiyatli arxivlandi.")

    @admin.action(description="Tanlangan testlarni qoralamaga qaytarish")
    def restore_selected_tests(self, request, queryset):
        for test in queryset:
            test.status = "draft"
            test.is_active = True
            test.save(update_fields=["status", "is_active", "updated_at"])
        self.message_user(request, "Testlar qoralamaga qaytarildi.")

    def delete_model(self, request, obj):
        from django.contrib import messages
        from apps.tests.admin_test_service import check_safe_deletion
        is_safe, reason, _ = check_safe_deletion(obj)
        if not is_safe:
            messages.error(request, f"Xavfsiz o'chirish taqiqlandi: {reason}")
            return
        super().delete_model(request, obj)


class StudentAnswerInline(admin.TabularInline):
    model = StudentAnswer
    extra = 0
    readonly_fields = ("question", "is_correct", "answered_at")


@admin.register(ExamSection)
class ExamSectionAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "test", "order", "duration_minutes", "weight")
    list_filter = ("code", "test")


@admin.register(ReadingPassage)
class ReadingPassageAdmin(admin.ModelAdmin):
    list_display = ("title", "test", "section", "order")
    list_filter = ("test",)


@admin.register(GapBlank)
class GapBlankAdmin(admin.ModelAdmin):
    list_display = ("question", "position", "answer_text")
    list_filter = ("question__test",)


@admin.register(MatchingPrompt)
class MatchingPromptAdmin(admin.ModelAdmin):
    list_display = ("question", "position", "text")


@admin.register(MatchingOption)
class MatchingOptionAdmin(admin.ModelAdmin):
    list_display = ("question", "position", "text")


@admin.register(MatchingPair)
class MatchingPairAdmin(admin.ModelAdmin):
    list_display = ("prompt", "correct_option")


@admin.register(ExamWrittenBridge)
class ExamWrittenBridgeAdmin(admin.ModelAdmin):
    list_display = (
        "attempt",
        "question",
        "essay_submission",
        "rubric_version",
        "created_at",
    )
    readonly_fields = ("attempt", "question", "answer", "created_at")


@admin.register(AttemptSectionProgress)
class AttemptSectionProgressAdmin(admin.ModelAdmin):
    list_display = ("attempt", "section", "started_at", "completed_at")
    readonly_fields = ("attempt", "section", "started_at")


@admin.register(ExamScoringProfile)
class ExamScoringProfileAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "version",
        "is_active",
        "is_verified",
        "certificate_min_percentage",
        "created_at",
    )
    list_filter = ("is_active", "is_verified")


@admin.register(GapResponse)
class GapResponseAdmin(admin.ModelAdmin):
    list_display = ("answer", "blank_position", "response_text")
    readonly_fields = ("answer",)


@admin.register(MatchingResponse)
class MatchingResponseAdmin(admin.ModelAdmin):
    list_display = ("answer", "prompt", "selected_option")
    readonly_fields = ("answer",)


@admin.register(TestAttempt)
class TestAttemptAdmin(admin.ModelAdmin):
    list_display = (
        "student",
        "test",
        "status",
        "score",
        "percentage",
        "is_passed",
        "started_at",
    )
    list_filter = ("status", "is_passed")
    search_fields = ("student__email", "test__title")
    inlines = [StudentAnswerInline]


@admin.register(StudentAnswer)
class StudentAnswerAdmin(admin.ModelAdmin):
    list_display = ("attempt", "question", "is_correct", "answered_at")
    list_filter = ("is_correct",)
    readonly_fields = ("written_word_count",)
