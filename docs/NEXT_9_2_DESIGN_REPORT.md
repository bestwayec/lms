# GRANDEC NEXT 9.2 design direction

The redesign starts from `ccfc82c` on `origin/main`, the v5.2.0 release. The initial public pilot and three concept studies informed the approved continuation below.

## Concepts

The three landing concepts were rendered from the same existing page with temporary browser stylesheets. The views use existing GRANDEC copy and navigation and share the same synthetic test illustration for comparison. The Mini App study uses the existing classroom actions, filters, test records and tabs from a synthetic student session.

| Direction | Treatment | Evidence |
|---|---|---|
| A · Professional SaaS | Neutral surfaces, tighter typography and panels suited to dense operational work. | [Desktop](ux-evidence/next9-2/concept-a-professional-1366.jpg) · [Mobile](ux-evidence/next9-2/concept-a-professional-390.jpg) |
| B · Premium academic | Warm neutral surfaces, editorial display type and restrained green and gold. Gives the Humo identity room to read. | [Desktop](ux-evidence/next9-2/concept-b-academic-1366.jpg) · [Mobile](ux-evidence/next9-2/concept-b-academic-390.jpg) |
| C · Mobile-first learning | Compact subject rows, lighter hierarchy, and a Mini App home that brings classrooms and test discovery above streaks and statistics. | [Desktop](ux-evidence/next9-2/concept-c-mobile-1366.jpg) · [Mobile](ux-evidence/next9-2/concept-c-mobile-390.jpg) · [Mini App study](ux-evidence/next9-2/concept-c-mini-app-390.jpg) |

**Recommendation — Direction B.** Use B for the brand and editorial surface. Adopt C's compact, task-first patterns when applying it to the student and Telegram experiences. Admin tables can use A's density while sharing the same palette and interaction conventions.

## Initial landing pilot

- Rebuilt the opening around two clear actions and a responsive editorial image created for this pilot. Retained the Humo lockup and locale controls.
- Changed the five-subject section to compact, touch-sized rows on small screens and a shared index on desktop. Each subject still opens the existing catalogue and stores the selected subject.
- Added previews taken from the real exam runner and Mini App using synthetic accounts. The classroom card opens the real join screen, and preview links open their corresponding routes.
- Kept IELTS and Multilevel, national certificates, attestation and writing practice. Plans and consent-approved testimonials still come from the existing APIs.
- The mobile menu closes on navigation and Escape. Language controls stay within the phone viewport and have 44 px targets. The existing skip link focuses the main landmark. The redesigned transitions respect reduced motion.

[Landing on desktop](ux-evidence/next9-2/after-landing-light-1366.jpg) · [Landing on mobile](ux-evidence/next9-2/after-landing-light-390.jpg) · [Dark mobile](ux-evidence/next9-2/after-landing-dark-390.jpg) · [Product previews](ux-evidence/next9-2/after-platform-light-1366.jpg)

## Initial Design System 3.0 proposal

This slice establishes local surface, text, border, brand, focus, radius and motion tokens. Georgia supplies the editorial display hierarchy without a font download. Body text uses the existing application stack. Warm paper and charcoal form the two neutral canvases. Moss indicates action and focus. Gold appears on subject marks and selected accents. The sampled calls to action and mobile menu controls are at least 44 CSS pixels high.

| Component | Proposed application across the platform |
|---|---|
| Buttons, inputs, selects | Quiet outlined controls with one filled primary action per workflow, clear states, wrapped labels and a visible focus ring. |
| Cards and data tables | Compact mobile rows and desktop tables with consistent headers, pagination and a stable secondary-action menu. |
| Dialogs, drawers, bottom sheets and dropdowns | Shared header, scrollable body and persistent footer. Explicit dismissal, focus restoration and consequences for sensitive actions. |
| Navigation | Role-appropriate route groups, Humo mark at collapsed widths, labeled bottom navigation on mobile and Mini App. |
| Toasts, loaders, empty and error states | Existing semantic tones. Keep async feedback next to the affected action and offer recovery when supported. |
| Assessment controls | Separate timer, progress, flagging and confirmed save status. Keep exam reading and writing free from decorative motion. |

## Approved continuation

The owner approved all phases and selected a hybrid of the three studies. Design System 3.0 supplies the shared neutral light and charcoal dark surfaces, moss actions and focus, gold premium accents, semantic feedback, spacing, and responsive control density. All three directions keep the Humo identity.

| Surface | Direction | Implementation |
|---|---|---|
| Public and authentication | Premium academic | The landing hero pairs two real product captures. Sign-in and registration share the editorial title scale and compact form shell. System fonts and responsive WebP images keep the public path light. |
| Student workspace | Mobile-first learning | The dashboard leads with progress, the active attempt and homework. The catalogue keeps search and results visible behind a compact disclosure for joining by code. Learning Path lifts due revision above metrics, and mobile navigation provides a direct route to it. |
| Teacher and classrooms | Professional SaaS | The workspace uses a compact action index for attendance, assignments, classrooms, results and Test Studio. Classroom options use a horizontally scrollable tab rail, with existing nested actions retained. |
| Admin and billing | Professional SaaS | The dashboard prioritizes payment and grading queues. Users keep search visible while compact filters expand on phones. The teacher directory adapts as records, and billing keeps administrative destinations separate from its plan and payment tabs. |
| Smart Builder | Professional SaaS | A block outline joins the editor and assessment preview on wide screens. On smaller screens, the outline opens on demand and focuses the selected block. Publishing a newly created draft now opens the assignment dialog after the saved route loads. |
| Exams | Task-focused shared system | IELTS and Multilevel passage/questions panes scroll independently on wide screens and switch on phones. Listening retrieves audio with the existing authenticated download client and server playback schedule. Writing and speaking share the exam shell. The non-English runner keeps subject-specific content and tool permissions, with a compact timer, progress and tool bar. |
| Telegram Mini App | Mobile-first learning | Home gives priority to classroom access and test discovery. Navigation signals the active tab, clears room for the keyboard and respects Telegram safe areas and theme parameters. The profile links to the existing Learning Path and subscription routes. |

The changes retain the existing React routes, API calls, and role guards. The shared primitives cover buttons, fields, cards, tables, dialogs, drawers, status feedback and loading states. Specialized supplement pages such as Arena, reports and English learning studios inherit the shell and tokens. Individual legacy screens and external integration states are described in the visual QA report.

## Opus continuation

New screens reuse Sol's Design System 3.0 primitives instead of new components: the `pt-*` list and table pattern, `Modal`, `Alert`, `Dropdown`, `EmptyState`, `lp-*` progress bars and the semantic colour tokens. No literal colours were introduced; every new style reads `--bg-*`, `--text-*`, `--border-*`, `--warning-*`, `--success-*` and `--brand-primary`, so both themes follow the existing palette.

| Screen | Decisions |
|---|---|
| Resource Center | Scrollable pill rail of resource types with live counts, search and state filter in one toolbar, row action menu (edit, transfer, archive or restore, review deletion). On phones the table collapses to selectable cards with the action menu in the first row. The deletion dialog lists dependency categories as compact rows; retained categories use the warning surface. |
| Ona tili center | Subject eyebrow and title, tool shortcuts, four exam-track cards and a two-column grid of progress, revision, essays and history. Empty states explain how data appears instead of showing placeholders. |
| Builder profile panel | A bordered note in the publish step showing official or practice status, the profile version and the exact differences. |
| Results | A practice-estimate note above the score that states the official Rasch levels. |

Fixed during review: raw ISO timestamps in list rows, Django's generated name for membership rows, and confirmation inputs without `type="text"` (they missed the design-system input style, also in the older permanent-deletion dialog).
