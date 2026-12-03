"""Keep assessment content stable once real students have answered it.

StudentAnswer rows cascade from Question, and attempt deadlines and grading read
the live Test row. Editing questions, answer keys or timing after a real attempt
exists would therefore change an exam underneath an ongoing attempt or erase
historical answers. Authoring tools call these guards before mutating content.
A published assessment with attempts is revised by duplicating it as a new
version, which leaves the original attempts, answers and results untouched.
"""

from __future__ import annotations

from apps.tests.models import Test, TestAttempt

# Test fields that change how an in-progress attempt is timed or graded.
ATTEMPT_SENSITIVE_FIELDS = frozenset({
    "time_limit_minutes",
    "scoring_type",
    "scoring_profile",
    "exam_type",
    "pass_percentage",
    "is_keyless",
})


class ContentLocked(Exception):
    def __init__(self, code: str, detail: str, state: dict[str, int]):
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.state = state

    def payload(self) -> dict:
        return {"detail": self.detail, "code": self.code, "attempts": self.state,
                "can_duplicate": self.code != "rash_manifest_required"}


def attempt_state(test: Test) -> dict[str, int]:
    real = TestAttempt.objects.filter(test=test, is_preview=False)
    return {
        "in_progress": real.filter(status=TestAttempt.Status.IN_PROGRESS).count(),
        "total": real.count(),
    }


def assert_content_editable(test: Test) -> None:
    """Reject question, answer-key, section and passage changes after real attempts."""
    state = attempt_state(test)
    if hasattr(test, "rash_package"):
        raise ContentLocked("rash_manifest_required", "Use a reviewed RASH manifest for changes to this package.", state)
    if state["in_progress"]:
        raise ContentLocked(
            "active_attempts",
            "Testni hozir o'quvchilar ishlamoqda. Savollar va javob kalitlari urinish davomida "
            "o'zgarmasligi uchun tahrirlash bloklandi. Yangi versiya uchun testdan nusxa oling.",
            state,
        )
    if state["total"]:
        raise ContentLocked(
            "has_attempts",
            "Bu test bo'yicha o'quvchi javoblari saqlangan. Tarixiy natijalarni saqlash uchun "
            "savollarni o'zgartirish o'rniga testdan yangi versiya (nusxa) yarating.",
            state,
        )


def assert_test_duplicable(test: Test) -> None:
    if hasattr(test, "rash_package"):
        raise ContentLocked("rash_manifest_required", "Use a reviewed RASH manifest to create a new version.", attempt_state(test))


def assert_settings_editable(test: Test, changed_fields) -> None:
    """Timing and scoring may not change while a real attempt is in progress."""
    if set(changed_fields) & {"exam_type", "subject", "access_type", "audience_mode", "scoring_profile", "status"} and hasattr(test, "rash_package"):
        raise ContentLocked("rash_manifest_required", "Use the approved publication workflow for this package.", attempt_state(test))
    sensitive = sorted(set(changed_fields) & ATTEMPT_SENSITIVE_FIELDS)
    if not sensitive:
        return
    state = attempt_state(test)
    if state["in_progress"]:
        raise ContentLocked(
            "active_attempts",
            "Faol urinishlar tugaguncha vaqt va baholash sozlamalarini o'zgartirib bo'lmaydi: "
            + ", ".join(sensitive),
            state,
        )
