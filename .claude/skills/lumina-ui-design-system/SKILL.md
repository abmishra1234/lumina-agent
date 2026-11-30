---
name: lumina-ui-design-system
description: Lumina's world-class UI standard — design tokens, components, copy rules, accessibility and motion. Use whenever you create or change any screen, component or style in frontend/.
---

# Lumina UI design system

The visual idea is **dusk turning into golden hour**: deep indigo surfaces, a single
sodium-gold "light" accent, rose-dusk as the secondary. The one memorable element is the
**light-beam compare slider** (`components/CompareSlider.tsx`). Don't add competing hero effects.

## Tokens (src/styles.css `@theme`)
| Token | Hex | Use |
|---|---|---|
| `dusk-900` | #191A2E | app background (never pure/near black) |
| `dusk-800/700/600` | #212342 / #2C2F57 / #3B3F70 | panes, controls, hover |
| `paper` | #F5F1FF | primary text, selected segment |
| `haze` | #A9A7C8 | secondary text |
| `sun` / `sun-soft` | #FFC566 / #FFE3A8 | primary action, focus ring, selected chips |
| `rose` | #F39BB0 | caution, cloud tier, sponsored |
| `mint` | #8FE3C4 | privacy-positive, success, on-device |
| `alarm` | #FF8A7A | destructive and errors |

Type: **Bricolage Grotesque Variable** (`.display`, width 85, tight tracking) for headlines and
big numbers; **Instrument Sans Variable** for everything else. Fonts are self-hosted via
`@fontsource-variable/*`, so never add Google Fonts links (CSP blocks them).

Radii carry hierarchy: panes `--radius-pane` (22px), controls `--radius-control` (12px), pills `rounded-full`.

## Components (src/components/ui.tsx), so reuse before creating
`Button` (sun | ghost | quiet | danger, `loading`), `Toggle` (switch with hint), `Segmented`
(radiogroup), `Meter`, `Modal` (dialog, Esc/overlay close), `Field`, `inputCls`, `useToast`.
Page layout: `pane` surfaces on a 2-column grid `lg:grid-cols-[1.2–1.4fr_1fr]` with `items-start`.

## Copy rules
- Sentence case everywhere. No ALL-CAPS eyebrows, no `→` in buttons, no "A · B · C" meta strings.
- Buttons say exactly what happens ("Publish to 3 networks", "Create private link"), and the
  resulting toast reuses the verb ("Published.").
- Errors say what happened and how to fix it; they never apologise or blame the user.
- Body-related copy is **supportive**: "goal", "refresh", "progress". Never use "flaws", "fix your body", "ugly".
- Privacy is stated plainly at the point of action ("deleted within 15 minutes").

## Numbered markers
Use numbers **only** for real sequences (HITL loop stepper, plan steps, weeks). Not for feature lists.

## Accessibility (WCAG 2.2 AA, required)
- Every interactive element is a `<button>`/`<a>`/input with an accessible name; toggles use `role="switch"`, choice groups `role="radiogroup"`.
- Visible `:focus-visible` ring (sun). Hit targets ≥ 40px on mobile.
- Contrast: `haze` on `dusk-800` passes AA for ≥14px; don't put `haze` text on `dusk-700`.
- `prefers-reduced-motion` is honoured globally; motion only responds to user action (modal, toast, finish hint).
- Images have meaningful `alt`; decorative icons are `aria-hidden` or inside labelled buttons.

## Responsive
Mobile-first; bottom tab bar under `md`. Check 390×844 and 1440×900. Long panes scroll internally (`max-h-[78dvh] overflow-y-auto`).

## Review checklist (run before finishing UI work)
1. `cd frontend && npm run build` passes (strict TS).
2. Screenshot desktop + mobile (see `lumina-testing` skill, `e2e/smoke.mjs`) and look at them.
3. No new colours outside tokens; no new font families; no duplicated component.
4. Copy re-read against the rules above. Remove one accessory.
