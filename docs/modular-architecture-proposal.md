# Modular Multi-Utility Architecture Proposal

- **Type**: Proposal
- **Status**: Implemented
- **Date**: 2026-12-26

---

## 1. Context

Currently, `amazon-photos-dedup` is structured as a single-purpose application where shared infrastructure (authentication, `SafeAmazonPhotos` client, SQLite `state.db`, thumbnail caching, Recycle Bin / audit log, FastAPI server, and Vanilla JS UI) is tightly coupled to duplicate detection.

The project is evolving into an **Amazon Photos Multi-Utility Suite** where duplicate removal (`dedup`) is **Module #1**, and future utilities (e.g., Large Files / Storage Analyzer, Blur / Screenshot Cleaner, Unorganized / Album Organizer, EXIF Date Fixer) can be added as self-contained plugins without modifying core infrastructure.

## 2. Goal

Refactor the backend, CLI, SQLite layer, and frontend into a **Core Platform + Pluggable Modules** architecture so that:
1. Adding a new utility module requires only creating a self-contained folder under `modules/<module_id>/` and registering it — zero edits to the core web server, sidebar, or safety layer.
2. All modules share one local catalog (`media_nodes`), one thumbnail cache (`thumbnails/` + `thumbnails_hd/`), and one centralized, non-negotiable Recycle Bin + Audit Log pipeline (`ap.trash()` / `ap.restore()`).
3. Existing functionality (`dedup` exact/visual/video detection, Grid + Review Queue UI, HD Comparator, keyboard shortcuts, PT/EN, Light/Dark) is preserved with 100% parity and zero build step.

---

## 3. Naming Decision (Important Technical Constraint)

Because this project depends on the upstream PyPI library `amazon-photos==0.0.97` (whose import namespace is `import amazon_photos`), naming our own `pyproject.toml` distribution `amazon-photos` or our `src/` folder `amazon_photos/` would cause:
- a `pip` dependency resolution collision (`amazon-photos` depending on `amazon-photos==0.0.97`), and
- Python import shadowing (`from amazon_photos import AmazonPhotos` would fail).

**Recommended Resolution:**
- **Repository & Root Folder:** `amazon-photos`
- **Primary CLI Command:** `amazon-photos` *(verified: upstream `amazon-photos==0.0.97` installs no CLI script, so there is zero conflict)*, keeping `amazon-dedup` as a backwards-compatible alias.
- **Python Package & Distribution Name:** `amazon-photos-toolkit` (`src/amazon_photos_toolkit/`) — avoids all pip and import collisions while keeping the user-facing CLI and repo named `amazon-photos`.

*(Please confirm if `amazon-photos-toolkit` for the Python package + `amazon-photos` for the CLI works for you, or if you prefer another Python import name such as `ap_toolkit` or `amazon_photos_suite`.)*

---

## 4. Scope

### In Scope
- Create `core/` platform package: `auth.py`, `client.py`, `db.py`, `catalog.py`, `context.py`, `registry.py`, `web.py`, and `core/static/` App Shell.
- Define the `BaseModule` protocol/ABC (`id`, `name`, `description`, `icon`, `order`, `init_db`, `get_router`, `get_static_dir`, `get_cli`, `get_summary`).
- Migrate duplicate detection into `modules/dedup/` (Module #1) with its own `store.py`, `detectors/`, `scanner.py`, `router.py`, `cli.py`, and `static/module.js`.
- Build a zero-build-step **Frontend App Shell** using native ES Modules (`<script type="module">`) with:
  - Dynamic sidebar populated from `GET /api/core/modules`
  - Overview Dashboard (`#/dashboard`) displaying KPI summary cards from all registered modules
  - Clean `mount(container, ctx)` / `unmount()` lifecycle so module-specific keyboard shortcuts never leak across views
  - Shared Theme (Light/Dark), Language (PT/EN), Toast, Double-Confirmation Recycle Bin Modal (`SIM`), and History / Restore Modal
- Update CLI entry points (`amazon-photos` + `amazon-dedup` alias) and tests (`pytest -v`).

### Out of Scope
- Implementing Module #2 (e.g. Storage Analyzer or Blur Cleaner) — will be proposed in its own `docs/` spec after this modular foundation lands.
- Introducing any frontend build toolchain (Node, npm, Vite, React, Angular).
- Changing the Recycle-Bin-only safety model.

---

## 5. Architecture, API & Data-Model Impact

### 5.1 Proposed Directory Layout

```text
src/amazon_photos_toolkit/
├── __init__.py
├── cli.py                          # Root CLI: sync, serve, status, trash, restore + mounted module CLIs
├── core/
│   ├── __init__.py
│   ├── auth.py                     # .env cookie loading, hyphen normalization, Copy as cURL
│   ├── client.py                   # SafeAmazonPhotos (HTTP/1.1, Python 3.13, trash/restore, thumbs)
│   ├── db.py                       # Shared SQLite (media_nodes, audit_log, meta) + WAL connection factory
│   ├── catalog.py                  # Shared incremental catalog sync & legacy catalog.parquet migration
│   ├── context.py                  # AppContext (DI container: paths, core_db, client_factory, registry)
│   ├── registry.py                 # BaseModule contract & ModuleRegistry
│   ├── web.py                      # FastAPI App Shell (core routes + dynamic module mounting)
│   └── static/
│       ├── index.html              # App Shell layout (Sidebar + Topbar + <main id="module-root">)
│       ├── shell.css               # Shared theme variables & base component styles
│       ├── shell.js                # Hash router (#/dashboard, #/<module_id>), i18n, shared modals
│       └── api.js                  # Shared fetch helper, escapeHtml, formatSize, openTrashModal
└── modules/
    ├── __init__.py                 # Default built-in module registration (DedupModule)
    └── dedup/                      # Module #1: Duplicate Photo & Video Finder
        ├── __init__.py             # DedupModule(BaseModule)
        ├── store.py                # Module tables: duplicate_groups, ignored_pairs, selections
        ├── detectors/              # exact.py, visual.py, videos.py
        ├── scanner.py              # Dedup detection pipeline using core media_nodes
        ├── router.py               # APIRouter mounted at /api/modules/dedup
        ├── cli.py                  # Typer sub-app (`amazon-photos dedup scan ...`)
        └── static/
            ├── module.js           # Exports { id, mount(container, ctx), unmount() }
            └── module.css          # Dedup-specific styles (comparator, cards, queue bar)
```

### 5.2 Backend Module Contract (`BaseModule`)

```python
class BaseModule(ABC):
    id: str              # e.g. "dedup"
    name: str            # e.g. "Duplicates"
    name_pt: str         # e.g. "Duplicados"
    description: str
    description_pt: str
    icon: str            # e.g. "◈"
    order: int = 100

    def init_db(self, db: CoreStore) -> None: ...
    def get_router(self, ctx: AppContext) -> APIRouter: ...
    def get_static_dir(self) -> Path | None: ...
    def get_cli(self) -> typer.Typer | None: ...
    def get_summary(self, ctx: AppContext) -> dict[str, Any]: ...
```

### 5.3 REST API Boundaries

**Core Platform Routes (`/api/core/*`):**
- `GET /api/core/modules` — registered modules metadata + dashboard summary cards
- `GET /api/core/stats` — catalog-wide media counts (`total_photos`, `total_videos`, `last_sync_at`, `audit_runs`)
- `GET /api/core/thumb/{node_id}?width=384|1200` — shared on-demand HD thumbnail endpoint with `384px` offline fallback
- `POST /api/core/trash` — centralized Recycle Bin action (accepts explicit `node_ids` + `confirm: "SIM"` + `dry_run`, records `audit_log` with `module_id`)
- `GET /api/core/audit` — unified Recycle Bin history across all modules
- `POST /api/core/restore/{run_id}` — centralized restore via `ap.restore()`

**Dedup Module Routes (`/api/modules/dedup/*`):**
- `GET /api/modules/dedup/stats`
- `GET /api/modules/dedup/groups?tier=&status=&sort=&q=`
- `POST /api/modules/dedup/selections`
- `POST /api/modules/dedup/selections/bulk`
- `POST /api/modules/dedup/groups/{group_id}/ignore`
- `DELETE /api/modules/dedup/groups/{group_id}/ignore`
- `GET /api/modules/dedup/export`

*(Backwards-compatible route aliases for `/api/stats`, `/api/groups`, `/api/thumb/{node_id}`, `/api/trash`, `/api/audit`, `/api/restore/{run_id}` can optionally be kept or migrated cleanly alongside tests.)*

### 5.4 SQLite Data Model (`state.db`)
- **Core tables (`core/db.py`):**
  - `media_nodes` (unchanged schema — shared by all modules)
  - `audit_log` (adds optional `module_id TEXT NOT NULL DEFAULT 'dedup'` column via safe idempotent `ALTER TABLE` check so existing `state.db` files migrate seamlessly)
  - `meta` (shared key/value metadata)
- **Dedup module tables (`modules/dedup/store.py`):**
  - Keeps existing table names `duplicate_groups`, `ignored_pairs`, `selections` for 100% backwards compatibility with existing `state.db` files. Future modules will prefix their own tables with `<module_id>_*`.

### 5.5 CLI Structure
- Root commands (`amazon-photos`):
  - `amazon-photos sync [--refresh] [--include-videos]` — shared catalog sync
  - `amazon-photos serve [--port 8765] [--no-browser]` — launches the modular multi-utility web UI
  - `amazon-photos status` — shows catalog overview + summary of all registered modules + audit runs
  - `amazon-photos restore <run_id> [--dry-run]` — restores any batch from any module
  - `amazon-photos dedup scan|trash|status` — dedup module sub-commands
- Convenience top-level shortcuts / alias:
  - Keep `amazon-dedup` entry point working (`scan`, `serve`, `trash`, `restore`, `status`) so existing docs/workflows don't break.

### 5.6 Frontend App Shell & Module Lifecycle
- `core/static/index.html` loads `/static/shell.js` as `<script type="module">`.
- `shell.js` fetches `GET /api/core/modules`, renders the sidebar navigation + `#/dashboard` overview, and dynamically imports `/modules/${mod.id}/static/module.js` when navigating to `#/${mod.id}`.
- Before switching routes, `shell.js` calls `activeModule.unmount()` to cleanly detach `keydown` / `mousemove` / `mouseup` listeners, then calls `nextModule.mount(rootEl, ctx)`.
- `ctx` provides shared utilities to every module: `{ api, t, lang, showToast, openTrashModal(nodeIds, summaryText, onSuccess), openHistoryModal, refreshShell }`.

---

## 6. Safety & Privacy Review

- [x] Does **not** introduce any permanent deletion (`ap.delete()` remains strictly forbidden and enforced statically across the entire `src/` tree).
- [x] Centralizes `trash` and `restore` in `core/web.py` + `core/client.py`, guaranteeing every future module automatically enforces `SIM` confirmation, `--dry-run`, and `audit_log` persistence.
- [x] Local server remains bound strictly to `127.0.0.1` with `node_id` path-traversal sanitization in `/api/core/thumb/{node_id}`.
- [x] Preserves all 3 `SafeAmazonPhotos` workarounds (`get_folders() -> []`, `http2=False` + `max_connections=8`, hyphenated cookie normalization).
- [x] No credentials or personal media metadata are logged or written to tracked files.

---

## 7. Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Package name collision with upstream `amazon-photos==0.0.97` | High | Use `amazon-photos-toolkit` for Python package/import while exposing `amazon-photos` CLI binary. |
| Keyboard listener leaks when switching modules in SPA | Medium | Enforce `AbortController` / `unmount()` cleanup in `shell.js` before mounting another module. |
| Breaking existing `state.db` files | Medium | Preserve existing table names (`media_nodes`, `duplicate_groups`, `ignored_pairs`, `selections`, `audit_log`) and run idempotent column checks. |
| Relative CSS/JS path issues when mounting module static files | Low | Mount core assets at `/static/` and each module's assets at `/modules/{id}/static/` consistently. |

---

## 8. Acceptance Criteria

- [ ] `core/` contains zero dedup-specific imports or SQL queries.
- [ ] `modules/dedup/` is a self-contained vertical slice registered via `ModuleRegistry`.
- [ ] A dummy/test module can be registered in `pytest` and automatically exposes its `/api/modules/<id>/...` routes and appears in `GET /api/core/modules` without modifying `core/web.py`.
- [ ] Frontend App Shell renders `#/dashboard` and `#/dedup` using native ES Modules with working Grid mode, Queue mode, HD Comparator, keyboard shortcuts, theme toggle, PT/EN toggle, Trash modal (`SIM`), and History/Restore modal.
- [ ] `amazon-photos --help` and `amazon-dedup --help` both work after `pip install -e ".[dev]"`.
- [ ] Full `pytest -v` suite passes, including static no-permanent-delete test across `src/`.
- [ ] `README.md`, `CHANGELOG.md`, `AGENTS.md`, and `.github/copilot-instructions.md` are updated to reflect the modular architecture.
