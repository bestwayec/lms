from apps.tests import views as views_tests
from django.urls import include, path

from apps.accounts import google_auth as google_auth_views
from apps.accounts import views_telegram_auth as tg_auth_v1
from apps.telegram_app.views import tma_auth_view as telegram_webapp_auth
from apps.accounts import views as views_accounts
from apps.accounts import views_gamification
from apps.tests import views_conversion_jobs
from . import (
    views_crm,
    views_attendance,
    views_billing,
    views_reports,
    views_tuition,
    views_essays,
    views_essay_rubrics,
    views_games,
    views_panel,
    views_parents,
    views_school,
    views_tournaments,
    views_dashboard,
    views_english,
    views_essay_studio,
    views_feedback,
    views_question_issues,
    views_referral,
    views_branches,
    views_private_files,
    views_homework,
    views_classroom,
    views_teacher_english,
    views_resources,
    views_admin_stage2,
    views_ai_analysis,
    views_teacher_grants,
    views_titul,
    views_target,
    views_group_rasch,
    admin_delete,
)
from apps.exam_ecosystem import views as views_eco
from apps.exam_ecosystem import views_live as views_eco_live
from apps.exam_ecosystem import views_post_exam as views_eco_post
from apps.exam_ecosystem import views_profile as views_eco_profile
from apps.exam_ecosystem import views_smart_paste as views_eco_sp
from apps.exam_ecosystem import views_sprint2 as views_eco_s2
from apps.exam_ecosystem import views_topics as views_eco_topics
from apps.organizations import views as views_enterprise
from apps.tests import (
    views_access_codes,
    views_blitz,
    integrity as views_integrity,
    views_bmb_diagnostics,
    views_converter,
    views_learning,
    views_mistakes,
    views_national_mock,
    views_omr,
    views_placement,
    views_rash_admin,
    views_studio,
    views_teacher_inspector,
    json_bulk_import,
)
from . import views_teacher_exports

app_name = "webapi"

urlpatterns = [
    # -- RASH Complete 1.0: Smart Builder 2.0, Universal Import, Calibration, Readiness, Certificates --
    path("rash/builder/scaffold/", views_rash_admin.rash_builder_scaffold_view, name="rash-builder-scaffold"),
    path("rash/builder/inspect/", views_rash_admin.rash_builder_inspect_view, name="rash-builder-inspect"),
    path("rash/builder/question-bank/", views_rash_admin.rash_builder_question_bank_view, name="rash-builder-question-bank"),
    path("rash/builder/save/", views_rash_admin.rash_builder_save_view, name="rash-builder-create"),
    path("rash/builder/<int:test_id>/save/", views_rash_admin.rash_builder_save_view, name="rash-builder-update"),
    path("rash/builder/<int:test_id>/publish/", views_rash_admin.rash_builder_publish_view, name="rash-builder-publish"),
    path("rash/builder/<int:test_id>/export/", views_rash_admin.rash_builder_export_view, name="rash-builder-export"),
    path("rash/imports/preview/", views_rash_admin.rash_import_preview_view, name="rash-import-preview"),
    path("rash/imports/commit/", views_rash_admin.rash_import_commit_view, name="rash-import-commit"),
    path("rash/imports/", views_rash_admin.rash_import_history_view, name="rash-import-history"),
    path("rash/imports/<int:record_id>/rollback/", views_rash_admin.rash_import_rollback_view, name="rash-import-rollback"),
    path("rash/certificates/", views_rash_admin.rash_certificates_list_view, name="rash-certificates-list"),
    path("panel/rash/readiness/", views_rash_admin.panel_rash_readiness_view, name="panel-rash-readiness"),
    path("panel/rash/packages/register/", views_rash_admin.panel_rash_register_package_view, name="panel-rash-register-package"),
    path("panel/rash/telegram-outbox/", views_rash_admin.panel_rash_telegram_outbox_view, name="panel-rash-telegram-outbox"),
    path("panel/rash/telegram-outbox/retry-failed/", views_rash_admin.panel_rash_telegram_outbox_retry_failed_view, name="panel-rash-telegram-outbox-retry-failed"),
    path("panel/rash/telegram-outbox/<int:msg_id>/retry/", views_rash_admin.panel_rash_telegram_outbox_retry_view, name="panel-rash-telegram-outbox-retry"),
    path("panel/rash/packages/<int:package_id>/calibrations/", views_rash_admin.panel_rash_package_calibrations_view, name="panel-rash-calibrations"),
    path("panel/rash/packages/<int:package_id>/calibrations/export-cohort/", views_rash_admin.panel_rash_export_cohort_view, name="panel-rash-export-cohort"),
    path("panel/rash/packages/<int:package_id>/calibrations/estimate/", views_rash_admin.panel_rash_estimate_calibration_view, name="panel-rash-estimate-calibration"),
    path("panel/rash/packages/<int:package_id>/calibrations/import/", views_rash_admin.panel_rash_import_calibration_view, name="panel-rash-import-calibration"),
    path("panel/rash/packages/<int:package_id>/recalculate/", views_rash_admin.panel_rash_recalculate_view, name="panel-rash-recalculate"),
    path("panel/rash/calibrations/<int:calibration_id>/", views_rash_admin.panel_rash_calibration_detail_view, name="panel-rash-calibration-detail"),
    path("panel/rash/calibrations/<int:calibration_id>/impact/", views_rash_admin.panel_rash_calibration_impact_view, name="panel-rash-calibration-impact"),
    path("panel/rash/calibrations/<int:calibration_id>/approve/", views_rash_admin.panel_rash_calibration_approve_view, name="panel-rash-calibration-approve"),
    path("panel/rash/calibrations/<int:calibration_id>/reject/", views_rash_admin.panel_rash_calibration_reject_view, name="panel-rash-calibration-reject"),
    path("panel/rash/calibrations/<int:calibration_id>/supersede/", views_rash_admin.panel_rash_calibration_supersede_view, name="panel-rash-calibration-supersede"),
    path("panel/rash/certificates/<str:number>/revoke/", views_rash_admin.panel_rash_certificate_revoke_view, name="panel-rash-cert-revoke"),
    path("panel/rash/certificates/<str:number>/reinstate/", views_rash_admin.panel_rash_certificate_reinstate_view, name="panel-rash-cert-reinstate"),
    path("panel/rash/certificates/<int:result_id>/regenerate/", views_rash_admin.panel_rash_certificate_regenerate_view, name="panel-rash-cert-regenerate"),

    # -- Teacher & Student Classroom 6.0 ------------------------------------
    path("classroom/", include("apps.webapi.urls_classroom")),

    # -- Teacher Studio (test builder, assignment, item analysis) -----------
    path("teacher/studio/parse/", views_studio.studio_parse_view, name="studio-parse"),
    path("teacher/studio/fast-paste/preview/", views_studio.studio_fast_paste_preview_view, name="studio-fast-paste-preview"),
    path("teacher/studio/format-chemistry/", views_studio.studio_format_chemistry_view, name="studio-format-chemistry"),
    path("teacher/studio/clipboard-image/", views_studio.studio_clipboard_image_view, name="studio-clipboard-image"),
    path("teacher/studio/templates/", views_studio.studio_templates_view, name="studio-templates"),
    path("teacher/studio/validate/", views_studio.studio_validate_view, name="studio-validate"),
    path("teacher/studio/package/validate/", views_studio.studio_package_validate_view, name="studio-package-validate"),
    path("teacher/studio/package/import/", views_studio.studio_package_import_view, name="studio-package-import"),
    path("teacher/studio/media/", views_studio.studio_media_view, name="studio-media"),
    path("teacher/studio/import-file/", views_studio.studio_import_file_view, name="studio-import-file"),
    path("teacher/studio/bank/", views_studio.studio_question_bank_view, name="studio-question-bank"),
    path("learning/overview/", views_learning.learning_overview_view, name="learning-overview"),
    path("learning/review/", views_learning.review_due_view, name="learning-review"),
    path("learning/review/<int:card_id>/answer/", views_learning.review_answer_view, name="learning-review-answer"),
    path("learning/bookmarks/", views_learning.bookmark_view, name="learning-bookmark"),
    path("subjects/uzbek/center/", views_learning.uzbek_center_view, name="uzbek-center"),
    path("subjects/<str:subject>/center/", views_learning.subject_center_view, name="subject-center"),
    path("teacher/studio/tests/", views_studio.studio_tests_view, name="studio-tests"),
    path("teacher/studio/tests/<int:test_id>/", views_studio.studio_test_detail_view, name="studio-test-detail"),
    path("teacher/studio/tests/<int:test_id>/preview/", views_studio.studio_live_preview_view, name="studio-test-live-preview"),
    path("teacher/studio/tests/<int:test_id>/link-passage/", views_studio.studio_link_passage_view, name="studio-test-link-passage"),
    path("teacher/studio/tests/<int:test_id>/reorder-questions/", views_studio.studio_reorder_questions_view, name="studio-test-reorder-questions"),
    path("teacher/studio/tests/<int:test_id>/duplicate-question/", views_studio.studio_duplicate_question_view, name="studio-test-duplicate-question"),
    path("teacher/studio/tests/<int:test_id>/bulk-edit/", views_studio.studio_bulk_edit_view, name="studio-test-bulk-edit"),
    path("teacher/studio/rash-library/", views_studio.studio_rash_library_view, name="studio-rash-library"),
    path("teacher/studio/tests/<int:test_id>/draft-history/", views_studio.studio_draft_history_view, name="studio-draft-history"),
    path("teacher/studio/tests/<int:test_id>/package/", views_studio.studio_package_export_view, name="studio-test-package"),
    path("teacher/studio/tests/<int:test_id>/readiness/", views_studio.studio_readiness_view, name="studio-test-readiness"),
    path("teacher/studio/tests/<int:test_id>/profile-check/", views_studio.studio_profile_check_view, name="studio-test-profile-check"),
    path("teacher/studio/tests/<int:test_id>/report/", views_studio.studio_exam_report_view, name="studio-test-report"),
    path("teacher/studio/tests/<int:test_id>/print/", views_studio.studio_print_view, name="studio-test-print"),
    path("teacher/studio/tests/<int:test_id>/report/export/", views_studio.studio_exam_export_view, name="studio-test-report-export"),
    path("teacher/studio/tests/<int:test_id>/report/students/<int:attempt_id>/", views_studio.studio_student_review_view, name="studio-test-student-review"),
    path("exam-profiles/", views_studio.exam_profiles_view, name="exam-profiles"),
    path("teacher/studio/tests/<int:test_id>/duplicate/", views_studio.studio_duplicate_view, name="studio-test-duplicate"),
    path("teacher/studio/tests/<int:test_id>/export/", views_studio.studio_export_view, name="studio-test-export"),
    path("teacher/studio/tests/<int:test_id>/publish/", views_studio.studio_publish_view, name="studio-test-publish"),
    path("teacher/studio/tests/<int:test_id>/assign/", views_studio.studio_assign_view, name="studio-test-assign"),
    path("teacher/studio/tests/<int:test_id>/analysis/", views_studio.studio_analysis_view, name="studio-test-analysis"),
    path("teacher/studio/tests/<int:test_id>/convert-to-rash/", views_studio.studio_convert_to_rash_view, name="studio-test-convert-to-rash"),
    path("teacher/studio/tests/<int:test_id>/revisions/", views_studio.studio_rash_revisions_view, name="studio-test-revisions"),
    # -- Teacher Mistake Inspector & Test Analytics -------------------------
    path(
        "teacher/tests/<int:test_id>/analytics/",
        views_teacher_inspector.TeacherTestAnalyticsView.as_view(),
        name="webapi-teacher-test-analytics",
    ),
    path(
        "teacher/attempts/<int:attempt_id>/details/",
        views_teacher_inspector.TeacherAttemptDetailsView.as_view(),
        name="webapi-teacher-attempt-details",
    ),
    path(
        "teacher/attempts/<int:attempt_id>/update-score/",
        views_teacher_inspector.TeacherUpdateAttemptScoreView.as_view(),
        name="webapi-teacher-attempt-update-score",
    ),
    path(
        "tests/<int:test_id>/analytics/",
        views_teacher_inspector.TeacherTestAnalyticsView.as_view(),
        name="webapi-test-analytics",
    ),
    path(
        "tests/attempts/<int:attempt_id>/details/",
        views_teacher_inspector.TeacherAttemptDetailsView.as_view(),
        name="webapi-attempt-details",
    ),
    path(
        "tests/attempts/<int:attempt_id>/update-score/",
        views_teacher_inspector.TeacherUpdateAttemptScoreView.as_view(),
        name="webapi-attempt-update-score",
    ),
    path("dashboard/", views_dashboard.StudentDashboardView.as_view(), name="student-dashboard"),
    path("english/center/", views_english.EnglishCenterView.as_view(), name="english-center"),
    path("english/teacher/workspace/", views_teacher_english.TeacherEnglishWorkspaceView.as_view(), name="english-teacher-workspace"),
    path("english/teacher/export/", views_teacher_english.TeacherEnglishExportView.as_view(), name="english-teacher-export"),
    path("essays/ocr/", views_essay_studio.essay_ocr_view, name="essays-ocr"),
    path("essays/image-submit/", views_essay_studio.essay_image_submit_view, name="essays-image-submit"),
    path("essays/custom/", views_essay_studio.essay_custom_view, name="essays-custom"),
    path("essays/<int:submission_id>/autosave/", views_essay_studio.essay_autosave_view, name="essays-autosave"),
    path("feedback/", views_feedback.FeedbackView.as_view(), name="user-feedback"),
    path("feedback/public/", views_feedback.PublicFeedbackListView.as_view(), name="public-feedback-list"),
    path("feedback/mine/", views_feedback.MyFeedbackView.as_view(), name="my-feedback"),
    path("feedback/question-issue/", views_question_issues.QuestionIssueView.as_view(), name="question-issue"),
    path("panel/feedback/questions/", views_question_issues.AdminQuestionIssueGroupsView.as_view(), name="panel-question-issues"),
    path("panel/feedback/", views_feedback.AdminFeedbackListView.as_view(), name="panel-feedback-list"),
    path("panel/feedback/<int:pk>/", views_feedback.AdminFeedbackDetailView.as_view(), name="panel-feedback-detail"),
    path(
        "tests/import-json/",
        json_bulk_import.bulk_json_test_import_view,
        name="webapi-test-import-json",
    ),
    path(
        "tests/access-codes/redeem/",
        views_access_codes.RedeemTeacherAccessCodeView.as_view(),
        name="webapi-test-access-code-redeem",
    ),
    path(
        "teacher/access-codes/",
        views_access_codes.TeacherAccessCodeListCreateView.as_view(),
        name="webapi-teacher-access-codes",
    ),
    path(
        "teacher/access-codes/<int:code_id>/deactivate/",
        views_access_codes.TeacherAccessCodeDeactivateView.as_view(),
        name="webapi-teacher-access-code-deactivate",
    ),
    path(
        "attempts/<int:attempt_id>/sync-answers/",
        views_bmb_diagnostics.SyncAttemptAnswersView.as_view(),
        name="webapi-attempt-sync-answers",
    ),
    path(
        "attempts/<int:attempt_id>/integrity-event/",
        views_integrity.AttemptIntegrityEventView.as_view(),
        name="webapi-attempt-integrity-event",
    ),
    path(
        "teacher/tests/<int:test_id>/item-analysis/",
        views_bmb_diagnostics.TeacherTestItemAnalysisView.as_view(),
        name="webapi-teacher-test-item-analysis",
    ),
    path(
        "error-notebook/",
        views_bmb_diagnostics.ErrorNotebookListView.as_view(),
        name="webapi-error-notebook-list",
    ),
    path(
        "error-notebook/<int:entry_id>/practice/",
        views_bmb_diagnostics.ErrorNotebookPracticeView.as_view(),
        name="webapi-error-notebook-practice",
    ),
    # -- Wave B: Umumrespublika Jonli Mock, QR Certificates & Cached AI Explain --
    path(
        "national-mocks/",
        views_national_mock.NationalMockListView.as_view(),
        name="webapi-national-mock-list",
    ),
    path(
        "national-mocks/<int:event_id>/register/",
        views_national_mock.NationalMockRegisterView.as_view(),
        name="webapi-national-mock-register",
    ),
    path(
        "national-mocks/<int:event_id>/start/",
        views_national_mock.NationalMockStartView.as_view(),
        name="webapi-national-mock-start",
    ),
    path(
        "national-mocks/<int:event_id>/leaderboard/",
        views_national_mock.NationalMockLeaderboardView.as_view(),
        name="webapi-national-mock-leaderboard",
    ),
    path(
        "admin/national-mocks/",
        views_national_mock.AdminNationalMockCreateView.as_view(),
        name="webapi-admin-national-mock-create",
    ),
    path(
        "admin/national-mocks/<int:event_id>/",
        views_national_mock.AdminNationalMockDeleteView.as_view(),
        name="webapi-admin-national-mock-delete",
    ),
    path(
        "admin/national-mocks/<int:event_id>/finalize/",
        views_national_mock.AdminNationalMockFinalizeView.as_view(),
        name="webapi-admin-national-mock-finalize",
    ),
    path(
        "panel/force-delete/<str:entity_type>/<int:pk>/",
        admin_delete.admin_force_delete_view,
        name="webapi-panel-force-delete",
    ),
    path(
        "results/<int:result_id>/certificate/",
        views_national_mock.IssueResultCertificateView.as_view(),
        name="webapi-result-certificate-issue",
    ),
    path(
        "certificates/verify/<str:code>/",
        views_national_mock.PublicCertificateVerifyView.as_view(),
        name="webapi-certificate-verify",
    ),
    path(
        "attempts/<int:attempt_id>/questions/<int:question_id>/explain/",
        views_national_mock.CachedAiQuestionExplainView.as_view(),
        name="webapi-attempt-question-explain",
    ),
    path(
        "tests/<int:pk>/",
        views_tests.TestDetailView.as_view(),
        name="webapi-test-detail",
    ),
    path(
        "tests/<int:test_id>/start/",
        views_tests.StartAttemptView.as_view(),
        name="webapi-test-start",
    ),
    path(
        "tests/<int:test_id>/gradebook/",
        views_tests.TestGradebookView.as_view(),
        name="webapi-test-gradebook",
    ),
    path(
        "tests/<int:test_id>/item-analysis/",
        views_tests.TestItemAnalysisView.as_view(),
        name="webapi-test-item-analysis",
    ),
    path(
        "tests/<int:test_id>/recalculate-rasch/",
        views_tests.RecalculateRaschView.as_view(),
        name="webapi-test-recalculate-rasch",
    ),
    # -- Teacher CRM, Quotas & Financial Overview (1-3 Modullar) --------
    path(
        "panel/teachers/<int:teacher_id>/allocate-quota/",
        views_panel.allocate_teacher_quota_view,
        name="panel-teacher-allocate-quota",
    ),
    path(
        "courses/groups/<int:group_id>/students/<int:student_id>/activate-quota/",
        views_panel.activate_student_quota_view,
        name="activate-student-quota",
    ),
    path(
        "courses/groups/<int:group_id>/finance-summary/",
        views_crm.group_finance_summary_view,
        name="group-finance-summary",
    ),
    path(
        "courses/groups/<int:group_id>/record-payment/",
        views_crm.record_group_payment_view,
        name="group-record-payment",
    ),
    path(
        "courses/groups/<int:group_id>/send-payment-reminders/",
        views_crm.send_group_payment_reminders_view,
        name="group-send-payment-reminders",
    ),
    path(
        "payments/scan-receipt/",
        views_crm.scan_receipt_view,
        name="payments-scan-receipt",
    ),
    path(
        "subscriptions/verify-receipt/",
        views_billing.verify_receipt_view,
        name="subscriptions-verify-receipt",
    ),
    # -- AI Vocabulary Generator & Spaced Repetition (4-Modul) -----------
    path("vocabulary/", include("apps.vocabulary.urls")),
    # -- 5-Minute Placement Quiz & Multi-Subject Switcher ----------------
    path("tests/conversion-jobs/", views_conversion_jobs.converter_jobs_view, name="conversion-jobs"),
    path("tests/conversion-jobs/<int:job_id>/", views_conversion_jobs.converter_job_view, name="conversion-job"),
    path("tests/conversion-jobs/<int:job_id>/review/", views_conversion_jobs.converter_review_view, name="conversion-review"),
    path("tests/conversion-jobs/<int:job_id>/handoff/", views_conversion_jobs.converter_handoff_view, name="conversion-handoff"),
    path("tests/conversion-jobs/<int:job_id>/sources/<int:source_id>/diagrams/<int:diagram_id>/",
         views_conversion_jobs.converter_diagram_view, name="conversion-diagram-preview"),
    path("tests/conversion-jobs/<int:job_id>/sources/<int:source_id>/pages/<int:page>/",
         views_conversion_jobs.converter_source_preview_view, name="conversion-source-preview"),
    path("tests/conversion-jobs/<int:job_id>/sources/<int:source_id>/", views_conversion_jobs.converter_source_view, name="conversion-source"),
    path(
        "tests/ai-convert-document/",
        views_converter.AiConvertDocumentView.as_view(),
        name="webapi-tests-ai-convert",
    ),
    path(
        "tests/ai-save-converted/",
        views_converter.AiSaveConvertedTestView.as_view(),
        name="webapi-tests-ai-save",
    ),
    path(
        "tests/attempts/<int:attempt_id>/generate-retest/",
        views_mistakes.GenerateRetestView.as_view(),
        name="webapi-tests-generate-retest",
    ),
    path(
        "tests/mistake-vault/",
        views_mistakes.MistakeVaultView.as_view(),
        name="webapi-tests-mistake-vault",
    ),
    path(
        "tests/mistake-vault/retry/",
        views_mistakes.RetryMistakesView.as_view(),
        name="webapi-tests-mistake-vault-retry",
    ),
    path(
        "tests/mistake-vault/<int:question_id>/",
        views_mistakes.MistakeItemActionView.as_view(),
        name="webapi-tests-mistake-vault-item-action",
    ),
    path(
        "tests/mistake-vault/<int:question_id>/record-review/",
        views_mistakes.MistakeRecordReviewView.as_view(),
        name="webapi-tests-mistake-vault-record-review",
    ),
    path(
        "results/<int:result_id>/weak-topics/",
        views_mistakes.ResultWeakTopicsView.as_view(),
        name="webapi-results-weak-topics",
    ),
    path(
        "results/<int:result_id>/practice-mistakes/",
        views_mistakes.ResultPracticeMistakesView.as_view(),
        name="webapi-results-practice-mistakes",
    ),
    path(
        "results/<int:result_id>/ai-analysis/",
        views_ai_analysis.result_ai_analysis_view,
        name="webapi-results-ai-analysis",
    ),
    path(
        "auth/capabilities/",
        views_teacher_grants.auth_capabilities_view,
        name="webapi-auth-capabilities",
    ),
    path(
        "auth/target/",
        views_target.StudentTargetView.as_view(),
        name="webapi-auth-target",
    ),
    # -- Large-Group Teacher Exam Sessions & 1PL Rasch Calibration -----------
    path(
        "teacher/groups/<int:group_id>/exams/",
        views_group_rasch.teacher_group_exams_list_view,
        name="webapi-teacher-group-exams",
    ),
    path(
        "teacher/groups/<int:group_id>/exams/open/",
        views_group_rasch.teacher_group_open_exam_view,
        name="webapi-teacher-group-open-exam",
    ),
    path(
        "teacher/groups/<int:group_id>/exams/<int:test_id>/rasch-results/",
        views_group_rasch.teacher_group_rasch_results_view,
        name="webapi-teacher-group-rasch-results",
    ),
    path(
        "teacher/groups/<int:group_id>/exams/<int:test_id>/recalculate-rasch/",
        views_group_rasch.teacher_group_recalculate_rasch_view,
        name="webapi-teacher-group-recalculate-rasch",
    ),
    path(
        "teacher/groups/<int:group_id>/exams/<int:test_id>/export-excel/",
        views_group_rasch.teacher_group_export_excel_view,
        name="webapi-teacher-group-export-excel",
    ),
    path(
        "panel/teachers/<int:teacher_id>/grants/",
        views_teacher_grants.panel_teacher_grants_view,
        name="webapi-panel-teacher-grants",
    ),
    path(
        "bmb/profiles/",
        views_titul.bmb_profiles_view,
        name="webapi-bmb-profiles",
    ),
    path(
        "tests/<int:test_id>/titul-pdf/",
        views_titul.titul_pdf_view,
        name="webapi-test-titul-pdf",
    ),
    path(
        "tests/<int:test_id>/titul-bulk-entry/",
        views_titul.titul_bulk_entry_view,
        name="webapi-test-titul-bulk-entry",
    ),
    path(
        "tests/<int:test_id>/export-excel/",
        views_titul.titul_export_excel_view,
        name="webapi-test-export-excel",
    ),
    path(
        "tests/<int:test_id>/titul-recalculate/",
        views_titul.titul_recalculate_view,
        name="webapi-test-titul-recalculate",
    ),
    path(
        "rash/teacher/workspace/",
        views_rash_admin.rash_teacher_workspace_view,
        name="rash-teacher-workspace",
    ),
    path(
        "tests/placement-quiz/",
        views_placement.placement_quiz_view,
        name="tests-placement-quiz",
    ),
    path(
        "tests/placement-quiz/submit/",
        views_placement.placement_quiz_submit_view,
        name="tests-placement-quiz-submit",
    ),
    path(
        "tests/daily-blitz/",
        views_blitz.DailyBlitzView.as_view(),
        name="tests-daily-blitz",
    ),
    path("subjects/", views_placement.subjects_list_view, name="subjects-list"),
    path(
        "profile/active-subject/",
        views_eco_profile.ActiveSubjectView.as_view(),
        name="profile-active-subject",
    ),
    path(
        "panel/ecosystem/subject-profiles/",
        views_eco.PanelSubjectProfilesView.as_view(),
        name="panel-ecosystem-subject-profiles",
    ),
    path(
        "panel/ecosystem/subject-profiles/<slug:subject_code>/",
        views_eco.PanelSubjectProfileDetailView.as_view(),
        name="panel-ecosystem-subject-profile-detail",
    ),
    path(
        "panel/ecosystem/audit-events/",
        views_eco.PanelEcosystemAuditEventsView.as_view(),
        name="panel-ecosystem-audit-events",
    ),
    path(
        "ecosystem/results/summary/",
        views_eco.ResultsSummaryView.as_view(),
        name="ecosystem-results-summary",
    ),
    path(
        "ecosystem/results/history/",
        views_eco.ResultsHistoryView.as_view(),
        name="ecosystem-results-history",
    ),
    path(
        "ecosystem/results/<int:result_id>/",
        views_eco.ResultDetailView.as_view(),
        name="ecosystem-result-detail",
    ),
    path(
        "ecosystem/center/overview/",
        views_eco.CenterOverviewView.as_view(),
        name="ecosystem-center-overview",
    ),
    path(
        "ecosystem/attempts/<int:attempt_id>/timer/",
        views_eco_s2.AttemptTimerStatusView.as_view(),
        name="ecosystem-attempt-timer",
    ),
    path(
        "ecosystem/attempts/<int:attempt_id>/time-control/",
        views_eco_s2.AttemptTimeControlView.as_view(),
        name="ecosystem-attempt-time-control",
    ),
    path(
        "ecosystem/exams/<int:test_id>/bulk-time-control/",
        views_eco_s2.ExamBulkTimeControlView.as_view(),
        name="ecosystem-exam-bulk-time-control",
    ),
    path(
        "ecosystem/exams/<int:test_id>/active-attempts/",
        views_eco_s2.ExamActiveAttemptsView.as_view(),
        name="ecosystem-exam-active-attempts",
    ),
    path(
        "ecosystem/exams/<int:test_id>/diagnostics/",
        views_eco_s2.ExamDiagnosticsView.as_view(),
        name="ecosystem-exam-diagnostics",
    ),
    path(
        "ecosystem/exams/<int:test_id>/regrade/",
        views_eco_s2.ExamRegradeView.as_view(),
        name="ecosystem-exam-regrade",
    ),
    # -- Sprint 3: 6-Digit PIN Live Sessions --------------------------------
    path(
        "ecosystem/live/sessions/",
        views_eco_live.LiveSessionsListCreateView.as_view(),
        name="ecosystem-live-sessions",
    ),
    path(
        "ecosystem/live/sessions/<str:pin>/host/",
        views_eco_live.LiveSessionHostView.as_view(),
        name="ecosystem-live-host",
    ),
    path(
        "ecosystem/live/sessions/<str:pin>/control/",
        views_eco_live.LiveSessionControlView.as_view(),
        name="ecosystem-live-control",
    ),
    path(
        "ecosystem/live/sessions/<str:pin>/calibrate/",
        views_eco_live.LiveSessionCalibrateView.as_view(),
        name="ecosystem-live-calibrate",
    ),
    path(
        "ecosystem/live/sessions/<str:pin>/export-excel/",
        views_eco_live.LiveSessionExportExcelView.as_view(),
        name="ecosystem-live-export-excel",
    ),
    path(
        "ecosystem/live/join/",
        views_eco_live.LivePinJoinView.as_view(),
        name="ecosystem-live-join",
    ),
    path(
        "ecosystem/live/<str:pin>/state/",
        views_eco_live.LivePinStateView.as_view(),
        name="ecosystem-live-state",
    ),
    # -- Post-Exam Rasch + AI Essay Finalization, Leaderboard, PDF/Excel & Telegram Reports --
    path(
        "teacher/sessions/<int:session_id>/finalize-rasch/",
        views_teacher_exports.TeacherSessionFinalizeRaschView.as_view(),
        name="teacher-session-finalize-rasch",
    ),
    path(
        "teacher/sessions/<int:session_id>/leaderboard/",
        views_teacher_exports.TeacherSessionLeaderboardView.as_view(),
        name="teacher-session-leaderboard",
    ),
    path(
        "teacher/tests/<int:test_id>/export/",
        views_teacher_exports.TeacherTestExportReportView.as_view(),
        name="teacher-test-export-report",
    ),
    path(
        "teacher/tests/<int:test_id>/send-report-telegram/",
        views_teacher_exports.TeacherTestSendReportTelegramView.as_view(),
        name="teacher-test-send-report-telegram",
    ),
    # -- Sprint 4: Topic Mastery, Drills, Post-Exam & Center Analytics ------
    path(
        "ecosystem/topics/",
        views_eco_topics.TopicsOverviewView.as_view(),
        name="ecosystem-topics-overview",
    ),
    path(
        "ecosystem/topics/start-drill/",
        views_eco_topics.StartTopicDrillView.as_view(),
        name="ecosystem-topics-start-drill",
    ),
    path(
        "panel/curriculum-topics/",
        views_eco_topics.PanelCurriculumTopicsView.as_view(),
        name="panel-curriculum-topics",
    ),
    path(
        "panel/curriculum-topics/<int:pk>/",
        views_eco_topics.PanelCurriculumTopicDetailView.as_view(),
        name="panel-curriculum-topic-detail",
    ),
    path(
        "ecosystem/teacher/groups/<int:group_id>/post-exam-insights/",
        views_eco_post.GroupPostExamInsightsView.as_view(),
        name="ecosystem-group-post-exam-insights",
    ),
    path(
        "ecosystem/teacher/groups/<int:group_id>/assign-weak-homework/",
        views_eco_post.AssignWeakTopicHomeworkView.as_view(),
        name="ecosystem-group-assign-weak-homework",
    ),
    path(
        "ecosystem/center/analytics/",
        views_eco_post.CenterAnalyticsView.as_view(),
        name="ecosystem-center-analytics",
    ),
    path(
        "ecosystem/center/export-excel/",
        views_eco_post.CenterExportExcelView.as_view(),
        name="ecosystem-center-export-excel",
    ),
    # -- GRANDEC Smart Paste 2.0 (JSON Quick Paster Studio) --------------
    path(
        "ecosystem/smart-paste/validate/",
        views_eco_sp.SmartPasteValidateView.as_view(),
        name="ecosystem-smart-paste-validate",
    ),
    path(
        "ecosystem/smart-paste/publish/",
        views_eco_sp.SmartPastePublishView.as_view(),
        name="ecosystem-smart-paste-publish",
    ),
    path(
        "ecosystem/smart-paste/export/<int:test_id>/",
        views_eco_sp.SmartPasteExportView.as_view(),
        name="ecosystem-smart-paste-export",
    ),
    path(
        "ecosystem/smart-paste/templates/",
        views_eco_sp.SmartPasteTemplatesView.as_view(),
        name="ecosystem-smart-paste-templates",
    ),
    path(
        "profile/switch-subject/",
        views_placement.switch_subject_view,
        name="profile-switch-subject",
    ),
    path(
        "essays/ielts/grade/", views_essays.ielts_grade_view, name="essays-ielts-grade"
    ),
    path(
        "essays/ielts/draft/", views_essays.ielts_draft_view, name="essays-ielts-draft"
    ),
    # -- OMR Answer Sheet Auto-Scanner -----------------------------------
    path("tests/scan-omr/", views_omr.ScanOMRView.as_view(), name="tests-scan-omr"),
    path("tests/scan-omr/confirm/", views_omr.ConfirmOMRView.as_view(), name="tests-scan-omr-confirm"),
    path("tests/scan-omr/batch/", views_omr.TitulBatchScanView.as_view(), name="tests-scan-omr-batch"),
    path(
        "tests/scan-omr/batch/<str:batch_id>/item/<int:item_index>/",
        views_omr.TitulBatchItemUpdateView.as_view(),
        name="tests-scan-omr-batch-item-update",
    ),
    path(
        "tests/scan-omr/batch/<str:batch_id>/report/<str:fmt>/",
        views_omr.TitulBatchReportView.as_view(),
        name="tests-scan-omr-batch-report",
    ),
    # -- AI Speaking Simulator -------------------------------------------
    path("speaking/", include("apps.speaking.urls")),
    # -- Gamification, Daily Goals & Streak ------------------------------
    path(
        "gamification/streak/",
        views_gamification.UserStreakView.as_view(),
        name="gamification-streak",
    ),
    path(
        "gamification/league/",
        views_gamification.WeeklyLeagueView.as_view(),
        name="gamification-league",
    ),
    # -- White-Label B2B Branding & Monthly Reports ----------------------
    path(
        "organizations/branding/",
        views_enterprise.branding_update_view,
        name="organizations-branding",
    ),
    path(
        "school/groups/<int:group_id>/export/monthly-report-pdf/",
        views_enterprise.monthly_report_pdf_view,
        name="school-group-monthly-report-pdf",
    ),
    # -- Games -----------------------------------------------------------
    path("games/", views_games.hub_view, name="games-hub"),
    path("games/leaderboard/", views_games.leaderboard_view, name="games-leaderboard"),
    path("games/<slug:slug>/play/", views_games.play_view, name="games-play"),
    path("games/<slug:slug>/check/", views_games.check_view, name="games-check"),
    # -- Panel -----------------------------------------------------------
    path("panel/dashboard/", views_panel.dashboard_view, name="panel-dashboard"),
    path("panel/ai-metrics/", views_panel.panel_ai_metrics_view, name="panel-ai-metrics"),
    path(
        "panel/analytics/cohorts/",
        views_panel.cohort_analytics_view,
        name="panel-cohort-analytics",
    ),
    path(
        "panel/analytics/reconcile/",
        views_panel.panel_analytics_reconcile_view,
        name="panel-analytics-reconcile",
    ),
    path("panel/tests/", views_panel.tests_view, name="panel-tests"),
    path("panel/tests/<int:test_id>/permanent-delete/", views_panel.test_permanent_delete_view, name="panel-test-permanent-delete"),
    path(
        "panel/tests/bulk-preview/",
        views_panel.test_bulk_preview_view,
        name="panel-test-bulk-preview",
    ),
    path(
        "panel/tests/bulk/",
        views_panel.test_bulk_view,
        name="panel-test-bulk",
    ),
    path(
        "panel/tests/visibility-audit/",
        views_panel.tests_visibility_audit_view,
        name="panel-tests-visibility-audit",
    ),
    path(
        "panel/tests/visibility-audit/apply/",
        views_panel.tests_visibility_audit_apply_view,
        name="panel-tests-visibility-audit-apply",
    ),
    path(
        "panel/tests/<int:test_id>/",
        views_panel.test_detail_view,
        name="panel-test-detail",
    ),
    path(
        "panel/tests/<int:test_id>/status/",
        views_panel.test_status_view,
        name="panel-test-status",
    ),
    path(
        "panel/tests/<int:test_id>/duplicate/",
        views_panel.test_duplicate_view,
        name="panel-test-duplicate",
    ),
    path(
        "panel/tests/<int:test_id>/archive/",
        views_panel.test_archive_view,
        name="panel-test-archive",
    ),
    path(
        "panel/tests/<int:test_id>/restore/",
        views_panel.test_restore_view,
        name="panel-test-restore",
    ),
    path(
        "panel/tests/<int:test_id>/unpublish/",
        views_panel.test_unpublish_view,
        name="panel-test-unpublish",
    ),
    path("panel/tests/<int:test_id>/management/", views_panel.test_management_view, name="panel-test-management"),
    path("panel/tests/<int:test_id>/attempts/", views_panel.test_attempts_admin_view, name="panel-test-attempts"),
    path("panel/billing/plans/", views_panel.billing_plans_view, name="panel-billing-plans"),
    path("panel/billing/plans/<int:plan_id>/", views_panel.billing_plan_detail_view, name="panel-billing-plan-detail"),
    path("panel/billing/payments/", views_panel.billing_payments_view, name="panel-billing-payments"),
    path("panel/billing/payments/<int:payment_id>/refund/", views_panel.billing_refund_view, name="panel-billing-refund"),
    path("panel/billing/receipts/", views_panel.billing_receipts_view, name="panel-billing-receipts"),
    path("panel/attempts/<int:attempt_id>/", views_panel.attempt_admin_view, name="panel-attempt-admin"),
    path(
        "panel/tests/<int:test_id>/questions/<int:question_id>/correct-key/",
        views_panel.question_key_correction_view,
        name="panel-question-key-correction",
    ),
    path(
        "panel/tests/<int:test_id>/transfer-owner/",
        views_panel.test_transfer_owner_view,
        name="panel-test-transfer-owner",
    ),
    path(
        "panel/tests/<int:test_id>/remove-assignments/",
        views_panel.test_remove_assignments_view,
        name="panel-test-remove-assignments",
    ),
    path(
        "panel/tests/<int:test_id>/questions/",
        views_panel.questions_view,
        name="panel-questions",
    ),
    path(
        "panel/tests/<int:test_id>/sections/",
        views_panel.sections_view,
        name="panel-sections",
    ),
    path(
        "panel/tests/<int:test_id>/passages/",
        views_panel.passages_view,
        name="panel-passages",
    ),
    path(
        "panel/tests/<int:test_id>/questions/<int:question_id>/",
        views_panel.question_detail_view,
        name="panel-question-detail",
    ),
    # Superadmin Resource Center (platform-wide management, dependency-aware deletion)
    path("panel/resources/", views_resources.resource_catalogue_view, name="panel-resources"),
    path("panel/media-cleanup/", views_resources.media_cleanup_report_view, name="panel-media-cleanup"),
    # -- AI Config & Test Connection ---------------------------------------
    path("panel/ai-config/", views_panel.panel_ai_config_view, name="panel-ai-config"),
    path(
        "panel/ai-config/test-connection/",
        views_panel.panel_ai_test_connection_view,
        name="panel-ai-test-connection",
    ),
    path(
        "panel/ai-call-logs/",
        views_panel.panel_ai_call_logs_view,
        name="panel-ai-call-logs",
    ),
    path("panel/resources/search/", views_resources.resource_search_view, name="panel-resource-search"),
    path("panel/resources/<str:resource>/", views_resources.resource_list_view, name="panel-resource-list"),
    path("panel/resources/<str:resource>/bulk-review/", views_resources.resource_bulk_review_view, name="panel-resource-bulk-review"),
    path("panel/resources/<str:resource>/bulk-delete/", views_resources.resource_bulk_delete_view, name="panel-resource-bulk-delete"),
    path("panel/resources/<str:resource>/bulk-action/", views_resources.resource_bulk_action_view, name="panel-resource-bulk-action"),
    path("panel/resources/<str:resource>/<int:pk>/", views_resources.resource_detail_view, name="panel-resource-detail"),
    path("panel/resources/<str:resource>/<int:pk>/transfer/", views_resources.resource_transfer_view, name="panel-resource-transfer"),
    path("panel/resources/<str:resource>/<int:pk>/delete/", views_resources.resource_delete_view, name="panel-resource-delete"),
    path("panel/resources/<str:resource>/<int:pk>/actions/<str:name>/", views_resources.resource_action_view, name="panel-resource-action"),
    path("panel/resources/<str:resource>/<int:pk>/<str:action>/", views_resources.resource_archive_view, name="panel-resource-archive"),
    path("panel/topics/", views_panel.topics_view, name="panel-topics"),
    path(
        "panel/topics/<int:topic_id>/",
        views_panel.topic_detail_view,
        name="panel-topic-detail",
    ),
    path("panel/users/", views_panel.users_view, name="panel-users"),
    path("panel/users/<int:user_id>/", views_panel.user_details_view, name="panel-user-details"),
    path("panel/users/<int:user_id>/transfer-classroom/", views_panel.student_classroom_transfer_view, name="panel-student-classroom-transfer"),
    path("panel/users/<int:user_id>/disconnect-telegram/", views_panel.user_disconnect_telegram_view, name="panel-user-telegram-disconnect"),
    path("panel/users/<int:user_id>/anonymize/", views_panel.user_anonymize_view, name="panel-user-anonymize"),
    path(
        "panel/users/<int:user_id>/retire-service-account/",
        views_panel.user_retire_service_account_view,
        name="panel-user-retire-service-account",
    ),
    path(
        "panel/users/<int:user_id>/reassign-resources/",
        views_panel.user_reassign_resources_view,
        name="panel-user-reassign-resources",
    ),
    path("panel/users/lifecycle/", views_panel.user_lifecycle_view, name="panel-user-lifecycle"),
    path("panel/users/bulk-delete/", views_admin_stage2.admin_users_bulk_delete_view, name="panel-users-bulk-delete"),
    path("panel/users/bulk-action/", views_admin_stage2.admin_users_bulk_action_view, name="panel-users-bulk-action"),
    path("panel/users/<int:user_id>/reset-password/", views_admin_stage2.admin_user_reset_password_view, name="panel-user-reset-password"),
    path("panel/users/<int:user_id>/permanent-delete/", views_panel.user_permanent_delete_view, name="panel-user-permanent-delete"),
    path("panel/users/<int:user_id>/subscription/", views_panel.user_subscription_view, name="panel-user-subscription"),
    path(
        "panel/users/<int:user_id>/role/",
        views_panel.user_role_view,
        name="panel-user-role",
    ),
    path(
        "panel/users/<int:user_id>/block/",
        views_panel.user_block_view,
        name="panel-user-block",
    ),
    path(
        "panel/users/<int:user_id>/grant-subscription/",
        views_panel.user_grant_subscription_view,
        name="panel-user-grant-subscription",
    ),
    path("panel/branches/", views_branches.panel_branches_list_create_view, name="panel-branches-list-create"),
    path("panel/branches/<int:branch_id>/", views_branches.panel_branch_detail_view, name="panel-branches-detail"),
    path(
        "panel/branches/<int:branch_id>/retention-risk/",
        views_branches.branch_retention_risk_view,
        name="panel-branch-retention-risk",
    ),
    path(
        "panel/branches/<int:branch_id>/send-reminder/",
        views_branches.branch_send_reminder_view,
        name="panel-branch-send-reminder",
    ),
    path("panel/groups/", views_panel.panel_groups_view, name="panel-groups"),
    path("panel/groups/<int:group_id>/", views_admin_stage2.admin_group_detail_view, name="panel-group-detail"),
    path("panel/results/", views_admin_stage2.admin_results_list_view, name="panel-results-list"),
    path("panel/results/bulk-delete/", views_admin_stage2.admin_results_bulk_delete_view, name="panel-results-bulk-delete"),
    path("panel/results/<int:result_id>/", views_admin_stage2.admin_result_detail_view, name="panel-result-detail"),
    path("panel/results/<int:result_id>/void/", views_admin_stage2.admin_result_void_view, name="panel-result-void"),
    path("panel/attempts/", views_admin_stage2.admin_attempts_list_view, name="panel-attempts-list"),
    path("panel/attempts/bulk-delete/", views_admin_stage2.admin_attempts_bulk_delete_view, name="panel-attempts-bulk-delete"),
    path("panel/attempts/<int:attempt_id>/void/", views_admin_stage2.admin_attempt_void_view, name="panel-attempt-void"),
    path("panel/subscriptions/", views_admin_stage2.admin_subscriptions_view, name="panel-subscriptions"),
    path("panel/subscriptions/bulk-delete/", views_admin_stage2.admin_subscriptions_bulk_delete_view, name="panel-subscriptions-bulk-delete"),
    path("panel/subscriptions/<int:sub_id>/", views_admin_stage2.admin_subscription_detail_view, name="panel-subscription-detail"),
    path("panel/sponsorships/", views_admin_stage2.admin_sponsorships_view, name="panel-sponsorships"),
    path("panel/sponsorships/bulk-delete/", views_admin_stage2.admin_sponsorships_bulk_delete_view, name="panel-sponsorships-bulk-delete"),
    path("panel/sponsorships/<int:sp_id>/", views_admin_stage2.admin_sponsorship_detail_view, name="panel-sponsorship-detail"),
    path("panel/receipts/bulk-delete/", views_admin_stage2.admin_receipts_bulk_delete_view, name="panel-receipts-bulk-delete"),
    path("panel/receipts/<int:receipt_id>/", views_admin_stage2.admin_receipt_delete_view, name="panel-receipt-delete"),
    path("panel/vouchers/bulk-delete/", views_admin_stage2.admin_vouchers_bulk_delete_view, name="panel-vouchers-bulk-delete"),
    path("panel/vouchers/<int:voucher_id>/", views_admin_stage2.admin_voucher_delete_view, name="panel-voucher-delete"),
    path("panel/teachers/", views_branches.panel_teachers_view, name="panel-teachers"),
    path("panel/teachers/assign/", views_branches.panel_teachers_view, name="panel-teachers-assign"),
    path(
        "panel/teachers/create/",
        views_panel.admin_teacher_create_view,
        name="panel-teacher-create",
    ),
    path(
        "admin/teachers/create/",
        views_panel.admin_teacher_create_view,
        name="admin-teacher-create",
    ),
    path(
        "panel/attendance/",
        views_panel.panel_attendance_overview_view,
        name="panel-attendance",
    ),
    path(
        "panel/attendance/export/",
        views_panel.panel_attendance_export_view,
        name="panel-attendance-export",
    ),
    path(
        "accounts/link-telegram/",
        views_accounts.DirectTelegramLinkView.as_view(),
        name="accounts-link-telegram",
    ),
    path(
        "users/onboarding/",
        views_accounts.complete_onboarding_view,
        name="webapi-users-onboarding",
    ),
    # -- Billing ---------------------------------------------------------
    path("billing/plans/", views_billing.plans_view, name="billing-plans"),
    path("billing/my/", views_billing.my_view, name="billing-my"),
    path(
        "billing/entitlement/",
        views_billing.entitlement_view,
        name="billing-entitlement",
    ),
    path(
        "billing/subscribe/<int:plan_id>/",
        views_billing.subscribe_info_view,
        name="billing-subscribe",
    ),
    path("billing/cancel/", views_billing.cancel_view, name="billing-cancel"),
    # -- Payments & Receipts ---------------------------------------------
    path(
        "payments/card-info/", views_billing.card_info_view, name="payments-card-info"
    ),
    path(
        "billing/card-details/", views_billing.card_info_view, name="billing-card-details"
    ),
    path(
        "payments/receipts/",
        views_billing.payment_receipt_upload_view,
        name="payments-receipt-upload",
    ),
    path(
        "billing/upload-receipt/",
        views_billing.payment_receipt_upload_view,
        name="billing-upload-receipt",
    ),
    path(
        "billing/receipts/<int:receipt_id>/review/",
        views_billing.receipt_review_view,
        name="billing-receipt-review",
    ),
    path(
        "payments/my-receipts/",
        views_billing.my_payment_receipts_view,
        name="payments-my-receipts",
    ),
    path(
        "billing/my-receipts/",
        views_billing.my_payment_receipts_view,
        name="billing-my-receipts",
    ),
    path(
        "payments/orders/",
        views_billing.manual_order_create_view,
        name="payments-orders",
    ),
    path(
        "billing/orders/",
        views_billing.manual_order_create_view,
        name="billing-orders",
    ),
    path(
        "payments/vouchers/generate/",
        views_billing.voucher_generate_view,
        name="payments-vouchers-generate",
    ),
    path(
        "payments/vouchers/",
        views_billing.voucher_list_view,
        name="payments-vouchers-list",
    ),
    path(
        "payments/vouchers/revoke/",
        views_billing.voucher_revoke_view,
        name="payments-vouchers-revoke",
    ),
    path(
        "payments/vouchers/redeem/",
        views_billing.voucher_redeem_view,
        name="payments-vouchers-redeem",
    ),
    path(
        "billing/vouchers/redeem/",
        views_billing.voucher_redeem_view,
        name="billing-vouchers-redeem",
    ),
    # -- Unified Telegram Auth (Config, Widget, WebApp, Bot Deep-Link, Link/Unlink) --
    path("auth/telegram/config/", tg_auth_v1.TelegramAuthConfigView.as_view(), name="v1-auth-telegram-config"),
    path("auth/telegram/widget/", tg_auth_v1.TelegramWidgetLoginV1View.as_view(), name="v1-auth-telegram-widget"),
    path("auth/telegram/webapp/", tg_auth_v1.TelegramWebAppLoginV1View.as_view(), name="v1-auth-telegram-webapp"),
    path("auth/telegram/bot-session/", tg_auth_v1.TelegramBotSessionCreateView.as_view(), name="v1-auth-telegram-bot-session"),
    path("auth/telegram/bot-exchange/", tg_auth_v1.TelegramBotExchangeView.as_view(), name="v1-auth-telegram-bot-exchange"),
    path("auth/telegram/bot-session/<str:token>/", tg_auth_v1.TelegramBotSessionPollView.as_view(), name="v1-auth-telegram-bot-session-poll"),
    path("auth/telegram/link/start/", tg_auth_v1.TelegramLinkStartView.as_view(), name="v1-auth-telegram-link-start"),
    path("auth/telegram/link/widget/", tg_auth_v1.TelegramLinkWidgetView.as_view(), name="v1-auth-telegram-link-widget"),
    path("auth/telegram/unlink/", tg_auth_v1.TelegramUnlinkView.as_view(), name="v1-auth-telegram-unlink"),
    # -- Google OAuth ----------------------------------------------------
    path("auth/telegram-webapp/", telegram_webapp_auth, name="auth-telegram-webapp"),
    path("auth/google/", google_auth_views.google_auth_verify, name="auth-google"),
    path(
        "auth/google/config/",
        google_auth_views.google_auth_config,
        name="auth-google-config",
    ),
    path(
        "auth/google/callback/",
        google_auth_views.google_auth_callback,
        name="auth-google-callback",
    ),
    # -- School ----------------------------------------------------------
    path("school/groups/", views_school.groups_view, name="school-groups"),
    path("school/groups/<int:group_id>/content/", views_school.group_content_view, name="school-group-content"),
    path("school/groups/<int:group_id>/lessons/", views_school.group_lessons_view, name="school-group-lessons"),
    path("school/lessons/<int:lesson_id>/", views_school.lesson_detail_view, name="school-lesson-detail"),
    path("lessons/<int:lesson_id>/attachment/", views_school.lesson_attachment_view, name="lesson-attachment"),
    path(
        "school/groups/<int:group_id>/",
        views_school.group_detail_view,
        name="school-group-detail",
    ),
    path(
        "school/groups/<int:group_id>/members/",
        views_school.group_members_view,
        name="school-group-members",
    ),
    path(
        "school/groups/<int:group_id>/members/<int:student_id>/results/",
        views_school.group_student_results_view,
        name="school-group-member-results",
    ),
    path(
        "school/groups/<int:group_id>/history/",
        views_school.group_membership_history_view,
        name="school-group-membership-history",
    ),
    path(
        "school/groups/<int:group_id>/analytics/",
        views_school.group_analytics_view,
        name="school-group-analytics",
    ),
    path(
        "school/groups/<int:group_id>/export/excel/",
        views_school.group_export_excel_view,
        name="school-group-export-excel",
    ),
    path(
        "school/groups/<int:group_id>/export/pdf/",
        views_school.group_export_pdf_view,
        name="school-group-export-pdf",
    ),
    path(
        "school/groups/<int:group_id>/broadcast-vedomost/",
        views_school.group_broadcast_vedomost_view,
        name="school-group-broadcast-vedomost",
    ),
    path("school/branches/catalog/", views_branches.school_branches_catalog_view, name="school-branches-catalog"),
    path("school/groups/<int:group_id>/student-view/", views_branches.student_group_detail_view, name="school-group-student-view"),
    path("groups/<int:group_id>/student-view/", views_branches.student_group_detail_view, name="group-student-view"),
    path("school/groups/join/", views_school.group_join_view, name="school-group-join"),
    path(
        "school/groups/join/<str:token>/",
        views_school.group_join_by_token_view,
        name="school-group-join-by-token",
    ),
    path(
        "groups/join/<str:token>/",
        views_school.group_join_by_token_view,
        name="group-join-by-token",
    ),
    path(
        "referrals/my-code/",
        views_referral.my_referral_code_view,
        name="referrals-my-code",
    ),
    path(
        "referrals/apply/",
        views_referral.apply_referral_view,
        name="referrals-apply",
    ),
    path("school/students/", views_school.student_search_view, name="school-students"),
    path("school/parent/", views_school.parent_overview_view, name="school-parent"),
    path("school/teacher/", views_school.teacher_overview_view, name="school-teacher"),
    path("school/teacher/homeworks/", views_school.teacher_homeworks_view, name="school-teacher-homeworks"),
    path(
        "school/teacher/homeworks/<int:homework_id>/",
        views_school.teacher_homework_detail_view,
        name="school-teacher-homework-detail",
    ),
    path(
        "school/teacher/homework-catalog/",
        views_homework.teacher_homework_catalog_view,
        name="school-teacher-homework-catalog",
    ),
    # -- Student Homework Lifecycle (Stage 4) ----------------------------
    path(
        "school/teacher/homeworks/<int:homework_id>/live/",
        views_homework.teacher_homework_live_view,
        name="school-teacher-homework-live",
    ),
    path(
        "school/teacher/homeworks/<int:homework_id>/roster/",
        views_homework.teacher_homework_roster_view,
        name="school-teacher-homework-roster",
    ),
    path(
        "school/teacher/homeworks/<int:homework_id>/remind/",
        views_homework.teacher_homework_remind_view,
        name="school-teacher-homework-remind",
    ),
    path(
        "school/teacher/homework-submissions/<int:submission_id>/grade/",
        views_homework.teacher_grade_submission_view,
        name="school-teacher-homework-grade",
    ),
    path(
        "school/student/homeworks/",
        views_homework.student_homeworks_view,
        name="school-student-homeworks",
    ),
    path(
        "school/student/homeworks/<int:homework_id>/",
        views_homework.student_homework_detail_view,
        name="school-student-homework-detail",
    ),
    path(
        "school/student/homeworks/<int:homework_id>/start/",
        views_homework.student_homework_start_view,
        name="school-student-homework-start",
    ),
    path(
        "school/student/homeworks/<int:homework_id>/save/",
        views_homework.student_homework_save_view,
        name="school-student-homework-save",
    ),
    path(
        "school/student/homeworks/<int:homework_id>/submit/",
        views_homework.student_homework_submit_view,
        name="school-student-homework-submit",
    ),
    path(
        "school/student/homeworks/<int:homework_id>/result/",
        views_homework.student_homework_result_view,
        name="school-student-homework-result",
    ),
    path("school/analytics/", views_school.analytics_view, name="school-analytics"),
    path(
        "school/public-stats/",
        views_school.public_stats_view,
        name="school-public-stats",
    ),
    path(
        "school/essay-leaderboard/",
        views_school.essay_leaderboard_view,
        name="school-essay-leaderboard",
    ),
    path(
        "school/import-students/",
        views_school.import_students_view,
        name="school-import-students",
    ),
    path(
        "school/import-test/", views_school.import_test_view, name="school-import-test"
    ),
    # -- Private files (authenticated; never served from /media/) ---------
    path(
        "files/payment-receipts/<int:receipt_id>/",
        views_private_files.payment_receipt_file_view,
        name="private-file-payment-receipt",
    ),
    path(
        "files/subscription-receipts/<int:receipt_id>/",
        views_private_files.subscription_receipt_file_view,
        name="private-file-subscription-receipt",
    ),
    path(
        "files/tuition-proofs/<int:payment_id>/",
        views_private_files.tuition_proof_file_view,
        name="private-file-tuition-proof",
    ),
    path(
        "files/speaking/<int:submission_id>/audio/",
        views_private_files.speaking_audio_file_view,
        name="private-file-speaking-audio",
    ),
    # -- School: attendance ------------------------------------------------
    path(
        "school/attendance/quick-mark/",
        views_attendance.attendance_quick_mark_view,
        name="school-attendance-quick-mark",
    ),
    path(
        "school/attendance/sessions/",
        views_attendance.attendance_sessions_view,
        name="school-attendance-sessions",
    ),
    path(
        "school/attendance/sessions/<int:session_id>/",
        views_attendance.attendance_session_detail_view,
        name="school-attendance-session-detail",
    ),
    path(
        "school/attendance/sessions/<int:session_id>/mark/",
        views_attendance.attendance_mark_view,
        name="school-attendance-session-mark",
    ),
    path(
        "school/attendance/sessions/<int:session_id>/mark-all-present/",
        views_attendance.attendance_mark_all_present_view,
        name="school-attendance-session-mark-all-present",
    ),
    path(
        "school/attendance/sessions/<int:session_id>/finalize/",
        views_attendance.attendance_finalize_view,
        name="school-attendance-session-finalize",
    ),
    path(
        "school/attendance/report/",
        views_attendance.attendance_report_view,
        name="school-attendance-report",
    ),
    path(
        "school/attendance/students/<int:student_id>/",
        views_attendance.attendance_student_view,
        name="school-attendance-student",
    ),
    # -- School: classroom observations ------------------------------------
    path(
        "school/observations/",
        views_attendance.observation_create_view,
        name="school-observation-create",
    ),
    path(
        "school/observations/<int:observation_id>/",
        views_attendance.observation_detail_view,
        name="school-observation-detail",
    ),
    path(
        "school/observations/<int:observation_id>/confirm/",
        views_attendance.observation_confirm_view,
        name="school-observation-confirm",
    ),
    # -- School: group essay reporting -------------------------------------
    path(
        "school/essay-results/",
        views_attendance.essay_results_view,
        name="school-essay-results",
    ),
    path(
        "school/essay-summary/",
        views_attendance.essay_summary_view,
        name="school-essay-summary",
    ),
    path(
        "school/assignments/",
        views_attendance.assignments_view,
        name="school-assignments",
    ),
    path(
        "school/assignments/<int:assignment_id>/completion/",
        views_attendance.assignment_completion_view,
        name="school-assignment-completion",
    ),
    # -- School: notifications ---------------------------------------------
    path(
        "school/notification-preferences/",
        views_attendance.notification_preferences_view,
        name="school-notification-preferences",
    ),
    path(
        "school/notification-destinations/",
        views_attendance.notification_destinations_view,
        name="school-notification-destinations",
    ),
    path(
        "school/notification-destinations/<int:destination_id>/approve/",
        views_attendance.notification_destination_approve_view,
        name="school-notification-destination-approve",
    ),
    path(
        "school/parent/attendance/",
        views_attendance.parent_attendance_view,
        name="school-parent-attendance",
    ),
    # -- Course tuition (separate from platform subscriptions) ----------
    path("billing/tuition/", views_tuition.my_tuition_view, name="billing-tuition-my"),
    path(
        "billing/tuition/invoices/<int:invoice_id>/",
        views_tuition.invoice_detail_view,
        name="billing-tuition-invoice-detail",
    ),
    path(
        "billing/tuition/invoices/<int:invoice_id>/payments/",
        views_tuition.invoice_detail_view,
        name="billing-tuition-invoice-payments",
    ),
    path(
        "billing/tuition/children/",
        views_tuition.child_tuition_view,
        name="billing-tuition-children",
    ),
    path(
        "billing/tuition/payments/",
        views_tuition.submit_payment_view,
        name="billing-tuition-payment-submit",
    ),
    path(
        "billing/tuition/payments/<int:payment_id>/",
        views_tuition.payment_detail_view,
        name="billing-tuition-payment-detail",
    ),
    path(
        "school/tuition/finance/",
        views_tuition.group_tuition_view,
        name="school-tuition-finance",
    ),
    path(
        "school/tuition/policies/",
        views_tuition.billing_policy_list_view,
        name="school-tuition-policies",
    ),
    path(
        "school/tuition/policies/create/",
        views_tuition.billing_policy_create_view,
        name="school-tuition-policy-create",
    ),
    path(
        "school/tuition/policies/<int:policy_id>/",
        views_tuition.billing_policy_detail_view,
        name="school-tuition-policy-detail",
    ),
    path(
        "school/tuition/invoices/",
        views_tuition.invoice_list_view,
        name="school-tuition-invoices",
    ),
    path(
        "school/tuition/invoices/<int:invoice_id>/due-date/",
        views_tuition.mark_invoice_overdue_view,
        name="school-tuition-invoice-due-date",
    ),
    path(
        "school/tuition/invoices/<int:invoice_id>/waive/",
        views_tuition.waive_invoice_view,
        name="school-tuition-invoice-waive",
    ),
    path(
        "school/tuition/invoices/<int:invoice_id>/payments/record/",
        views_tuition.record_invoice_payment_view,
        name="school-tuition-invoice-payment-record",
    ),
    path(
        "school/tuition/invoices/<int:invoice_id>/adjust/",
        views_tuition.adjust_invoice_view,
        name="school-tuition-invoice-adjust",
    ),
    path(
        "school/tuition/payments/",
        views_tuition.payment_queue_view,
        name="school-tuition-payment-queue",
    ),
    path(
        "school/tuition/payments/<int:payment_id>/verify/",
        views_tuition.verify_payment_view,
        name="school-tuition-payment-verify",
    ),
    path(
        "school/tuition/payments/<int:payment_id>/reject/",
        views_tuition.reject_payment_view,
        name="school-tuition-payment-reject",
    ),
    path(
        "school/tuition/audit/",
        views_tuition.tuition_audit_view,
        name="school-tuition-audit",
    ),
    path(
        "school/tuition/students/<int:student_id>/",
        views_tuition.admin_student_tuition_view,
        name="school-tuition-student",
    ),
    # -- Automated weekly academic reports ------------------------------
    path(
        "school/weekly-reports/",
        views_reports.weekly_report_list_view,
        name="school-weekly-reports",
    ),
    path(
        "school/weekly-reports/generate/",
        views_reports.weekly_report_generate_view,
        name="school-weekly-report-generate",
    ),
    path(
        "school/weekly-reports/<int:report_id>/",
        views_reports.weekly_report_detail_view,
        name="school-weekly-report-detail",
    ),
    path(
        "school/weekly-reports/<int:report_id>/regenerate/",
        views_reports.weekly_report_regenerate_view,
        name="school-weekly-report-regenerate",
    ),
    path(
        "school/weekly-student-reports/<int:report_id>/",
        views_reports.weekly_student_report_detail_view,
        name="school-weekly-student-report-detail",
    ),
    path(
        "school/weekly-student-reports/<int:report_id>/regenerate/",
        views_reports.weekly_student_report_regenerate_view,
        name="school-weekly-student-report-regenerate",
    ),
    path(
        "school/weekly-reports/<int:report_id>/send/",
        views_reports.weekly_report_send_view,
        name="school-weekly-report-send",
    ),
    path(
        "school/weekly-reports/schedule/",
        views_reports.report_schedule_view,
        name="school-weekly-report-schedule",
    ),
    path(
        "school/weekly-reports/deliveries/",
        views_reports.report_delivery_log_view,
        name="school-weekly-report-deliveries",
    ),
    path(
        "billing/weekly-reports/",
        views_reports.my_weekly_reports_view,
        name="billing-weekly-reports-my",
    ),
    path(
        "billing/report-period/",
        views_reports.report_period_preview_view,
        name="billing-report-period",
    ),
    path(
        "school/weekly-reports/retry-failed/",
        views_reports.report_delivery_log_view,
        name="school-weekly-report-retry-failed",
    ),
    path(
        "school/weekly-reports/rebuild-stale/",
        views_reports.weekly_report_rebuild_stale_view,
        name="school-weekly-report-rebuild-stale",
    ),
    # -- Essays teacher review & student actions -------------------------
    path(
        "essays/teacher/queue/",
        views_essays.teacher_queue_view,
        name="essays-teacher-queue",
    ),
    path(
        "essays/teacher/<int:submission_id>/",
        views_essays.teacher_submission_view,
        name="essays-teacher-detail",
    ),
    path(
        "essays/teacher/<int:submission_id>/review/",
        views_essays.teacher_submit_review_view,
        name="essays-teacher-review",
    ),
    path(
        "essays/teacher/<int:submission_id>/edit/",
        views_essays.teacher_edit_submission_view,
        name="essays-teacher-edit",
    ),
    path(
        "essays/<int:submission_id>/improve/",
        views_essays.student_improve_view,
        name="essays-student-improve",
    ),
    path(
        "essays/<int:submission_id>/request-review/",
        views_essays.student_request_review_view,
        name="essays-student-request-review",
    ),
    # -- Dynamic Essay Rubrics (Admin CRUD + Prompt Preview + AI Grading) --
    path(
        "panel/essay-rubrics/",
        views_essay_rubrics.panel_essay_rubrics_view,
        name="panel-essay-rubrics",
    ),
    path(
        "panel/essay-rubrics/failed-submissions/",
        views_essay_rubrics.panel_essay_failed_submissions_view,
        name="panel-essay-rubrics-failed-submissions",
    ),
    path(
        "panel/essay-rubrics/submissions/<int:submission_id>/retry-ai/",
        views_essay_rubrics.panel_essay_retry_ai_view,
        name="panel-essay-rubrics-retry-ai",
    ),
    path(
        "panel/essay-rubrics/<int:rubric_id>/",
        views_essay_rubrics.panel_essay_rubric_detail_view,
        name="panel-essay-rubric-detail",
    ),
    path(
        "panel/essay-rubrics/<int:rubric_id>/preview-prompt/",
        views_essay_rubrics.panel_essay_rubric_preview_prompt_view,
        name="panel-essay-rubric-preview-prompt",
    ),
    path(
        "panel/essay-rubrics/<int:rubric_id>/test-grade/",
        views_essay_rubrics.panel_essay_rubric_test_grade_view,
        name="panel-essay-rubric-test-grade",
    ),
    path(
        "essays/rubrics/",
        views_essay_rubrics.essay_rubrics_list_view,
        name="essays-rubrics-list",
    ),
    path(
        "essays/rubrics/<int:rubric_id>/grade/",
        views_essay_rubrics.essay_rubric_grade_view,
        name="essays-rubric-grade",
    ),
    # -- 👨‍👩‍👧 Ota-onalar nazorati (Parent Monitoring) -------------------------
    path(
        "parents/relation/",
        views_parents.parent_relations_view,
        name="parent_relations",
    ),
    path(
        "parents/relation/<int:pk>/",
        views_parents.parent_relation_detail_view,
        name="parent_relation_detail",
    ),
    path(
        "parents/invitations/",
        views_parents.parent_invitations_view,
        name="parent_invitations",
    ),
    path(
        "parents/verify-code/",
        views_parents.parent_verify_code_view,
        name="parent_verify_code",
    ),
    # -- 🏆 Jonli Yakshanba Turniri (Sunday Live League) --------------------
    path(
        "tournaments/", views_tournaments.tournament_list_view, name="tournament_list"
    ),
    path(
        "tournaments/<int:pk>/",
        views_tournaments.tournament_detail_view,
        name="tournament_detail",
    ),
    path(
        "tournaments/<int:pk>/join/",
        views_tournaments.tournament_join_view,
        name="tournament_join",
    ),
    path(
        "tournaments/<int:pk>/submit/",
        views_tournaments.tournament_submit_view,
        name="tournament_submit",
    ),
    path(
        "tournaments/<int:pk>/leaderboard/",
        views_tournaments.tournament_leaderboard_view,
        name="tournament_leaderboard",
    ),
    path(
        "tournaments/<int:pk>/finalize/",
        views_tournaments.tournament_finalize_view,
        name="tournament_finalize",
    ),
    # -- 🏢 O'quv markazlari portali (B2B SaaS Enterprise) -----------------
    path(
        "enterprise/dashboard/",
        views_enterprise.enterprise_dashboard_view,
        name="enterprise_dashboard",
    ),
    path(
        "enterprise/centers/",
        views_enterprise.enterprise_create_center_view,
        name="enterprise_centers",
    ),
    path(
        "enterprise/centers/create/",
        views_enterprise.enterprise_create_center_view,
        name="enterprise_create_center",
    ),
    path(
        "enterprise/students/bulk-import/",
        views_enterprise.enterprise_bulk_import_view,
        name="enterprise_bulk_import",
    ),
    path(
        "enterprise/report/download/",
        views_enterprise.enterprise_report_export_view,
        name="enterprise_report_export",
    ),
]
