"""Versioned National Certificate / Attestation profiles and the Builder conformance check."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.tests.exam_profiles import OFFICIAL_LEVELS, PROFILES, SOURCES, check_test, practice_notice, profile_for_test
from apps.tests.mock_service import _get_or_create_mock_course
from apps.tests.models import Question, Test

pytestmark = pytest.mark.django_db
PASSWORD = "Fixture-password-1"  # synthetic test fixture


@pytest.fixture
def teacher():
    return User.objects.create_user(email="profile-teacher@example.test", role="teacher", password=PASSWORD)


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _test(teacher, layout, **extra):
    test = Test.objects.create(title="MS mock", course=_get_or_create_mock_course(teacher), created_by=teacher,
                               subject="uzbek", assessment_category="national_cert", time_limit_minutes=180, **extra)
    position = 1
    for qtype, count in layout:
        for _ in range(count):
            Question.objects.create(test=test, text=f"Q{position}", question_type=qtype, position=position)
            position += 1
    return test


def test_profiles_have_sources_versions_and_independent_tracks():
    for profile in PROFILES.values():
        assert profile.version and profile.sources
        assert all(key in SOURCES for key in profile.sources)
        assert profile.status in ("official", "practice_approximation")
    assert PROFILES["ms_uzbek"].total_tasks == 45 and PROFILES["ms_uzbek"].time_minutes == 180
    assert PROFILES["ms_chemistry"].total_tasks == 43 and PROFILES["ms_biology"].total_tasks == 43
    assert PROFILES["ms_law"].total_tasks == 45 and PROFILES["ms_law"].time_minutes == 90
    assert PROFILES["attestation_general"].status == "practice_approximation"
    assert PROFILES["attestation_general"].total_tasks == 50
    assert PROFILES["attestation_general"].track != PROFILES["ms_uzbek"].track
    assert [level["min"] for level in OFFICIAL_LEVELS] == [70.0, 65.0, 60.0, 55.0, 50.0, 46.0]


def test_profile_api_lists_and_filters(teacher):
    client = _client(teacher)
    data = client.get("/api/v1/exam-profiles/").data["profiles"]
    assert {p["key"] for p in data} >= {"ms_uzbek", "ms_chemistry", "ms_biology", "ms_law", "attestation_general"}
    att = client.get("/api/v1/exam-profiles/", {"track": "attestation"}).data["profiles"]
    assert [p["key"] for p in att] == ["attestation_general"]
    assert att[0]["sources"][0]["url"].startswith("https://")
    assert APIClient().get("/api/v1/exam-profiles/").status_code in (401, 403)


def test_uzbek_layout_matches_official_blocks_except_written_task(teacher):
    test = _test(teacher, [("MULTIPLE_CHOICE", 32), ("MATCHING", 3), ("INLINE_GAP_FILL", 9), ("written", 1)])
    report = check_test(test, profile_for_test(test))
    assert report["matches"] is True, report
    assert report["present_tasks"] == 45

    short = _test(teacher, [("MULTIPLE_CHOICE", 32), ("MATCHING", 3), ("INLINE_GAP_FILL", 9)])
    report = check_test(short, PROFILES["ms_uzbek"])
    assert report["matches"] is False
    assert {"code": "block_incomplete", "block": "O-2", "expected": 1, "present": 0} in report["issues"]


def test_profile_check_endpoint_is_owner_scoped(teacher):
    test = _test(teacher, [("MULTIPLE_CHOICE", 30)], )
    other = User.objects.create_user(email="profile-other@example.test", role="teacher", password=PASSWORD)
    assert _client(other).get(f"/api/v1/teacher/studio/tests/{test.pk}/profile-check/").status_code == 404
    report = _client(teacher).get(f"/api/v1/teacher/studio/tests/{test.pk}/profile-check/").data
    assert report["profile"] == "ms_uzbek" and report["matches"] is False
    codes = {issue["code"] for issue in report["issues"]}
    assert "block_incomplete" in codes and "block_type_mismatch" not in codes
    attestation = _client(teacher).get(
        f"/api/v1/teacher/studio/tests/{test.pk}/profile-check/", {"profile": "attestation_general"}).data
    assert attestation["status"] == "practice_approximation"


def test_classroom_quiz_has_no_profile_and_results_are_labelled_practice(teacher):
    quiz = _test(teacher, [("MULTIPLE_CHOICE", 5)])
    quiz.assessment_category = "classroom_quiz"
    quiz.exam_type = "general"
    assert profile_for_test(quiz) is None and practice_notice(quiz) is None
    quiz.assessment_category = "attestation"
    notice = practice_notice(quiz)
    assert notice["kind"] == "practice_estimate" and notice["official_levels"] is None
    quiz.assessment_category = "national_cert"
    assert practice_notice(quiz)["official_levels"][0]["level"] == "A+"
