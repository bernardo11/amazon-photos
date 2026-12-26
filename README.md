# Amazon Photos Toolkit

![Python 3.11–3.13](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Safety: Recycle Bin Only](https://img.shields.io/badge/safety-recycle%20bin%20only-brightgreen)

Modular, open-source Python CLI and local web **multi-utility suite** for Amazon Photos, backed by a shared incremental **SQLite (`state.db`)** catalog, pluggable utility modules, and a zero-build-step interactive web UI.

- **Module #1 (Included):** **Duplicate Finder (`dedup`)** — detects exact (MD5), visually similar (pHash + Laplacian sharpness), and duplicate videos, with Grid & Review Queue modes and an on-demand HD visual comparator.
- **Module-Ready Platform (`core/` + `modules/`):** Shared catalog sync, shared thumbnail cache, dynamic sidebar + Dashboard, and centralized Recycle Bin + Audit History ready for future utilities.

> **Non-Negotiable Safety Guarantee:** This tool **NEVER** permanently deletes files. It exclusively calls `ap.trash(node_ids)` (moves to the Amazon Photos Recycle Bin) and `ap.restore(node_ids)` (restores from the Recycle Bin), always with explicit `SIM` confirmation, `--dry-run` simulation, and full `audit_log` tracking.

---

## Quick Start (Under 3 Minutes)

### 1. Clone & install in a virtual environment (Python 3.11+)
```bash
git clone https://github.com/bernardo11/amazon-photos.git
cd amazon-photos

python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

pip install -e .
# Or include dev/test dependencies:
pip install -e ".[dev]"
```

### 2. Configure your Amazon Photos session cookies (`.env`)
Copy the example file:
```bash
# Windows (PowerShell):
copy .env.example .env
# macOS / Linux:
cp .env.example .env
```

Sign in to Amazon Photos in your browser (e.g. `https://www.amazon.com/photos`, `.es`, `.co.uk`, `.de`), open **DevTools (`F12`) → Application / Storage → Cookies**, and fill in `.env`:
```env
session-id=...
ubid-main=...    # or regional variant: ubid-acbes, ubid-acbuk, ubid-acbde, etc.
at-main=...      # or regional variant: at-acbes, at-acbuk, at-acbde, etc.
```
> **Privacy:** Never commit or share `.env`. It is already ignored by `.gitignore`.

### 3. Sync catalog & scan for duplicates (read-only)
```bash
amazon-photos dedup scan --include-videos
# (Backwards-compatible alias also works: amazon-dedup scan --include-videos)
```
- Syncs the shared catalog into `state.db`, downloads lightweight `384px` thumbnails into `thumbnails/`, and computes MD5, perceptual hashes (`pHash`), and Laplacian sharpness scores.
- **Makes zero changes** to your Amazon Photos account.

### 4. Launch the modular local web UI
```bash
amazon-photos serve
```
- Starts a local FastAPI server bound **strictly to `127.0.0.1:8765`** and automatically opens your browser.
- Start at the **Dashboard (`#/dashboard`)** and open **Duplicate Finder (`#/dedup`)** from the sidebar to review duplicates in **Grid Mode** or **Review Queue Mode**, inspect details in the **HD Comparator**, and mark false positives as **"Not a duplicate"**.

### 5. Move selected items to the Recycle Bin (or restore anytime)
- **From the Web UI:** Click **Move to Recycle Bin**, optionally run **Simulate (Dry-Run)**, and confirm by typing `SIM`. Revert any batch at any time from **History / Restore**.
- **Or from the CLI:**
  ```bash
  amazon-photos status                 # catalog summary, all modules, and audit history
  amazon-photos dedup trash --dry-run  # preview without touching Amazon Photos
  amazon-photos dedup trash            # move selected items to Recycle Bin (requires 'SIM')
  amazon-photos restore <run_id>       # restore any batch from any module via ap.restore()
  ```

---

## Modular Architecture Overview

```mermaid
flowchart LR
    AP["Amazon Photos Cloud<br/>(SafeAmazonPhotos HTTP/1.1)"] -->|Catalog + 384px/1200px thumbs| CORE["Core Platform<br/>auth · client · catalog · db"]
    CORE --> DB[("SQLite state.db<br/>media_nodes · audit_log · meta<br/>+ module tables")]
    DB --> MODS["Pluggable Modules<br/>modules/dedup · (future modules)"]
    MODS --> WEB["FastAPI App Shell<br/>(127.0.0.1 only)<br/>/api/core/* + /api/modules/*"]
    WEB --> UI["ES-Module App Shell<br/>Dashboard · Sidebar · Module Views"]
    UI -->|"Confirm 'SIM'"| TRASH["Centralized ap.trash() / ap.restore()<br/>(Recycle Bin Only)"]
    TRASH --> AP
```

### Adding a New Module
Each utility lives as a self-contained vertical slice under `src/amazon_photos_toolkit/modules/<module_id>/` implementing `BaseModule`:
- `init_db(core_db)` — creates module tables in shared `state.db`
- `get_router(ctx)` — automatically mounted at `/api/modules/<module_id>`
- `get_static_dir()` — automatically mounted at `/modules/<module_id>/static/` (`module.js` exporting `{ id, mount, unmount }`)
- `get_cli()` — automatically registered as `amazon-photos <module_id> ...`
- `get_summary(ctx)` — automatically displayed on the Dashboard and in `amazon-photos status`

---

## Keyboard Shortcuts (Duplicate Finder)

### Review Queue Mode
| Key | Action |
|---|---|
| `A` | Keep photo **A** and mark remaining items for Recycle Bin |
| `B` | Keep photo **B** and mark remaining items for Recycle Bin |
| `K` | Keep all / mark group as **Not a duplicate** |
| `C` or `Enter` | Open the **HD Visual Comparator** |
| `Z` | **Undo** last selection or ignore action |
| `←` / `→` | Navigate to previous / next group |

### HD Visual Comparator Modal
| Key / Gesture | Action |
|---|---|
| `1` | Side-by-Side mode |
| `2` | Curtain (Before/After) mode |
| `3` / `Space` | Toggle A/B mode |
| `4` | Difference Map mode |
| Mouse Wheel | Synchronized zoom (`1×` – `8×`) |
| Click & Drag | Synchronized pan (or drag curtain divider) |
| `Esc` | Close comparator |

---

## CLI Reference

```bash
# Shared Core Commands
amazon-photos sync [--refresh] [--include-videos/--no-videos] [--offline]
amazon-photos serve [--port 8765] [--no-browser]
amazon-photos status
amazon-photos restore <run_id> [--dry-run]

# Duplicate Finder Module Commands
amazon-photos dedup scan [--refresh] [--phash-threshold 6] [--include-videos] [--offline]
amazon-photos dedup status
amazon-photos dedup trash [--dry-run] [--from-json to_trash.json]

# Backwards-compatible alias
amazon-dedup scan | serve | status | trash | restore
```

---

## Troubleshooting & FAQ

- **`401 Unauthorized` from Amazon Photos:** Your browser session cookies in `.env` have expired. Refresh `session-id`, `ubid-*`, and `at-*` from DevTools.
- **Which cookie names should I use?**
  - `amazon.com`: `session-id`, `ubid-main`, `at-main`
  - `amazon.es`: `session-id`, `ubid-acbes`, `at-acbes`
  - `amazon.co.uk`: `session-id`, `ubid-acbuk`, `at-acbuk`
  - `amazon.de`: `session-id`, `ubid-acbde`, `at-acbde`
- **Where is my data stored?** All files (`state.db`, `thumbnails/`, `thumbnails_hd/`, `catalog.parquet`) stay strictly in your local working directory (or `--data-dir`) and are excluded by `.gitignore`.
- **Can I review offline?** Yes — once synced/scanned, `amazon-photos serve` works completely offline using `state.db` and `thumbnails/`.

---

## Development & Testing

```bash
pip install -e ".[dev]"
pytest -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [CHANGELOG.md](CHANGELOG.md), [AGENTS.md](AGENTS.md), [.github/copilot-instructions.md](.github/copilot-instructions.md), and [docs/modular-architecture-proposal.md](docs/modular-architecture-proposal.md).

---

## Disclaimer & License

This is an **unofficial, community-built** open-source tool and is not affiliated with, endorsed by, or supported by Amazon. Use at your own discretion and always verify your Recycle Bin before emptying it.

Licensed under the **MIT License** — see [LICENSE](LICENSE).
