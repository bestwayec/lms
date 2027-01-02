"""
Tests app URL configuration.

Endpoints:
    GET  /api/tests/                             — Testlar ro'yxati
    GET  /api/tests/{id}/                        — Test tafsilotlari (savollar bilan)
    POST /api/tests/{id}/start/                  — Testni boshlash
    GET  /api/tests/attempts/{id}/               — Attempt status + timer + javoblar
    POST /api/tests/attempts/{id}/save-answer/   — Javob auto-save
    POST /api/tests/attempts/{id}/submit/        — Testni yakunlash
    POST /api/tests/attempts/{id}/finalize/     — Kutilayotgan yozma bahoni yakunlash
"""

from django.urls import path

from . import views, views_rash, views_blitz, views_converter, views_mistakes, views_omr, views_placement, views_teacher_inspector

app_name = "tests"

urlpatterns = [
    path("attempts/<int:attempt_id>/rash-external-essay/", views_rash.external_essay_view, name="rash-external-essay"),
    path("attempts/<int:attempt_id>/rash-external-essay/evidence/", views_rash.external_essay_evidence_view, name="rash-external-essay-evidence"),
    path("rash/assignments/<int:assignment_id>/telegram-summary/", views_rash.group_summary_view, name="rash-group-summary"),
    # -- Teacher Mistake Inspector & Analytics ---------------------------------
    path(
        "teacher/tests/<int:test_id>/analytics/",
        views_teacher_inspector.TeacherTestAnalyticsView.as_view(),
        name="teacher-test-analytics",
    ),
    path(
        "teacher/attempts/<int:attempt_id>/details/",
        views_teacher_inspector.TeacherAttemptDetailsView.as_view(),
        name="teacher-attempt-details",
    ),
    path(
        "teacher/attempts/<int:attempt_id>/update-score/",
        views_teacher_inspector.TeacherUpdateAttemptScoreView.as_view(),
        name="teacher-attempt-update-score",
    ),
    path(
        "<int:test_id>/analytics/",
        views_teacher_inspector.TeacherTestAnalyticsView.as_view(),
        name="test-analytics",
    ),
    path(
        "attempts/<int:attempt_id>/details/",
        views_teacher_inspector.TeacherAttemptDetailsView.as_view(),
        name="attempt-details",
    ),
    path(
        "attempts/<int:attempt_id>/update-score/",
        views_teacher_inspector.TeacherUpdateAttemptScoreView.as_view(),
        name="attempt-update-score",
    ),

    # -- Test CRUD ------------------------------------------------------------
    path(
        "",
        views.TestListView.as_view(),
        name="test-list",
    ),
    path(
        "<int:pk>/",
        views.TestDetailView.as_view(),
        name="test-detail",
    ),
    path(
        "<int:pk>/gradebook/",
        views.TestGradebookView.as_view(),
        name="test-gradebook",
    ),
    path(
        "<int:pk>/item-analysis/",
        views.TestItemAnalysisView.as_view(),
        name="test-item-analysis",
    ),
    path(
        "<int:pk>/recalculate-rasch/",
        views.RecalculateRaschView.as_view(),
        name="recalculate-rasch",
    ),

    # -- Attempt lifecycle ----------------------------------------------------
    path(
        "<int:test_id>/start/",
        views.StartAttemptView.as_view(),
        name="start-attempt",
    ),
    path(
        "attempts/<int:pk>/",
        views.AttemptDetailView.as_view(),
        name="attempt-detail",
    ),
    path(
        "save-batch/",
        views.SaveBatchAnswerView.as_view(),
        name="save-batch-global",
    ),
    path(
        "attempts/<int:attempt_id>/save-batch/",
        views.SaveBatchAnswerView.as_view(),
        name="save-batch",
    ),
    path(
        "attempts/<int:attempt_id>/save-answer/",
        views.SaveAnswerView.as_view(),
        name="save-answer",
    ),
    path(
        "attempts/<int:attempt_id>/check-answer/",
        views.CheckPracticeAnswerView.as_view(),
        name="check-practice-answer",
    ),
    path(
        "attempts/<int:attempt_id>/session-takeover/",
        views.SessionTakeoverView.as_view(),
        name="session-takeover",
    ),
    path(
        "attempts/<int:attempt_id>/heartbeat/",
        views.AttemptHeartbeatView.as_view(),
        name="attempt-heartbeat",
    ),
    path(
        "attempts/<int:attempt_id>/listening/<int:part_id>/play/",
        views.ListeningScheduleView.as_view(),
        name="listening-schedule-play",
    ),
    path(
        "attempts/<int:attempt_id>/listening/<int:part_id>/audio/",
        views.ListeningAudioStreamView.as_view(),
        name="listening-audio-stream",
    ),
    path(
        "attempts/<int:attempt_id>/questions/<int:question_id>/speaking/",
        views.AttemptSpeakingUploadView.as_view(),
        name="attempt-speaking-upload",
    ),
    path(
        "attempts/<int:attempt_id>/submit/",
        views.SubmitAttemptView.as_view(),
        name="submit-attempt",
    ),
    path(
        "attempts/<int:attempt_id>/finalize/",
        views.FinalizeAttemptView.as_view(),
        name="finalize-attempt",
    ),
    path(
        "attempts/<int:attempt_id>/report-violation/",
        views.ReportViolationView.as_view(),
        name="report-violation",
    ),
    # -- 24/7 AI Tutor & Diagnostics ------------------------------------------
    path(
        "results/<int:result_id>/diagnostics/",
        views.ResultDiagnosticsView.as_view(),
        name="result-diagnostics",
    ),
    path(
        "results/<int:result_id>/questions/<int:question_id>/explain/",
        views.ResultQuestionExplainView.as_view(),
        name="result-question-explain",
    ),
    path(
        "socratic-tutor/",
        views.SocraticTutorExplainView.as_view(),
        name="socratic-tutor",
    ),
    path(
        "questions/<int:question_id>/explain-mistake/",
        views.QuestionExplainMistakeView.as_view(),
        name="question-explain-mistake",
    ),
    # -- Fast Key-Based Mock Tests --------------------------------------------
    path(
        "mock/create/",
        views.QuickMockCreateView.as_view(),
        name="quick-mock-create",
    ),
    path(
        "mock/join/",
        views.QuickMockJoinView.as_view(),
        name="quick-mock-join",
    ),
    path(
        "mock/<int:test_id>/leaderboard/",
        views.MockLeaderboardView.as_view(),
        name="mock-leaderboard",
    ),
    # -- 5-Minute Smart Onboarding Placement Quiz -----------------------------
    path(
        "placement-quiz/",
        views_placement.placement_quiz_view,
        name="placement-quiz",
    ),
    path(
        "placement-quiz/submit/",
        views_placement.placement_quiz_submit_view,
        name="placement-quiz-submit",
    ),
    # -- OMR Answer Sheet Auto-Scanner ----------------------------------------
    path(
        "scan-omr/",
        views_omr.ScanOMRView.as_view(),
        name="scan-omr",
    ),
    path(
        "scan-omr/confirm/",
        views_omr.ConfirmOMRView.as_view(),
        name="scan-omr-confirm",
    ),
    path(
        "scan-omr/batch/",
        views_omr.TitulBatchScanView.as_view(),
        name="scan-omr-batch",
    ),
    path(
        "scan-omr/batch/<str:batch_id>/item/<int:item_index>/",
        views_omr.TitulBatchItemUpdateView.as_view(),
        name="scan-omr-batch-item-update",
    ),
    path(
        "scan-omr/batch/<str:batch_id>/report/<str:fmt>/",
        views_omr.TitulBatchReportView.as_view(),
        name="scan-omr-batch-report",
    ),
    # -- AI Document-to-Test Converter & Adaptive Re-test --------------------
    path(
        "ai-convert-document/",
        views_converter.AiConvertDocumentView.as_view(),
        name="ai-convert-document",
    ),
    path(
        "ai-save-converted/",
        views_converter.AiSaveConvertedTestView.as_view(),
        name="ai-save-converted",
    ),
    path(
        "smart-create/",
        views_converter.AiSaveConvertedTestView.as_view(),
        name="smart-create-test",
    ),
    path(
        "attempts/<int:attempt_id>/generate-retest/",
        views_mistakes.GenerateRetestView.as_view(),
        name="generate-retest",
    ),
    path(
        "mistake-vault/",
        views_mistakes.MistakeVaultView.as_view(),
        name="mistake-vault",
    ),
    path(
        "mistake-vault/retry/",
        views_mistakes.RetryMistakesView.as_view(),
        name="mistake-vault-retry",
    ),
    path(
        "mistake-vault/<int:question_id>/",
        views_mistakes.MistakeItemActionView.as_view(),
        name="mistake-vault-item-action",
    ),
    path(
        "mistake-vault/<int:question_id>/record-review/",
        views_mistakes.MistakeRecordReviewView.as_view(),
        name="mistake-vault-record-review",
    ),
    # -- English IELTS & CEFR Evidence & Writing Evaluator --------------------
    path(
        "writing/evaluate/",
        views.EvaluateWritingView.as_view(),
        name="evaluate-writing",
    ),
    path(
        "attempts/<int:attempt_id>/certificate-card/",
        views.CertificateCardView.as_view(),
        name="certificate-card",
    ),
    path(
        "english/blueprints/",
        views.EnglishBlueprintsView.as_view(),
        name="english-blueprints",
    ),
    path(
        "daily-blitz/",
        views_blitz.DailyBlitzView.as_view(),
        name="daily-blitz",
    ),
]
