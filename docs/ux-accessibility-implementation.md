# UX/UI & WCAG 2.2 AA Accessibility Hardening Plan

- **Type**: Implementation
- **Status**: Implemented
- **Date**: 2026-12-26

---

## 1. Context

A full UX/UI and WCAG 2.2 Level AA audit of the zero-build-step Vanilla ES-Module frontend (`core/static/` and `modules/dedup/static/`) identified 14 accessibility, keyboard-navigation, contrast, state-management, and responsive-layout improvements.

## 2. Goal

Resolve all 14 findings without adding frontend dependencies or a build step, ensuring full keyboard/screen-reader operability, WCAG 2.2 AA contrast in both Dark and Light themes, double-submit protection, and bug-free Queue/Grid review flows.

## 3. Scope

1. **Native `<dialog>` Modals (`index.html`, `shell.js`, `comparator.js`)** `[CRITICAL]` — Replace custom modal `<div>`s with native `<dialog>` using `.showModal()` / `.close()`, providing built-in focus trapping, background `inert`, `Escape` dismissal, and focus restoration to the trigger.
2. **Keyboard & Touch Accessible Controls (`module.js`, `comparator.js`)** `[CRITICAL]` — Convert `.thumb-wrap` to `<button type="button">`, make `#d-curtain-divider` a keyboard-operable `role="slider"` using Pointer Events (`setPointerCapture`), and add Zoom `+` / `−` buttons.
3. **Valid Dashboard Links (`shell.js`, `shell.css`)** `[CRITICAL]` — Replace `<a><button>` with `<a class="btn accent-btn">`.
4. **Guarded Global Shortcuts (`module.js`)** `[HIGH]` — Ignore shortcuts when `Ctrl`/`Cmd`/`Alt` is held, when any `<dialog open>` is active, or when focus is inside interactive controls; remove bare global `Enter`.
5. **Loading, Disabled & Error Recovery States (`shell.js`, `module.js`, `comparator.js`)** `[HIGH]` — Disable async action buttons with `aria-busy="true"` while in flight, add inline error banner + Retry on fetch failures, add loading placeholders, and download export via `fetch()` + `Blob` instead of `window.location.href`.
6. **Light-Theme Contrast (`shell.css`)** `[HIGH]` — Introduce `--ok-text: #166534` and `--warn-text: #92400e` (> 6:1 contrast on tinted surfaces).
7. **ARIA Names, States & Decorative Icons (`index.html`, `shell.js`, `module.js`)** `[HIGH]` — Add `aria-label` on icon-only buttons and search input, `aria-current="page"` on active nav items, `aria-pressed` on toggles, `role="progressbar"` on progress bar, and `aria-hidden="true"` on decorative symbols.
8. **Bulk Selection Safety & Feedback (`module.js`)** `[MEDIUM]` — Push previous selection snapshot onto Undo stack before `Clear` / `Auto: All` / `Auto: Identical` and show confirmation toast.
9. **Queue Skip Fix & In-Place Checkbox Updates (`module.js`)** `[MEDIUM]` — Verify whether `groupId` still occupies `state.queueIndex` after `refreshAll()` before advancing; update card `.selected` state and stats in place on single-checkbox toggle to preserve focus.
10. **Full EN/PT i18n & Disabled Trash CTA (`shell.js`, `i18n.js`, `module.js`)** `[MEDIUM]` — Localize all runtime strings, preserve `<code>` markup inside `.safety-box`, and disable `#d-trash-open` when `selected_count === 0`.
11. **3+ Item Comparator Pickers & Responsive `<680px` (`comparator.js`, `module.css`)** `[MEDIUM]` — Add A/B `<select>` pickers when a group has > 2 items, dynamic `"Keep A (trash N others)"` copy, and stacked `.cmp-meta-bar` on narrow screens.
12. **Clean Broken-Image Fallback (`module.js`, `comparator.js`, `module.css`)** `[MEDIUM]` — Display a clear `"Preview unavailable"` placeholder when thumbnails fail to load.
13. **Touch Targets, Reduced Motion & Mobile Safety Pill (`shell.css`, `module.css`, `index.html`)** `[LOW]` — Add `@media (pointer: coarse)` 44px targets, `@media (prefers-reduced-motion: reduce)`, and a compact topbar safety badge on mobile.
14. **Skip-to-Content Link & Semantic Group Headings (`index.html`, `module.js`)** `[LOW]` — Add `<a class="skip-link" href="#module-root">` and use `<h2>` for duplicate group headings.

## 4. Safety & Privacy Review

- [x] Pure frontend UX/accessibility enhancement; preserves `X-Toolkit-Token`, CSP (`script-src 'self'`), `escapeHtml()`, and `SIM` confirmation.

## 5. Acceptance Criteria

- [x] All 14 UX/UI & WCAG 2.2 AA items implemented cleanly.
- [x] `pytest -v` passes completely (including static safety & security tests) and `git status` is clean.
