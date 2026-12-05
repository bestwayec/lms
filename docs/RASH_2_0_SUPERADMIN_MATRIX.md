# RASH 2.0 owner operations

| Resource group | Status | Evidence or gap |
| --- | --- | --- |
| Attempts, results, manual results and certificates | VERIFIED for covered paths | Void reconciliation reverses XP and revisits homework and reports. Certificate revoke and reinstate are covered. A mobile web journey exercises a permanent eligible-result removal. |
| User, teacher and administrator lifecycle | PARTIAL | Existing owner controls, service-account replacement and teacher-resource reassignment have backend coverage. The browser suite exercises a disposable unused account. Full create-edit-delete coverage for each role is outstanding. |
| Classrooms, groups, centers and branches | PARTIAL | Classroom authorization and the owner resource tools remain available. Bulk permanent deletion for eligible groups and test assignments requires a dependency token for every record. The backend test confirmed that a stale token rolls back earlier deletions in the batch. Browser batch acceptance and the remaining dependency workflows are open. |
| Centers, branches, courses, modules and lessons | VERIFIED in the Resource Center API | The owner can create, edit and permanently delete an eligible record. Creation validates parent and owner references. The Django regression verifies audit history, removal and preservation of unrelated accounts. Browser lifecycle coverage remains open. |
| Subject/topic, assessment, question, package, essay, homework and attendance | PARTIAL | Test versioning, ownership, grading and selected dependencies are covered. Repeat destructive lifecycle acceptance against each eligible resource through the web. |
| Vocabulary, grammar, Arena, Telegram links, conversion, calibration, reports and media | PARTIAL | The resource center, audited actions and archive/restore tests exercise representative operations. Verify permanent deletion for eligible records and protection of shared or retained data per resource. |
| Mandatory financial and audit retention | VERIFIED for tested cases | The owner tests cover retained manual and financial history and relevant scope restrictions. |

Administrative previews, recent authentication and audit reasons remain part of the corresponding destructive routes. Scope the release claim to the specific operations exercised in the browser and Django suite.
