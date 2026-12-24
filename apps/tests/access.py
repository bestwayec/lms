"""
apps/tests/access.py

Unified test access control used by /tests list, /tests/:id detail, and
/tests/:id/start. Every access decision flows through this single source of
truth so students, teachers and admins see consistent data everywhere.

Lifecycle enforced:
    DRAFT -> REVIEW -> PUBLISHED -> ARCHIVED

Student visibility: only PUBLISHED tests (per access_type / group rules).
Teacher/Admin visibility: all statuses, with a clear preview/archive banner.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.db.models import Count, Q

from apps.accounts.access import is_platform_admin

from .models import Question, Test


@dataclass(frozen=True)
class TestAccessResult:
    """Outcome of an access check."""

    allowed: bool
    reason: str = ""
    code: str = ""  # e.g. "DRAFT", "ARCHIVED", "ACCESS_DENIED", "QUESTIONS_REQUIRED"
    banner: str = ""  # user-facing Uzbek banner message
    is_preview: bool = False  # admin/teacher preview mode (not counted in stats)


class TestAccessService:
    """
    Single source of truth for test access.

    Rules:
        - Student: sees/starts only PUBLISHED tests (subject to access_type /
          assigned_group / PRO gating handled by callers).
        - Teacher / Admin / CenterAdmin: sees all statuses. DRAFT/REVIEW show a
          "Preview" banner; ARCHIVED shows an "Arxivlangan" banner. Previews are
          excluded from statistics, ratings and vedomost.
        - Unpublished tests never leak into student lists or "Test topilmadi"
          errors for staff — staff always get a clear banner instead.
    """

    #: A test can only be published when it has at least this many questions.
    MIN_QUESTIONS_TO_PUBLISH: int = 1

    @classmethod
    def can_view(cls, user: Any, test: Test) -> TestAccessResult:
        """Whether ``user`` may view ``test`` (list/detail)."""
        if not user or not user.is_authenticated:
            return TestAccessResult(
                allowed=False,
                reason="Not authenticated",
                code="AUTH_REQUIRED",
                banner="Iltimos, tizimga kiring.",
            )

        role = getattr(user, "role", "student")
        is_staff = role in ("admin", "teacher", "center_admin") or is_platform_admin(
            user
        ) or getattr(user, "is_superuser", False)

        status = test.status

        if status == Test.Status.PUBLISHED:
            return TestAccessResult(allowed=True)

        if status in (Test.Status.DRAFT, Test.Status.REVIEW):
            if is_staff:
                return TestAccessResult(
                    allowed=True,
                    code=status.upper(),
                    is_preview=True,
                    banner=cls._preview_banner(status),
                )
            return TestAccessResult(
                allowed=False,
                reason=f"Test is {status}",
                code=status.upper(),
                banner="Bu test hali e'lon qilinmagan.",
            )

        if status == Test.Status.ARCHIVED:
            if is_staff:
                return TestAccessResult(
                    allowed=True,
                    code="ARCHIVED",
                    is_preview=True,
                    banner="Bu test arxivlangan. Faqat ko'rib chiqish uchun mo'ljallangan.",
                )
            return TestAccessResult(
                allowed=False,
                reason="Test is archived",
                code="ARCHIVED",
                banner="Bu test arxivlangan va o'quvchilarga yashirin.",
            )

        return TestAccessResult(
            allowed=False,
            reason=f"Unknown status {status}",
            code="UNKNOWN_STATUS",
            banner="Bu testga kirish ruxsati yo'q.",
        )

    @classmethod
    def can_start(cls, user: Any, test: Test) -> TestAccessResult:
        """Whether ``user`` may start an attempt on ``test``."""
        view = cls.can_view(user, test)
        if not view.allowed:
            return TestAccessResult(
                allowed=False,
                reason=view.reason,
                code=view.code,
                banner=view.banner,
            )

        role = getattr(user, "role", "student")
        is_staff = role in ("admin", "teacher", "center_admin") or is_platform_admin(
            user
        ) or getattr(user, "is_superuser", False)

        if test.status != Test.Status.PUBLISHED and not is_staff:
            return TestAccessResult(
                allowed=False,
                reason=f"Test is {test.status}",
                code=test.status.upper(),
                banner="Bu test hali topshirishda mavjud emas.",
            )

        return TestAccessResult(allowed=True)

    @classmethod
    def can_publish(cls, test: Test) -> TestAccessResult:
        """Whether a test may be moved to PUBLISHED.

        Guards:
            - question_count >= MIN_QUESTIONS_TO_PUBLISH
            - every MCQ question has a correct_option / answer key set
        """
        q_count = test.questions.count()
        if q_count < cls.MIN_QUESTIONS_TO_PUBLISH:
            return TestAccessResult(
                allowed=False,
                reason="No questions",
                code="QUESTIONS_REQUIRED",
                banner=(
                    "Testni e'lon qilishingiz uchun kamida "
                    f"{cls.MIN_QUESTIONS_TO_PUBLISH} ta savol kiritilishi kerak."
                ),
            )

        missing_keys = cls._questions_without_answer_keys(test)
        if missing_keys:
            return TestAccessResult(
                allowed=False,
                reason="Missing answer keys",
                code="MISSING_ANSWER_KEYS",
                banner=(
                    "Quyidagi savollarga to'g'ri javob kaliti belgilanmagan: "
                    + ", ".join(str(p) for p in missing_keys[:5])
                    + ("..." if len(missing_keys) > 5 else "")
                ),
            )

        return TestAccessResult(allowed=True)

    @classmethod
    def filter_viewable(cls, queryset, user: Any):
        """Return a queryset filtered to tests the user may view."""
        if not user or not user.is_authenticated:
            return queryset.filter(status=Test.Status.PUBLISHED)

        role = getattr(user, "role", "student")
        is_staff = role in ("admin", "teacher", "center_admin") or is_platform_admin(
            user
        ) or getattr(user, "is_superuser", False)

        if is_staff:
            return queryset

        return queryset.filter(status=Test.Status.PUBLISHED)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _preview_banner(status: str) -> str:
        if status == Test.Status.DRAFT:
            return "Bu test qoralama holatda. Faqat siz (admin/ustoz) ko'ra olasiz; o'quvchilarga ko'rinmaydi."
        if status == Test.Status.REVIEW:
            return "Bu test ko'rib chiqilmoqda. O'quvchilarga hali ochilmagan."
        return "Bu testga preview orqali kirdingiz."

    @staticmethod
    def _questions_without_answer_keys(test: Test) -> list[int]:
        """Return question positions lacking an authoritative answer key."""
        from apps.tests.models import Choice

        missing: list[int] = []
        for q in test.questions.only("id", "position", "question_type").order_by(
            "position"
        ):
            qtype = q.question_type
            if qtype in (
                Question.QuestionType.SINGLE_CHOICE,
                Question.QuestionType.MULTIPLE_CHOICE,
                Question.QuestionType.MAP_LABELING,
                Question.QuestionType.HEADING_MATCHING,
                Question.QuestionType.TRUE_FALSE_NOT_GIVEN,
                Question.QuestionType.MATCHING,
                Question.QuestionType.LEGACY_MULTIPLE,
                Question.QuestionType.LEGACY_MATCHING,
                Question.QuestionType.MATCHING_MATRIX,
            ):
                if not Choice.objects.filter(question=q, is_correct=True).exists():
                    missing.append(q.position)
            elif qtype in (
                Question.QuestionType.TEXT_MATCH,
                Question.QuestionType.SHORT_ANSWER,
                Question.QuestionType.GAP_FILL,
                Question.QuestionType.INLINE_GAP_FILL,
                Question.QuestionType.DUAL_OPEN_CALC,
            ):
                has_text = bool((q.correct_text or "").strip())
                if qtype == Question.QuestionType.GAP_FILL:
                    if not has_text and not q.gap_blanks.exists():
                        missing.append(q.position)
                elif not has_text:
                    missing.append(q.position)
        return missing
