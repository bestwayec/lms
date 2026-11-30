# GRANDEC NEXT 9.2 progress

| Phase | Status | Evidence or work ahead |
|---|---|---|
| 0. Design audit | Captured | Thirteen existing routes were captured at 390 and 1366 px using local Django and synthetic accounts. |
| 1. Direction | Ready for review | Three desktop/mobile concept treatments. Recommend Premium academic. |
| 2. Design system | Pilot | Landing tokens and component treatment are in use. Shared authenticated components await owner approval. |
| 3. Public landing | Implemented | Editorial opening, five-subject index, exam and Telegram previews, classroom entry, pricing, FAQ and existing testimonials. |
| 4. Student product | Audited | Dashboard, catalogue, exam detail and Learning Path captured. Full redesign awaits approval. |
| 5. Teacher workspace | Audited | Overview and classroom detail captured. Full redesign awaits approval. |
| 6. Administration | Audited | Dashboard, users and billing captured. Full redesign awaits approval. |
| 7. Smart Builder | Audited | Existing form captured and real browser journeys rerun. Three-panel desktop and focused mobile design await approval. |
| 8. Exams | Audited | Real synthetic attempt captured. Existing practice and import flows retained. Format-specific layout work awaits approval. |
| 9. Mini App | Audited | Existing phone layout and a real preview are included. Dedicated native redesign awaits approval. |
| 10. Motion and performance | Pilot | Light CSS transitions, reduced motion and responsive WebP images. See the performance report. |
| 11. QA | Pilot | Eight widths, both themes and three locales for the landing slice. Baseline captures and regression outcomes are in the visual QA report. |
| 12. Handoff | Draft | [PR #156](https://github.com/bestwayec/lms/pull/156) was opened from `feat/grandec-next-9-2-premium-redesign` on v5.2.0. Owner review is required before the authenticated redesign. |

PRs #154 and #155 were already merged upstream when this branch was created. Earlier local evidence is preserved in the existing workspace stash. The saved onboarding setup continues to target `main`. Production and deployment policy remain under owner control.
