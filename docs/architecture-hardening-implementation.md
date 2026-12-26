# Architecture & Security Hardening Implementation Plan

- **Type**: Implementation
- **Status**: Implemented
- **Date**: 2026-12-26

---

## 1. Context

An independent architectural and security review of `amazon-photos-toolkit` v0.2.0 identified 9 structural, DRY, 12-Factor, scalability, and maintainability improvements following the v0.2.0 modular refactor. While core safety guardrails and modular boundaries are working, addressing these findings locks down safety at the type/API boundary, eliminates duplicated Trash/Restore logic, improves large-library performance, and cleans up the frontend module structure.

## 2. Goal

Resolve all 9 audit findings across 3 cohesive phases without breaking existing CLI commands, SQLite `state.db` compatibility, or the zero-build-step Vanilla JS frontend:
- **Phase 1 (Critical & High):** Structural safety facade (`SafeAmazonPhotos`), centralized `RecycleBinService`, 12-Factor environment config + `Settings`, and `MediaClient` Protocol DIP.
- **Phase 2 (Medium):** Split `core/utils.py`, SQLite scalability (O(1) `get_group`, `sum_media_bytes`, `to_dict("records")`, WAL once), DRY helpers (`DisjointSet`, `TIER_ORDER`, `_extract_capture_ts`), detector `DetectionResult` + `Literal` presets, structured `logging`, and FastAPI `lifespan`.
- **Phase 3 (Low):** Split `modules/dedup/static/module.js` into `i18n.js`, `comparator.js`, and `module.js`; replace `window.prompt()` in `shell.js` with an accessible Restore modal; fix stale paths in `.github/copilot-instructions.md`.

---

## 3. Scope

### In Scope
1. **Structural Safety Facade (`core/client.py`)** `[CRITICAL]`
   - Isolate upstream `amazon-photos==0.0.97` workarounds in private `_PatchedAmazonPhotos(AmazonPhotos)`.
   - Convert `SafeAmazonPhotos` to a composition-based facade exposing **only** `fetch_catalog`, `download_thumbnails`, `download_single_thumbnail`, `move_to_trash`, `restore_from_trash`, and `_build_async_client`.
   - Define `MediaClient(Protocol)` for typed dependency inversion.
   - Add unit test asserting `not hasattr(SafeAmazonPhotos, "delete")`.
2. **Centralized `RecycleBinService` (`core/services.py`) & Bulk SQLite Bytes Sum (`core/db.py`)** `[HIGH]`
   - Extract `RecycleBinService.trash(...)` and `RecycleBinService.restore(...)` used by `core/web.py`, `cli.py`, and `modules/dedup/cli.py`.
   - Add `CoreStore.sum_media_bytes(node_ids)` replacing N+1 per-node queries.
   - Ensure CLI trash invokes `mod.on_nodes_trashed(ctx, clean_ids)` across all registered modules (eliminating behavioral drift).
3. **12-Factor Configuration (`core/auth.py`, `core/config.py`)** `[HIGH]`
   - Update `load_cookies()` to merge `.env` with `os.environ` (`os.environ` takes precedence, works without a `.env` file when env vars are set).
   - Add `Settings` dataclass (`http_timeout`, `max_connections`, `thumb_max_connections`, `max_retries`) configurable via `AMAZON_PHOTOS_*` env vars.
4. **Typed Dependency Inversion (`core/context.py`, `core/catalog.py`, `modules/dedup/scanner.py`)** `[HIGH]`
   - Type `AppContext.client_factory` as `Callable[[], MediaClient] | None`.
   - Accept optional `client_factory: Callable[[], MediaClient] | None = None` in `sync_catalog()` and `run_dedup_scan()` for clean offline testing without monkeypatching.
5. **CoreStore Decomposition & SQLite Scalability (`core/utils.py`, `core/db.py`, `modules/dedup/store.py`, `modules/dedup/router.py`)** `[MEDIUM]`
   - Move `format_size`, `utc_now_iso`, `make_pair_key`, `safe_int`, `safe_float`, `safe_str` into `core/utils.py` (re-exporting in `core/db.py` where helpful for cleanliness).
   - Run `PRAGMA journal_mode=WAL` once in `_init_core_schema()` instead of on every connection.
   - Replace `df.iterrows()` with `df.to_dict("records")` in `upsert_catalog_df()`.
   - Add `DedupStore.get_group(group_id)` O(1) primary-key lookup for `ignore`, `unignore`, and `keep_only`.
   - Add optional `limit` / `offset` pagination query parameters to `GET /api/modules/dedup/groups`.
6. **DRY Detector & DB Helpers (`modules/dedup/detectors/_clustering.py`, `core/db.py`, `modules/dedup/detectors/__init__.py`)** `[MEDIUM]`
   - Extract `DisjointSet` helper shared by `visual.py` and `videos.py`.
   - Unify `extract_capture_day` / `extract_capture_iso` via `_extract_capture_ts(row, fmt)`.
   - Export single `TIER_ORDER` constant shared by `detectors/__init__.py` and `modules/dedup/router.py`.
   - Share MD5 bucketing helper between `exact.py` and `videos.py`.
7. **Strategy Standardization & Typed Presets (`modules/dedup/detectors/`, `modules/dedup/router.py`)** `[MEDIUM]`
   - Introduce `DetectionResult(groups, feature_updates)` dataclass for consistent detector output.
   - Type `BulkSelectionRequest.preset` as `Literal["safe", "all", "clear", "keep_only"]` with dict-based dispatch.
8. **Structured Logging & FastAPI `lifespan` (`core/web.py`, `core/client.py`)** `[MEDIUM]`
   - Replace bare `except Exception: pass` / silent returns with `logging.getLogger(__name__).warning(...)`.
   - Use FastAPI `lifespan` context manager for module startup hooks while preserving clean initialization under `TestClient`.
9. **Frontend Modularity, Accessible Restore Modal & Docs Sync (`modules/dedup/static/`, `core/static/shell.js`, `.github/copilot-instructions.md`)** `[LOW]`
   - Split `modules/dedup/static/module.js` into `i18n.js`, `comparator.js`, and `module.js` (still zero build step via native ES Modules).
   - Replace `window.prompt()` in `shell.js` with a reusable accessible confirmation modal (`SIM`) matching the Trash modal UX.
   - Update all remaining pre-0.2.0 `amazon_photos_dedup` file references in `.github/copilot-instructions.md`.

### Out of Scope
- Adding an external lockfile tool (`uv.lock` / `pip-tools`) — kept out of scope unless explicitly requested later.
- Implementing Module #2 (e.g., Storage Analyzer).

---

## 4. Architecture, API & Data-Model Impact

- **Core (`src/amazon_photos_toolkit/core/`):**
  - New files: `config.py`, `utils.py`, `services.py`.
  - Refactored: `auth.py`, `client.py`, `context.py`, `db.py`, `catalog.py`, `web.py`, `static/index.html`, `static/shell.js`.
- **Dedup Module (`src/amazon_photos_toolkit/modules/dedup/`):**
  - New files: `detectors/_clustering.py`, `static/i18n.js`, `static/comparator.js`.
  - Refactored: `store.py`, `router.py`, `scanner.py`, `cli.py`, `detectors/__init__.py`, `exact.py`, `visual.py`, `videos.py`, `static/module.js`.
- **SQLite (`state.db`):** No breaking schema changes; 100% compatible with existing `state.db` files.
- **REST API:** All existing endpoints remain backwards-compatible; `GET /api/modules/dedup/groups` adds optional `limit` and `offset` params; invalid `preset` values return Pydantic `422` instead of `400`.
- **Tests (`tests/`):** Expand suite to verify `not hasattr(SafeAmazonPhotos, "delete")`, `os.environ` cookie precedence, `RecycleBinService` hook firing, `CoreStore.sum_media_bytes`, `DedupStore.get_group`, `DisjointSet`, and pagination.

---

## 5. Safety & Privacy Review

- [x] Strengthens the Recycle-Bin-only safety guarantee structurally: `SafeAmazonPhotos` no longer inherits `AmazonPhotos.delete()`.
- [x] Centralizes `SIM` confirmation, `--dry-run`, `audit_log` persistence, and `on_nodes_trashed()` hooks in `RecycleBinService` across both CLI and Web API.
- [x] Keeps FastAPI strictly on `127.0.0.1` with `node_id` path-traversal sanitization.
- [x] Logging never prints raw cookie values or secrets.
- [x] No credentials or personal data written to tracked files.

---

## 6. Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| FastAPI `lifespan` not running in `TestClient` if not used as context manager | Medium | Use `with TestClient(app) as client:` in tests and keep schema init idempotent. |
| Breaking `SafeAmazonPhotos` attribute access in `download_thumbnails` (`self._ap.root`, `self._ap.thumb_url`, `self._ap.client.headers`) | Medium | Explicitly delegate via `self._ap` inside `SafeAmazonPhotos` and verify with unit tests. |
| ES module relative imports (`./i18n.js`, `./comparator.js`) failing under `/modules/dedup/static/` | Low | Serve all 3 files from `/modules/dedup/static/` and verify `200 OK` responses in API tests. |

---

## 7. Acceptance Criteria

- [ ] `SafeAmazonPhotos` uses composition (`_PatchedAmazonPhotos`) and `not hasattr(SafeAmazonPhotos, "delete")` is verified by `pytest`.
- [ ] `RecycleBinService` is the single implementation for trash & restore across `core/web.py`, `cli.py`, and `modules/dedup/cli.py`.
- [ ] `load_cookies()` supports `os.environ` overrides without requiring a `.env` file.
- [ ] `CoreStore.sum_media_bytes()` and `DedupStore.get_group()` eliminate N+1 / full-table lookups.
- [ ] `modules/dedup/static/` is split cleanly into `i18n.js`, `comparator.js`, and `module.js`, and `shell.js` uses zero `window.prompt()` calls.
- [ ] `.github/copilot-instructions.md` contains zero stale `amazon_photos_dedup` paths.
- [ ] Full `pytest -v` suite passes (including `test_safety_no_permanent_delete_in_package`) and `git status` is clean of personal data/secrets.
