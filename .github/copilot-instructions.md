# Amazon Photos Dedup — Development Guide

> **Copilot Instructions** for **Amazon Photos Dedup** — an open-source, safety-first Python CLI and local web application for detecting duplicate photos and videos in Amazon Photos, backed by incremental SQLite storage (`state.db`) and an interactive HD visual review UI.

---

## Project Overview

**Amazon Photos Dedup** helps users find exact (MD5), visual (pHash + Laplacian sharpness), and video duplicates in their Amazon Photos library without risking irreversible data loss.

- **Purpose**: Safe, local-first deduplication with visual verification, keyboard-driven triage, and reversible Recycle Bin operations
- **Architecture**: Modern `src/` Python package with Typer CLI, modular detectors, SQLite state store, and a zero-build-step FastAPI + Vanilla JS local review server
- **Tech Stack**: Python 3.11–3.13 | `amazon-photos==0.0.97` | SQLite (WAL) | Pillow + NumPy + ImageHash | Typer | FastAPI + Uvicorn | Vanilla HTML/CSS/JS | Pytest
- **Core Guarantee**: **NEVER permanently deletes media** — exclusively uses `ap.trash(node_ids)` and `ap.restore(node_ids)` with explicit `SIM` confirmation, `--dry-run`, and `audit_log` tracking

See [README.md](../README.md) for user-facing installation and usage instructions, and [CONTRIBUTING.md](../CONTRIBUTING.md) for contribution rules.

---

## Directory Structure & Module Boundaries

```text
/amazon-photos-dedup
├── .github/
│   ├── copilot-instructions.md     → This development guide
│   └── workflows/ci.yml            → GitHub Actions CI (Python 3.11–3.13 pytest)
├── docs/
│   └── feature-documentation-template.md → Template for Feature Documentation First
├── src/amazon_photos_toolkit/
│   ├── __init__.py                 → Package version
│   ├── cli.py                      → Root CLI (`amazon-photos` + `amazon-dedup` alias)
│   ├── core/
│   │   ├── auth.py                 → .env cookie loading, hyphen normalization, Copy as cURL parser
│   │   ├── client.py               → SafeAmazonPhotos wrapper (Python 3.13 & HTTP/1.1 workarounds)
│   │   ├── db.py                   → Shared SQLite CoreStore (media_nodes, audit_log, meta)
│   │   ├── catalog.py              → Shared incremental catalog sync & legacy parquet migration
│   │   ├── context.py              → AppContext DI container
│   │   ├── registry.py             → BaseModule contract & ModuleRegistry
│   │   ├── web.py                  → FastAPI App Shell (/api/core/* + dynamic module routers)
│   │   └── static/                 → ES-Module App Shell (index.html, shell.css, shell.js, api.js)
│   └── modules/
│       ├── __init__.py             → Default built-in module registration
│       └── dedup/                  → Module #1: Duplicate Finder (store, detectors, scanner, router, cli, static/)
├── tests/                          → Pytest unit, API, and static safety tests
├── pyproject.toml                  → Packaging, dependencies, CLI entry point, pytest config
├── .env.example                    → Session cookie template (never commit .env)
└── README.md
```

| Layer | Responsibility | Key File(s) |
|---|---|---|
| **Auth & Config** | Env + `.env` cookies, `Settings` tunables | `src/amazon_photos_toolkit/core/auth.py`, `core/config.py` |
| **API Client** | Composition facade `SafeAmazonPhotos` (`MediaClient` Protocol) | `src/amazon_photos_toolkit/core/client.py` |
| **Core Persistence** | Shared SQLite `CoreStore` (`media_nodes`, `audit_log`, `meta`) | `src/amazon_photos_toolkit/core/db.py`, `core/utils.py` |
| **Domain Services** | Centralized `RecycleBinService` (`trash` / `restore` + hooks) | `src/amazon_photos_toolkit/core/services.py` |
| **Plugin Registry** | `BaseModule` contract & `ModuleRegistry` | `src/amazon_photos_toolkit/core/registry.py` |
| **Web Server** | Local-only FastAPI App Shell (`127.0.0.1`, `lifespan`) | `src/amazon_photos_toolkit/core/web.py` |
| **Web Shell UI** | Zero-build ES-Module shell (`index.html`, `shell.js`, modals) | `src/amazon_photos_toolkit/core/static/` |
| **Dedup Module** | Exact MD5, pHash + sharpness, videos, router, CLI, ES UI | `src/amazon_photos_toolkit/modules/dedup/` |
| **Root CLI** | `amazon-photos` (`sync`, `serve`, `status`, `restore`, modules) + `amazon-dedup` alias | `src/amazon_photos_toolkit/cli.py` |

---

## Common Tasks

### First-Time Setup
```bash
python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

pip install -e ".[dev]"
```

### Development & Testing
```bash
# Run full test suite (matches CI)
pytest -v

# Check CLI help & subcommands
amazon-dedup --help

# Offline local scan / status check (no Amazon API calls)
amazon-dedup scan --offline
amazon-dedup status

# Launch local review UI (127.0.0.1:8765)
amazon-dedup serve --port 8765 --no-browser

# Safe dry-run checks before any Recycle Bin mutation
amazon-dedup trash --dry-run
amazon-dedup restore <run_id> --dry-run
```

---

## Feature Documentation First

Before implementing any new feature, meaningful refactor, or change with functional impact, the agent must first create a Markdown document in `docs/` for human review.

**Rules:**
- Use `kebab-case` filenames with a suffix matching the work type:
  - `-proposal.md` — new feature proposal or architecture RFC
  - `-spec.md` — detailed technical/UI specification
  - `-implementation.md` — implementation plan for multi-file changes
  - `-bugfix.md` — root-cause analysis and fix plan for non-trivial bugs
- Start from `docs/feature-documentation-template.md` and cover: context, goal, scope, API/data-model impact, safety & privacy review, risks, and acceptance criteria.
- If a relevant document already exists in `docs/`, update it instead of creating a duplicate.
- Wait for human review and approval before writing implementation code.

---

## Pre-Completion Verification (CI Parity)

Before finishing any task that modifies `src/`, `tests/`, or `pyproject.toml`, the agent **must** run the exact checks enforced by `.github/workflows/ci.yml`:

```bash
pytest -v
```

Additionally, verify:
1. `tests/test_api_and_safety.py::test_safety_no_permanent_delete_in_package` passes (no permanent deletion calls anywhere in `src/`).
2. `git status` contains **no** personal data or local artifacts (`.env`, `state.db*`, `catalog.*`, `thumbnails/`, `to_trash.json`, `log.log`).
3. If web UI files (`web/static/*`) were modified, verify `/` and `/api/stats`, `/api/groups` respond cleanly via FastAPI `TestClient` or local smoke test.

---

## Mandatory Safety & Runtime Rules (Non-Negotiable)

### 1. Recycle-Bin-Only Safety Guarantee (CRITICAL)
- **NEVER** call `ap.delete()` or expose permanent deletion anywhere in `src/`.
- **ONLY** use `SafeAmazonPhotos.move_to_trash()` (calls `self.trash()`) and `SafeAmazonPhotos.restore_from_trash()` (calls `self.restore()`).
- Every mutating action (`trash` and `restore`) in both CLI and Web API **must**:
  1. Support `dry_run=True` without calling the Amazon API.
  2. Require explicit confirmation (`confirm == "SIM"`).
  3. Record a complete entry in SQLite `audit_log` (`run_id`, `action`, `node_ids`, `total_bytes`, `timestamp`) so any batch can be reverted.

### 2. Preserve Critical `amazon-photos==0.0.97` Workarounds
Do **not** remove or regress these workarounds in `_PatchedAmazonPhotos` / `SafeAmazonPhotos` (`src/amazon_photos_toolkit/core/client.py`) and `core/auth.py`:
1. **`get_folders() -> []` override**: avoids `TypeError: 'CancelledError' object is not iterable` on Python 3.13.
2. **`process()` override with `http2=False`, original cookies, and `max_connections=8`**: Amazon rejects HTTP/2 async requests with `401`.
3. **Hyphenated cookie normalization**: preserve `ubid-main`/`at-main` while adding `ubid_main`/`at_main` aliases so `determine_tld()` works across `.com` and regional (`.es`, `.co.uk`, etc.) accounts.

### 3. Local-Only Network & Privacy Boundaries
- FastAPI (`amazon-dedup serve`) must bind **strictly to `127.0.0.1`** — never `0.0.0.0`.
- Sanitize `node_id` in `/api/thumb/{node_id}` to prevent path traversal (`/` , `\`, `..`).
- Never log raw cookie values or commit `.env`, `state.db`, `catalog.parquet`, `catalog.csv`, or `thumbnails/`.

---

## Architecture Patterns & SOLID Checklist

### Patterns Used in This Codebase
- **Repository Pattern (`store.py`)**: All SQLite queries live in `DedupStore`; CLI, scanner, and FastAPI routes never execute raw SQL directly.
- **Dependency Injection (`web/server.py`)**: `create_app(data_dir, client_factory=...)` injects the Amazon client factory so tests run 100% offline with mocks without monkeypatching globals.
- **Modular Detectors (`detectors/`)**: Each detection strategy (`exact.py`, `visual.py`, `videos.py`) is a pure, independently testable module operating on normalized node dicts.
- **Idempotent Caching (`store.py` + `scanner.py`)**: `upsert_catalog_df()` preserves previously computed `phash` and `sharpness_score`; `ignored_pairs` uses deterministic `pair_key` (`"|".join(sorted(node_ids))`) so ignored groups stay ignored across rescans.
- **Graceful Offline Fallback (`web/server.py`)**: `/api/thumb/{node_id}?width=1200` caches HD thumbnails on demand and automatically falls back to local `384px` thumbnails when offline or unauthenticated.

### SOLID Checklist
- ✅ **S (Single Responsibility)**: Auth, client transport, SQLite storage, detection algorithms, CLI, and HTTP routes each live in separate modules.
- ✅ **O (Open/Closed)**: Add a new duplicate detector by creating a module in `detectors/` and wiring it into `run_local_detection()` without rewriting existing detectors.
- ✅ **L (Liskov Substitution)**: Any mock client implementing `move_to_trash()`, `restore_from_trash()`, and `download_single_thumbnail()` can substitute `SafeAmazonPhotos`.
- ✅ **I (Interface Segregation)**: Keep detector functions focused on plain dicts/paths rather than coupling them to FastAPI or Typer objects.
- ✅ **D (Dependency Inversion)**: Inject `client_factory` and `data_dir` instead of reading global singletons.

### 12-Factor Alignment (Local CLI / App)
- **Externalized Config (Factor III)**: Credentials live strictly in `.env` (never hardcoded).
- **Explicit Dependencies (Factor II)**: Declared in `pyproject.toml` with optional `[dev]` group.
- **Stdout/Stderr Logging (Factor XI)**: CLI output goes to stdout/stderr; do not write unstructured `.log` files.
- **Disposability (Factor IX)**: SQLite runs in WAL mode with short context-managed transactions so `Ctrl+C` leaves `state.db` consistent.

---

## Web UI & Accessibility Guidelines (`core/static/` & `modules/*/static/`)

- **Zero Build Step**: Keep `index.html`, `styles.css`, and `app.js` clean, dependency-free Vanilla HTML/CSS/JS — no npm/webpack/framework overhead.
- **Theme & Contrast (WCAG 2.2 AA)**: Every color must use CSS custom properties (`:root` and `[data-theme="light"]`) and maintain readable contrast in both Dark and Light modes.
- **Keyboard & Focus**:
  - Preserve Review Queue shortcuts (`A`, `B`, `K`, `C`/`Enter`, `Z`, `←`/`→`) and Comparator shortcuts (`1`–`4`, `Space`, `Esc`).
  - Always ignore shortcuts when focus is inside `<input>`, `<textarea>`, or `<select>`.
  - Escape all user/filename strings with `escapeHtml()` before injecting into `innerHTML` (prevent XSS from unusual filenames).
- **Bilingual Parity (PT/EN)**: Add any new UI label to both `I18N.pt` and `I18N.en` in `app.js`.
- **Safe Confirmation UX**: Destructive/mutating modals must explain that only `ap.trash()` / `ap.restore()` is called, require typing `SIM`, and keep the confirm button disabled until it matches.

---

## Common Pitfalls & Tips

### ❌ Don't
- Never call `ap.delete()` or `self.delete()` anywhere in the codebase.
- Never re-enable `http2=True` in `SafeAmazonPhotos` or remove `get_folders() -> []`.
- Never bind `uvicorn` to `0.0.0.0`.
- Never overwrite cached `phash` or `sharpness_score` with `NULL` during incremental catalog upserts.
- Never commit `.env`, `state.db`, `catalog.*`, `thumbnails/`, or `to_trash.json`.
- Never render unescaped filenames into `innerHTML`.

### ✅ Do
- Always test detectors with synthetic Pillow images (`tmp_path`) and FastAPI endpoints with `MockAmazonClient` (never hit the live Amazon API in unit tests).
- Keep all CLI commands usable offline when local `state.db` or `catalog.parquet` already exists.
- Update `README.md` and `CHANGELOG.md` when adding user-visible CLI flags or UI features.

---

## Key Files Reference

| File | Purpose |
|---|---|
| [pyproject.toml](../pyproject.toml) | Package metadata, dependencies, `amazon-photos` & `amazon-dedup` entry points |
| [src/amazon_photos_toolkit/core/auth.py](../src/amazon_photos_toolkit/core/auth.py) | 12-Factor env + `.env` cookie loading, hyphen normalization, cURL parser |
| [src/amazon_photos_toolkit/core/client.py](../src/amazon_photos_toolkit/core/client.py) | Composition facade `SafeAmazonPhotos` + `MediaClient` Protocol |
| [src/amazon_photos_toolkit/core/services.py](../src/amazon_photos_toolkit/core/services.py) | Centralized `RecycleBinService` (`trash`/`restore` + audit + hooks) |
| [src/amazon_photos_toolkit/core/db.py](../src/amazon_photos_toolkit/core/db.py) | Shared SQLite `CoreStore` + bulk `sum_media_bytes` + parquet migration |
| [src/amazon_photos_toolkit/core/web.py](../src/amazon_photos_toolkit/core/web.py) | FastAPI App Shell (`/api/core/*` + dynamic module mounting + `lifespan`) |
| [src/amazon_photos_toolkit/modules/dedup/detectors/visual.py](../src/amazon_photos_toolkit/modules/dedup/detectors/visual.py) | pHash clustering + Laplacian sharpness variance |
| [tests/test_api_and_safety.py](../tests/test_api_and_safety.py) | Modular API tests, pluggable module test, structural & static safety tests |
| [.github/workflows/ci.yml](./workflows/ci.yml) | CI test matrix (Python 3.11–3.13) |

---

## Debugging & Troubleshooting

- **`amazon-dedup` command not found**: Activate `.venv` and run `pip install -e ".[dev]"`.
- **401 Unauthorized from Amazon Photos**: Session cookies expired (refresh `.env` from browser DevTools) or `http2=False` was accidentally bypassed.
- **`TypeError: 'CancelledError' object is not iterable` (Python 3.13)**: Ensure `SafeAmazonPhotos` is used instead of raw `AmazonPhotos`.
- **SQLite `database is locked`**: Verify WAL mode is active in `DedupStore._connect()` and no stale `amazon-dedup serve` process is holding the DB.
