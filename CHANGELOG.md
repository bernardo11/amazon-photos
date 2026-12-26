# Changelog

All notable changes to this project will be documented in this file.

## [0.2.0] - 2026-12-26

### Changed
- Refactored into a **modular multi-utility architecture** (`amazon-photos-toolkit` package with `amazon-photos` primary CLI and `amazon-dedup` backwards-compatible alias):
  - **`core/` platform layer:** shared `auth`, `SafeAmazonPhotos`, `CoreStore` (`media_nodes`, `audit_log` with `module_id`, `meta`), `catalog` sync, `AppContext` DI container, `BaseModule` / `ModuleRegistry`, and FastAPI App Shell (`/api/core/*`).
  - **`modules/dedup/` vertical slice:** self-contained Duplicate Finder module mounted at `/api/modules/dedup/*`, `/modules/dedup/static/*`, and `amazon-photos dedup ...`.
  - **Zero-build-step ES-Module Frontend Shell:** dynamic sidebar, Overview Dashboard (`#/dashboard`), clean `mount()` / `unmount()` lifecycle with `AbortController` listener cleanup, and centralized Recycle Bin (`SIM`) + History/Restore modals.
- Added pluggable module registration test (`test_custom_module_registration`) and architecture proposal in `docs/modular-architecture-proposal.md`.
- Hardened architecture per security & code quality audit (`docs/architecture-hardening-implementation.md`):
  - Composition-based `SafeAmazonPhotos` facade (`_PatchedAmazonPhotos` private, `delete` structurally absent) + `MediaClient` Protocol.
  - Centralized `RecycleBinService` + bulk `CoreStore.sum_media_bytes()` eliminating CLI/Web workflow drift and N+1 SQLite queries.
  - 12-Factor `os.environ` precedence in `load_cookies()` + `Settings.from_env()`.
  - Extracted `core/utils.py`, `DisjointSet`, `TIER_ORDER`, `DetectionResult`, O(1) `DedupStore.get_group()`, pagination on `GET /groups`, `Literal` bulk presets, structured `logging`, and FastAPI `lifespan`.
  - Split `modules/dedup/static/` into `i18n.js`, `comparator.js`, and `module.js`, and replaced `window.prompt()` with an accessible Restore confirmation modal.
- Applied comprehensive security hardening (`docs/security-hardening-implementation.md`):
  - `TrustedHostMiddleware` (DNS rebinding defense), per-launch `X-Toolkit-Token` CSRF guard, strict `Origin` validation, and security headers (`CSP`, `X-Frame-Options: DENY`, `CORP: same-origin`, `nosniff`, `no-referrer`).
  - Domain-scoped `httpx.Cookies`, redirect host allowlist, strict `NODE_ID_RE` validation, `Literal[384, 1200]` thumbnail widths, 10 MB image cap, disabled OpenAPI docs, generic `502` errors, Pillow `MAX_IMAGE_PIXELS` cap, CRLF cookie rejection, `(md5, size)` exact grouping, and Bandit + `pip-audit` CI job.
- Applied WCAG 2.2 AA & UX hardening (`docs/ux-accessibility-implementation.md`):
  - Migrated all 4 modals to native `<dialog>` with focus trapping, `Escape` dismissal, and trigger focus restoration; replaced `<a><button>` with `<a class="btn">`; added skip-to-content link and `<h2>` group headings.
  - Converted thumbnails to `<button>`, Curtain divider to a keyboard + Pointer Events `role="slider"`, added Zoom `+`/`−` buttons and 3+ item A/B pickers, guarded global shortcuts against modifiers/open dialogs, fixed Queue-mode skip bug & in-place checkbox focus, added anti-double-submit `aria-busy`, Light-theme AA contrast tokens, full EN/PT i18n, broken-image fallback, and 44px touch targets + `prefers-reduced-motion`.

## [0.1.0] - 2026-12-21

### Added
- Initial `src/` Python package layout with `pyproject.toml`, `amazon-dedup` CLI, SQLite incremental store (`state.db`), exact MD5 / visual pHash + Laplacian sharpness / video detectors, FastAPI local review UI, `pytest` suite, and GitHub Actions CI.
