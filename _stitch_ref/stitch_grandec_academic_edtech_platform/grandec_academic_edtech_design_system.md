---
name: "GRANDEC — Academic Obsidian & Tactile Ivory"
description: "Dual-theme academic EdTech design system combining editorial Instrument Serif headlines, tactile 3D gamification controls, and high-density analytics."
---

## Overview

GRANDEC (grandec.uz) is an ultra-modern, gamified academic EdTech platform built for Uzbekistan's national certification (Milliy sertifikat), teacher attestation (Attestatsiya), and IELTS/Multilevel preparation. The visual language balances editorial academic prestige—anchored by **Instrument Serif** headlines and golden phoenix accents—with Duolingo-inspired tactile 3D action buttons, vibrant streak gamification, and crisp high-density bento dashboards.

All visible UI copy is strictly in Uzbek. The system supports seamless switching between **Academic Obsidian (Dark Mode, default)** and **Academic Ivory (Light Mode)** via a glassmorphic top navigation toggle.

## Colors

The color architecture pairs deep obsidian (`#0B0D10`) and warm alabaster (`#F8F9FA`) canvases with shared tactile gamification accents that retain their energy across both themes.

- **Primary (Vibrant Emerald):** `#22C55E` with `#15803D` (`emerald-lip`) for 3D tactile bottom borders (`border-b-4`), paired with `#002109` (`on-primary`) for high-contrast legibility.
- **Streak Gamification:** `#FF9900` (`streak-amber`) to `#F56200` (`streak-orange`) gradients for XP badges, flame streaks, and progress milestones.
- **AI Studio & Analytics:** `#3B82F6` (`indigo-ai`) for AI essay feedback, gateway status, and cohort analytics.
- **Academic Gold:** `#D4AF37` (`gold`) for the phoenix crest, Pro tier elevation, and eyebrow accents.

```yaml
colors:
  primary: "#22C55E"
  on-primary: "#002109"
  emerald-lip: "#15803D"
  emerald-soft: "#DCFCE7"
  streak-amber: "#FF9900"
  streak-orange: "#F56200"
  on-streak: "#2C1600"
  indigo-ai: "#3B82F6"
  on-indigo-ai: "#1E1E1E"
  gold: "#D4AF37"
  gold-bright: "#E9C349"
  gold-dim: "#917400"
  vip-purple: "#A855F7"
  rose-accent: "#F43F5E"
  lime-accent: "#84CC16"
  success: "#22C55E"
  warning: "#F59E0B"
  error: "#EF4444"
  light:
    surface: "#F8F9FA"
    surface-container-low: "#F1F5F9"
    surface-container: "#FFFFFF"
    surface-container-high: "#E2E8F0"
    on-surface: "#0F172A"
    on-surface-variant: "#475569"
    outline: "#CBD5E1"
    outline-variant: "#E2E8F0"
  dark:
    surface: "#0B0D10"
    surface-container-low: "#101318"
    surface-container: "#13161C"
    surface-container-high: "#1C212B"
    on-surface: "#F8FAFC"
    on-surface-variant: "#94A3B8"
    outline: "#2A313D"
    outline-variant: "#1E242E"
```

## Typography

Editorial **Instrument Serif** headlines establish academic authority—using italic emphasis for key phrases like *"bir joyda."*—paired with **Plus Jakarta Sans** for crisp UI controls, test options, and dense dashboard metrics. **Source Code Pro** handles cohort IDs (`#GR-XXX`), AI Gateway statuses, and tabular telemetry.

```yaml
typography:
  display-lg:
    fontFamily: "Instrument Serif"
    fontSize: 60px
    fontWeight: 400
    lineHeight: 66px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Instrument Serif"
    fontSize: 32px
    fontWeight: 400
    lineHeight: 38px
    letterSpacing: -0.25px
  display-md:
    fontFamily: "Instrument Serif"
    fontSize: 44px
    fontWeight: 400
    lineHeight: 50px
    letterSpacing: -0.3px
  display-md-mobile:
    fontFamily: "Instrument Serif"
    fontSize: 30px
    fontWeight: 400
    lineHeight: 36px
    letterSpacing: -0.2px
  headline-lg:
    fontFamily: "Instrument Serif"
    fontSize: 36px
    fontWeight: 400
    lineHeight: 42px
    letterSpacing: -0.2px
  headline-lg-mobile:
    fontFamily: "Instrument Serif"
    fontSize: 28px
    fontWeight: 400
    lineHeight: 34px
    letterSpacing: -0.15px
  headline-md:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 22px
    fontWeight: 700
    lineHeight: 30px
    letterSpacing: -0.2px
  title-lg:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 18px
    fontWeight: 700
    lineHeight: 26px
    letterSpacing: -0.1px
  title-md:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 26px
    letterSpacing: 0px
  body-md:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 22px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 14px
    fontWeight: 700
    lineHeight: 20px
    letterSpacing: 0.1px
  label-md:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 12px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.2px
  label-sm:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 11px
    fontWeight: 600
    lineHeight: 14px
    letterSpacing: 0.4px
  mono-md:
    fontFamily: "Source Code Pro"
    fontSize: 13px
    fontWeight: 600
    lineHeight: 18px
    letterSpacing: 0px
  mono-sm:
    fontFamily: "Source Code Pro"
    fontSize: 11px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.2px
```

## Layout & Spacing

The landing flow uses a **Fixed-Max-Width Grid** (`max-w-7xl`, 1280px) with generous section rhythm (`64px`–`80px` vertical spacing) and crisp bento card grids (`16px`–`24px` gutters). The `/panel` Admin & Learning Bento Dashboard switches to a high-density `256px` persistent sidebar paired with a compact fluid bento workspace (`12px`–`16px` gutters).

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 64px
  page-margin: 24px
```

## Elevation & Depth

- **Dark Mode (Academic Obsidian):** Depth is conveyed through tonal stepping (`#0B0D10` canvas → `#13161C` frosted cards → `#1C212B` nested pills) paired with crisp `1px` borders (`rgba(255, 255, 255, 0.08)`), subtle glass blur on sticky headers/modals, and warm ambient radial glows behind hero and gamification cards.
- **Light Mode (Academic Ivory):** Cards use pure white (`#FFFFFF`) with layered soft daylight elevation (`0 6px 24px rgba(15, 23, 42, 0.06)`) and crisp `1px` borders (`#E2E8F0`).
- **Tactile 3D Controls:** Primary CTA buttons and interactive quiz options combine a subtle top-edge inner highlight (`inset 0 1px 0 rgba(255, 255, 255, 0.15)`) with a `border-b-4` bottom lip (`#15803D` for emerald, `#C2410C` for orange) that depresses smoothly (`active:translate-y-[2px] active:border-b-2`) on click.
- **Live Status Indicators:** Real-time WebSocket features, AI Gateway monitors, and active streaks use subtle pulsing status dots (emerald green for online/OK, amber for pending review, orange for active streak).

## Shapes

Rounded corners balance friendly gamification with crisp academic structure: cards use `16px`–`20px` radii, interactive quiz options and inputs use `12px`, and status pills/switchers use full pill radii.

```yaml
rounded:
  sm: 6px
  DEFAULT: 10px
  md: 12px
  lg: 16px
  xl: 20px
  2xl: 24px
  full: 9999px
```

## Motion & Micro-interaction

Interactions feel immediate and tactile. Tactile 3D buttons depress in `100ms` with top-edge inner specular highlights, quiz option selections snap with emerald confirmation and floating `+15 XP` badge reveals, and theme transitions smoothly interpolate background and border colors without animating layout geometry.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 240ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

- **Language:** Strictly Uzbek across all navigation, headings, buttons, badges, pricing, FAQ, and `/panel` analytics.
- **Tone:** Encouraging, clear, and academically credible—combining official exam terminology (*Milliy sertifikat*, *Attestatsiya*, *BMB mezonlari*) with motivating gamification cues (*Kunlik Streak!*, *+15 XP*).
- **Numbers & Currency:** Use `tabular-nums` for all XP counters, timers, UZS pricing (`15 000 so'm / 30 kun`), Telegram Stars (`⭐ 60 Stars`), and `/panel` metrics.

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Accordion** → `@components/accordion.html` — `accordion-single`, `accordion-group`
- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
