# Security Hardening Implementation Plan

- **Type**: Implementation
- **Status**: Implemented
- **Date**: 2026-12-26

---

## 1. Context

A comprehensive security audit of `amazon-photos-toolkit` v0.2.0 identified 8 security improvements focused on protecting live Amazon Photos session cookies and the local `127.0.0.1` web API against browser-based attacks (DNS rebinding, CSRF, clickjacking), cookie leakage on HTTP redirects, path/URL injection, unbounded payloads, and supply-chain scanning.

## 2. Goal

Implement all 8 security controls across backend, frontend, and CI while preserving local UX, zero build step, and 100% test parity.

## 3. Scope

### In Scope
1. **DNS Rebinding, CSRF & Session Token Guard (`core/web.py`, `core/static/api.js`)** `[HIGH]`
   - Add `TrustedHostMiddleware(allowed_hosts=["127.0.0.1", "localhost"])`.
   - Generate a per-launch cryptographic token (`secrets.token_urlsafe(32)`), inject it as `<meta name="toolkit-token">` into `/` HTML, and enforce `X-Toolkit-Token` on all mutating `/api/*` requests plus strict `Origin` allowlisting (`http://127.0.0.1:...` / `http://localhost:...`) on all `/api/*` routes.
2. **Domain-Scoped Cookies, Redirect Guard, `node_id` Allowlist & `.env` Permissions (`core/client.py`, `core/auth.py`)** `[HIGH]`
   - Scope cookies in `httpx.Cookies` to the Amazon root domain and block redirects to non-Amazon/CloudFront hosts via an `httpx` response event hook.
   - Enforce `_NODE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")` in both `core/web.py` and `core/client.py`.
   - Warn on POSIX systems if `.env` has group/world read permissions.
3. **Thumbnail Endpoint & Download Hardening (`core/web.py`, `core/client.py`)** `[MEDIUM]`
   - Restrict `width` to `Literal[384, 1200]`, verify `core_db.get_media_node(node_id)` exists, and enforce `target.resolve().is_relative_to(base_dir.resolve())`.
   - Verify thumbnail `Content-Type` starts with `image/` and enforce a 10 MB maximum download cap.
4. **Security Headers, CSP & Frontend XSS Hardening (`core/web.py`, `core/static/api.js`, `core/static/shell.js`, `modules/dedup/static/module.js`)** `[MEDIUM]`
   - Add `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`, and `Content-Security-Policy` headers.
   - Escape `'` (`&#39;`) in `escapeHtml()`, remove inline `onerror` attribute in `module.js`, escape all interpolated fields, and validate `modMeta.entry_js.startsWith("/modules/")` before dynamic `import()`.
5. **Disable OpenAPI Docs & Generic 502 Errors (`core/web.py`)** `[MEDIUM]`
   - Set `docs_url=None, redoc_url=None, openapi_url=None` and return generic 502 error messages without exposing raw exception strings.
6. **Bounded Payloads, Catalog Validation & Image Decompression Cap (`core/web.py`, `modules/dedup/router.py`, `core/services.py`, `modules/dedup/detectors/visual.py`)** `[MEDIUM]`
   - Enforce `Field(min_length=1, max_length=1000)` on batch list payloads.
   - Validate submitted `node_ids` exist in `media_nodes` in `RecycleBinService.trash()`.
   - Cap `Image.MAX_IMAGE_PIXELS = 25_000_000` in `visual.py`.
7. **Partial Failure Audit Accuracy, CRLF Cookie Hygiene & `(md5, size)` Exact Grouping (`core/services.py`, `core/auth.py`, `modules/dedup/detectors/_clustering.py`)** `[LOW]`
   - Reject `[\r\n\x00]` in cookie keys/values in `normalize_cookies()`.
   - Inspect upstream batch HTTP status codes in `RecycleBinService.trash()` and mark `status="partial"` or raise on complete failure.
   - Group exact duplicates by `(md5, size)` for defense-in-depth against MD5 collisions.
8. **CI Security Scanning (`.github/workflows/ci.yml`, `pyproject.toml`)** `[LOW]`
   - Add a `security` job running `bandit -r src/ -ll` and `pip-audit`, and raise minimum bounds on `pillow` and `pyarrow`.

## 4. Safety & Privacy Review

- [x] `SafeAmazonPhotos` remains a composition facade with `delete()` structurally absent.
- [x] `TrustedHostMiddleware` + `X-Toolkit-Token` + `Origin` validation + `CORP: same-origin` block DNS rebinding, CSRF, and cross-origin thumbnail exfiltration.
- [x] Live Amazon session cookies are domain-scoped and protected from third-party redirect leakage.

## 5. Acceptance Criteria

- [x] All 8 security controls implemented cleanly.
- [x] Security unit & API tests cover Host header rejection, missing/invalid CSRF token, foreign Origin, security headers, disabled `/docs`, thumbnail validation, CRLF cookie rejection, and `(md5, size)` grouping.
- [x] Full `pytest -v` suite passes and `git status` is clean.
