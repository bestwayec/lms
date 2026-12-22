# RASH 2.0 visual QA

The continuation captured actual 390 px Chromium screenshots for JSON review before and after a question split and the restored Studio draft. The mobile test used real Django APIs and confirmed the saved key was preserved after split, merge, reload and restoration. Mobile review uses page scrolling so follow-up questions remain visible below expanded editors.

Chromium rendered the original Uzbek center from `6995325` and the candidate with live local Django. Saved captures include the two Uzbek mobile layouts, Biology, Chemistry, Law, English, and the Chemistry Mini App in light and dark. The checks cover 396 combinations across six routes, eleven widths, three locales and two themes. Horizontal overflow and missing navigation were absent in those measurements.

The initial screenshot review exposed untranslated Law and Chemistry copy on a long-running development server. The locale cache was refreshed and the affected headings were verified in a fresh browser session. The browser journey also checked website and Mini App navigation and preserved the Law filter in Learning Path.

The accepted screenshot coverage applies to these six routes. Landing, workspaces, media, editor, analytics, and the full keyboard and touch matrix remain open.
