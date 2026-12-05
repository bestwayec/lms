# RASH 2.0 subject and assessment matrix

| Subject | Web center | Assessment behavior | Verification |
| --- | --- | --- | --- |
| Uzbek language and literature | `/uzbek` | Practice and qualifying full Rasch mocks. The published full Uzbek package requires the separately assessed essay. | VERIFIED for the seven-tab library and the existing Uzbek lifecycle suite. |
| Chemistry | `/chemistry` | Configurable Rasch practice and mocks, with no automatic Uzbek essay requirement. Formula and numeric answer normalization are subject-specific. | VERIFIED for center navigation and the reviewed mock browser lifecycle below. |
| Biology | `/biology` | Configurable Rasch practice and mocks. Genetics and numerical-ratio answer normalization apply. | VERIFIED for center navigation and the reviewed mock browser lifecycle below. |
| Law | `/law` | Configurable Rasch practice and mocks. The center labels the relevant track as practice. | VERIFIED for center navigation and the reviewed mock browser lifecycle below. Certification eligibility remains BLOCKED. |
| English | `/english` | IELTS Academic, IELTS General, Multilevel and English practice use independent scoring. Stored legacy subject values are preserved. | VERIFIED for profile precedence and the dedicated center link. Full listening, writing and speaking device acceptance is PARTIAL. |

The configured examination profiles are maintained in `apps/tests/exam_profiles.py`. A practice listing or an internal calibrated score confers no official national equivalence.

Each reviewed mock browser test imports two synthetic questions, selects the full mock profile, obtains owner approval through the policy API, publishes, assigns to a classroom, and submits one correct and one incorrect answer at 390 px. The learner sees the calibration-pending result and opens the missed question in subject-scoped Smart Revision. The authorized teacher sees the exact mistake and zero awarded objective points. These runs use provided keys and no calibration thresholds. [Real Django Playwright scenarios](../frontend/e2e/real/next93-hotfix.spec.ts)
