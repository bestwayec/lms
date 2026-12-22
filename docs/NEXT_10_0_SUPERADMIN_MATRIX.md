# NEXT 10.0 superadmin inventory

Scope covers 35 installed applications. `daphne, admin, auth, contenttypes, sessions, messages, staticfiles, rest_framework, rest_framework_simplejwt, token_blacklist, drf_spectacular, corsheaders, django_filters, accounts, courses, attendance, tests, results, certificates, notifications, games, core, essays, telegram_app, arena, payments, subscriptions, tuition, weekly_reports, organizations, speaking, panel, webapi, vocabulary, billing`. The inventory lists 125 concrete registered models with reverse relationships as defined in Django. Implicit through tables are represented by their parent relationships. For a specific record, use the live dependency preview for row counts and detach or delete outcomes.

C, R, U, D, B and T denote create, read, update, permanent delete, bulk reviewed delete and ownership transfer in the Resource Center. A dash in that column leaves the model outside the unified allowlist. A guarded D/B flag means an eligible record can be removed after live rules and retention checks. A related workflow can expose part of the model's lifecycle through a parent. A dash in API, UI, or coverage means a dedicated management surface or test has not been verified for that model.

Financial and audit classes always retain records in generic deletion plans. Academic history is preserved by default, with a selected terminal exam exception. Other records follow their own service and foreign-key rules.

| Django model | Center C/R/U/D/B/T | Reverse relationships (protected) | Retention class | Other management workflow | Frontend | API | Verified coverage area |
| --- | --- | ---: | --- | --- | --- | --- | --- |
| `accounts.AdministrativeAuditEvent` | — | 0 (0) | Audit | — | — | — | — |
| `accounts.EducationalXPEvent` | — | 0 (0) | Academic | — | — | — | — |
| `accounts.ParentInvitation` | — | 0 (0) | Model rules | — | — | — | — |
| `accounts.ParentStudentLink` | — | 0 (0) | Model rules | — | — | — | — |
| `accounts.ParentStudentRelation` | — | 0 (0) | Model rules | — | — | — | — |
| `accounts.Profile` | — | 0 (0) | Model rules | — | — | — | — |
| `accounts.ReferralHistory` | — | 0 (0) | Model rules | — | — | — | — |
| `accounts.TeacherProfile` | — | 0 (0) | Model rules | — | — | — | — |
| `accounts.TelegramLinkChallenge` | — | 0 (0) | Model rules | — | — | — | — |
| `accounts.User` | — | 113 (0) | Model rules | Create teacher, read, role/status changes, eligible delete, transfer before delete | /panel/users, /panel/teachers | panel/users, panel/teachers/create | next93-hotfix, account lifecycle |
| `admin.LogEntry` | — | 0 (0) | Audit | — | — | — | — |
| `arena.ArenaAnswerLog` | — | 0 (0) | Academic | — | — | — | — |
| `arena.ArenaPlayer` | — | 1 (0) | Academic | — | — | — | — |
| `arena.ArenaProfile` | — | 0 (0) | Model rules | — | — | — | — |
| `arena.ArenaQuestion` | — | 0 (0) | Model rules | — | — | — | — |
| `arena.ArenaQueueEntry` | — | 0 (0) | Model rules | — | — | — | — |
| `arena.ArenaRoom` | — | 4 (0) | Model rules | Game lifecycle; Arena Bot historical dependency review | /arena, /panel/users | arena, panel/users | Arena and account lifecycle |
| `arena.Tournament` | — | 1 (0) | Model rules | Arena competition lifecycle in its service | /arena | arena | Arena tests |
| `arena.TournamentParticipant` | — | 0 (0) | Academic | — | — | — | — |
| `attendance.AttendanceAuditLog` | — | 0 (0) | Audit | — | — | — | — |
| `attendance.AttendanceRecord` | — | 1 (0) | Academic | Classroom attendance record and correction in context | /groups/manage/:id, /panel/attendance | school/groups, panel/attendance | attendance tests and classroom flow |
| `attendance.AttendanceSession` | — | 3 (0) | Model rules | — | — | — | — |
| `attendance.ClassroomObservation` | — | 0 (0) | Academic | — | — | — | — |
| `attendance.GroupNotificationDestination` | — | 0 (0) | Model rules | — | — | — | — |
| `attendance.NotificationPreference` | — | 0 (0) | Model rules | — | — | — | — |
| `auth.Group` | — | 1 (0) | Model rules | — | — | — | — |
| `auth.Permission` | — | 2 (0) | Model rules | — | — | — | — |
| `contenttypes.ContentType` | — | 2 (0) | Model rules | — | — | — | — |
| `courses.Category` | C R U D* B* | 2 (0) | Model rules | Hierarchy parent can be set at creation by API | /panel/resources | panel/resources/topics | Resource Center subject/topic |
| `courses.ClassroomTelegramMember` | R D* B* | 0 (0) | Model rules | — | /panel/resources | panel/resources/telegram_members | — |
| `courses.Course` | R U D* B* T | 7 (0) | Model rules | — | /panel/resources | panel/resources/courses | — |
| `courses.Enrollment` | — | 2 (0) | Academic | — | — | — | — |
| `courses.GroupEnrollment` | — | 0 (0) | Model rules | — | — | — | — |
| `courses.GroupInvitation` | — | 1 (0) | Model rules | — | — | — | — |
| `courses.GroupJoinRequest` | — | 0 (0) | Model rules | — | — | — | — |
| `courses.GroupMembershipHistory` | — | 0 (0) | Model rules | — | — | — | — |
| `courses.Homework` | R U D* B* T | 2 (0) | Model rules | Assignment publishing and classroom workflow | /panel/resources, /groups/manage/:id | panel/resources/assignments, school/groups, school/student/homeworks | Resource Center, real homework journey |
| `courses.HomeworkSubmission` | — | 0 (0) | Academic | Student submission and scoped teacher review | /my-homework, /groups/manage/:id | school/student/homeworks, school/groups | real homework journey |
| `courses.Lesson` | R U D* B* | 1 (0) | Model rules | Classroom lesson workflow | /panel/resources, /groups/manage/:id | panel/resources/lessons, school/groups | classroom and Resource Center |
| `courses.Module` | — | 2 (0) | Model rules | — | — | — | — |
| `courses.StudentGroup` | C R U D* B* T | 16 (0) | Model rules | Membership and Telegram management | /panel/resources, /groups/manage/:id | panel/resources/groups, school/groups | Resource Center, classroom, real journey |
| `courses.Subject` | C R U D* B* | 0 (0) | Model rules | — | /panel/resources | panel/resources/subjects | — |
| `essays.AIEvaluation` | — | 0 (0) | Academic | — | — | — | — |
| `essays.EssayAssignment` | R D* B* T | 1 (0) | Model rules | — | /panel/resources | panel/resources/essay_assignments | — |
| `essays.EssayCriterionScore` | — | 0 (0) | Academic | — | — | — | — |
| `essays.EssayGradingCache` | — | 1 (0) | Model rules | — | — | — | — |
| `essays.EssayRewriteCache` | — | 0 (0) | Model rules | — | — | — | — |
| `essays.EssaySubmission` | — | 7 (0) | Academic | Student submission and role-scoped grading/review | /essays | essays | essay grading tests |
| `essays.EssayTopic` | R U D* B* T | 3 (0) | Model rules | — | /panel/resources | panel/resources/essay_topics | — |
| `essays.TeacherReview` | — | 0 (0) | Academic | Role-scoped review | /essays | essays | essay grading tests |
| `games.Badge` | — | 1 (0) | Model rules | — | — | — | — |
| `games.DailyStreak` | — | 0 (0) | Model rules | — | — | — | — |
| `games.Game` | — | 2 (0) | Model rules | — | — | — | — |
| `games.GameLevel` | — | 1 (0) | Model rules | — | — | — | — |
| `games.UserBadge` | — | 0 (0) | Academic | — | — | — | — |
| `games.UserChallenge` | — | 0 (0) | Academic | — | — | — | — |
| `games.UserGameCompletion` | — | 0 (0) | Academic | — | — | — | — |
| `games.UserGameScore` | — | 1 (0) | Academic | — | — | — | — |
| `games.WeeklyChallenge` | — | 1 (0) | Model rules | — | — | — | — |
| `notifications.NotificationLog` | R D* B* | 0 (0) | Model rules | — | /panel/resources | panel/resources/notifications | — |
| `notifications.OutboxMessage` | — | 0 (0) | Model rules | — | — | — | — |
| `notifications.PushSubscription` | — | 0 (0) | Model rules | — | — | — | — |
| `notifications.TelegramAuthToken` | — | 0 (0) | Model rules | — | — | — | — |
| `notifications.UserFeedback` | R D* B* | 0 (0) | Model rules | — | /panel/resources | panel/resources/feedback | — |
| `organizations.CenterBranch` | R U D* B* T | 2 (0) | Model rules | Dedicated branch creation and teacher management | /panel/resources, /panel/branches | panel/resources/branches, panel/branches, panel/teachers | branch management |
| `organizations.LearningCenter` | R U D* B* T | 2 (0) | Model rules | — | /panel/resources | panel/resources/centers | — |
| `payments.EntitlementAuditLog` | — | 0 (0) | Audit | — | — | — | — |
| `payments.PaymentHistory` | — | 0 (0) | Financial | Read and accounting refund workflow | /panel/billing | panel/billing/payments | financial retention and refund tests |
| `payments.PaymentReceipt` | — | 0 (0) | Financial | — | — | — | — |
| `payments.PaymentRequest` | — | 0 (0) | Financial | — | — | — | — |
| `payments.SubscriptionOverride` | — | 0 (0) | Financial | — | — | — | — |
| `payments.SubscriptionPlan` | R D* B* | 4 (4) | Model rules | Dedicated plan creation and configuration | /panel/resources, /panel/billing | panel/resources/plans, panel/billing/plans | billing and Resource Center |
| `payments.SubscriptionUsage` | — | 0 (0) | Financial | — | — | — | — |
| `payments.TeacherSponsorship` | — | 0 (0) | Financial | — | — | — | — |
| `payments.TelegramOrder` | — | 0 (0) | Financial | — | — | — | — |
| `payments.UserSubscription` | — | 0 (0) | Financial | Scoped entitlement and subscription editing; no generic deletion | /panel/users, /panel/billing | panel/users/:id/subscription | entitlement and retention tests |
| `results.Certificate` | — | 1 (0) | Academic | Issued by grading workflow; remove only through reviewed eligible graph | /results/:id | results | grading service, Resource Center |
| `results.CertificateNumberCounter` | — | 0 (0) | Model rules | — | — | — | — |
| `results.Result` | R D* B* | 3 (0) | Academic | Grading and reviewed removal. Manual creation omitted | /panel/resources, /panel/tests/:id/attempts, /results/:id | panel/resources/results, panel/attempts, results | Resource Center, homework and result journeys |
| `results.ResultSectionScore` | — | 0 (0) | Academic | — | — | — | — |
| `sessions.Session` | — | 0 (0) | Model rules | — | — | — | — |
| `speaking.SpeakingSubmission` | — | 0 (0) | Academic | Owned recording and scoring | /speaking | speaking | speaking tests |
| `speaking.SpeakingTopic` | R D* B* | 1 (0) | Model rules | — | /panel/resources | panel/resources/speaking_topics | — |
| `subscriptions.FraudLog` | — | 0 (0) | Financial | — | — | — | — |
| `subscriptions.PaymentReceipt` | — | 0 (0) | Financial | — | — | — | — |
| `tests.AttemptSectionProgress` | — | 0 (0) | Academic | — | — | — | — |
| `tests.Choice` | — | 1 (0) | Model rules | Nested question editing and authorized answer-key correction | /teacher/studio/:id/edit, /panel/tests/:id/attempts | teacher/studio/tests, panel/tests/:id/questions/:id/correct-key | Studio/assessment service tests |
| `tests.ConversionJob` | — | 1 (0) | Model rules | Teacher create/read, cancel and retry; automatic expiry | /teacher/ai-converter | tests/conversion-jobs | test_next10_conversion_jobs, real converter journey |
| `tests.ConversionSource` | — | 0 (0) | Model rules | Owner-scoped download and PDF/image preview; automatic expiry | /teacher/ai-converter | tests/conversion-jobs/:id/sources | test_next10_conversion_jobs |
| `tests.ExamPart` | — | 2 (0) | Model rules | — | — | — | — |
| `tests.ExamScoringProfile` | R D* B* | 2 (0) | Model rules | — | /panel/resources | panel/resources/exam_templates | — |
| `tests.ExamSection` | — | 4 (0) | Model rules | — | — | — | — |
| `tests.ExamWrittenBridge` | — | 0 (0) | Academic | — | — | — | — |
| `tests.GapBlank` | — | 0 (0) | Model rules | — | — | — | — |
| `tests.GapResponse` | — | 0 (0) | Academic | — | — | — | — |
| `tests.LearningGoal` | — | 0 (0) | Academic | Owned Learning Path goal lifecycle | /learning-path | tests/learning-path | learning workflow tests |
| `tests.MatchingOption` | — | 1 (0) | Model rules | — | — | — | — |
| `tests.MatchingPair` | — | 0 (0) | Model rules | — | — | — | — |
| `tests.MatchingPrompt` | — | 2 (0) | Model rules | — | — | — | — |
| `tests.MatchingResponse` | — | 0 (0) | Academic | — | — | — | — |
| `tests.Question` | R D* B* | 8 (0) | Model rules | Studio controls content changes. Existing attempted tests keep assessment content | /panel/resources, /teacher/studio/:id/edit | panel/resources/questions, teacher/studio/tests | Resource Center, Studio parser and journey |
| `tests.QuestionGroup` | — | 1 (0) | Model rules | — | — | — | — |
| `tests.ReadingPassage` | — | 2 (0) | Model rules | Nested assessment authoring | /teacher/studio/:id/edit | teacher/studio/tests | Studio test suite |
| `tests.ReviewCard` | — | 0 (0) | Academic | Owned Smart Revision lifecycle | /smart-revision | tests/revision | learning workflow tests |
| `tests.StudentAnswer` | — | 3 (0) | Academic | Owned answer saves and scoped staff review | /take/:id, /panel/tests/:id/attempts | tests/attempts, panel/attempts | assessment and Resource Center |
| `tests.Test` | R D* B* T | 8 (0) | Model rules | Studio authoring/publishing, owner transfer, guarded bulk and eligible assessment deletion | /panel/resources, /teacher/studio, /panel/tests | panel/resources/tests, teacher/studio/tests, panel/tests | Resource Center, real converter journey |
| `tests.TestAttempt` | R D* B* | 7 (0) | Academic | Start, submit, void, regrade and reviewed terminal removal | /panel/resources, /take/:id, /panel/tests/:id/attempts | panel/resources/attempts, tests, panel/attempts | Resource Center, real exam |
| `token_blacklist.BlacklistedToken` | — | 0 (0) | Model rules | — | — | — | — |
| `token_blacklist.OutstandingToken` | — | 1 (0) | Model rules | — | — | — | — |
| `tuition.CourseBillingPolicy` | — | 3 (1) | Model rules | — | — | — | — |
| `tuition.CourseInvoice` | — | 3 (0) | Financial | — | — | — | — |
| `tuition.CoursePayment` | — | 1 (0) | Financial | — | — | — | — |
| `tuition.PaymentReminderLog` | — | 0 (0) | Financial | — | — | — | — |
| `tuition.StudentTuition` | — | 0 (0) | Financial | — | — | — | — |
| `tuition.StudentTuitionAgreement` | — | 2 (0) | Financial | — | — | — | — |
| `tuition.TuitionAuditLog` | — | 0 (0) | Audit | — | — | — | — |
| `vocabulary.GrammarAttempt` | — | 0 (0) | Academic | — | — | — | — |
| `vocabulary.GrammarCategory` | — | 2 (0) | Model rules | — | — | — | — |
| `vocabulary.GrammarExercise` | — | 1 (0) | Model rules | — | — | — | — |
| `vocabulary.StudentWordMistake` | — | 0 (0) | Academic | — | — | — | — |
| `vocabulary.VocabularyPack` | R D* B* | 1 (0) | Model rules | — | /panel/resources | panel/resources/vocabulary_packs | — |
| `weekly_reports.WeeklyGroupReport` | — | 2 (0) | Academic | Generated report snapshot | /groups/manage/:id | weekly reports | weekly-report tests |
| `weekly_reports.WeeklyReportDelivery` | — | 0 (0) | Academic | — | — | — | — |
| `weekly_reports.WeeklyReportSettings` | — | 0 (0) | Model rules | — | — | — | — |
| `weekly_reports.WeeklyStudentReport` | — | 2 (0) | Academic | Generated report snapshot | /groups/manage/:id | weekly reports | weekly-report tests |

Uploaded files use private storage and references from their owning records. The panel exposes a cleanup report. No new generic file deletion was introduced. Leaderboards have scoped ranking services, and shared media retention is governed by existing references. Arena Bot retains its existing configuration flag and account history guard. Safe replacement and historical Arena identity retirement still need explicit workflows.
