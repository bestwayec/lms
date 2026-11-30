# GRANDEC NEXT 9.2 design direction

The redesign starts from `ccfc82c` on `origin/main`, the v5.2.0 release. The brief requires owner approval before applying the direction across the platform. This draft contains a reversible public landing slice and three concept studies.

## Concepts

Each concept was rendered from the same existing landing page with a temporary browser stylesheet. The views use existing GRANDEC copy and navigation and share the same synthetic test illustration for comparison.

| Direction | Treatment | Evidence |
|---|---|---|
| A · Professional SaaS | Neutral surfaces, tighter typography and panels suited to dense operational work. | [Desktop](ux-evidence/next9-2/concept-a-professional-1366.jpg) · [Mobile](ux-evidence/next9-2/concept-a-professional-390.jpg) |
| B · Premium academic | Warm neutral surfaces, editorial display type and restrained green and gold. Gives the Humo identity room to read. | [Desktop](ux-evidence/next9-2/concept-b-academic-1366.jpg) · [Mobile](ux-evidence/next9-2/concept-b-academic-390.jpg) |
| C · Mobile-first learning | Compact subject rows, lighter hierarchy and short routes to learning tasks. | [Desktop](ux-evidence/next9-2/concept-c-mobile-1366.jpg) · [Mobile](ux-evidence/next9-2/concept-c-mobile-390.jpg) |

**Recommendation — Direction B.** Use B for the brand and editorial surface. Adopt C's compact, task-first patterns when applying it to the student and Telegram experiences. Admin tables can use A's density while sharing the same palette and interaction conventions.

## Implemented landing slice

- Rebuilt the opening around two clear actions and a responsive editorial image. Retained the Humo lockup and locale controls.
- Changed the five-subject section to compact, touch-sized rows on small screens and a shared index on desktop. Each subject still opens the existing catalogue and stores the selected subject.
- Added previews taken from the real exam runner and Mini App using synthetic accounts. The classroom card opens the real join screen, and preview links open their corresponding routes.
- Kept IELTS and Multilevel, national certificates, attestation and writing practice. Plans and consent-approved testimonials still come from the existing APIs.
- The mobile menu closes on selection and Escape. The existing document skip link now focuses the landing main landmark. The redesigned interaction transitions respect reduced motion.

[Landing on desktop](ux-evidence/next9-2/after-landing-light-1366.jpg) · [Landing on mobile](ux-evidence/next9-2/after-landing-light-390.jpg) · [Dark mobile](ux-evidence/next9-2/after-landing-dark-390.jpg) · [Product previews](ux-evidence/next9-2/after-platform-light-1366.jpg)

## Design System 3.0 proposal

This slice establishes local surface, text, border, brand, focus, radius and motion tokens. Georgia supplies the editorial display hierarchy without a font download. Body text uses the existing application stack. Warm paper and charcoal form the two neutral canvases. Moss indicates action and focus. Gold appears on subject marks and selected accents. Button and menu targets are at least 44 CSS pixels high in the tested layouts.

| Component | Proposed application across the platform |
|---|---|
| Buttons, inputs, selects | Quiet outlined controls with one filled primary action per workflow, clear states, wrapped labels and a visible focus ring. |
| Cards and data tables | Compact mobile rows and desktop tables with consistent headers, pagination and a stable secondary-action menu. |
| Dialogs, drawers, bottom sheets and dropdowns | Shared header, scrollable body and persistent footer. Explicit dismissal, focus restoration and consequences for sensitive actions. |
| Navigation | Role-appropriate route groups, Humo mark at collapsed widths, labeled bottom navigation on mobile and Mini App. |
| Toasts, loaders, empty and error states | Existing semantic tones. Keep async feedback next to the affected action and offer recovery when supported. |
| Assessment controls | Separate timer, progress, flagging and confirmed save status. Keep exam reading and writing free from decorative motion. |

The authenticated shell, assessment surfaces and shared app-wide component rollout await design approval. The audit records which areas should be designed next.
