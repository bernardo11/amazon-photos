# Amazon Photos Dedup

![Python 3.11–3.13](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Safety: Recycle Bin Only](https://img.shields.io/badge/safety-recycle%20bin%20only-brightgreen)

Open-source Python CLI and local web application for finding **exact, visually similar, and video duplicates** in Amazon Photos, backed by incremental **SQLite (`state.db`)** caching and an interactive **HD visual review UI**.

> **Non-Negotiable Safety Guarantee:** This tool **NEVER** permanently deletes files. It exclusively calls `ap.trash(node_ids)` (moves to the Amazon Photos Recycle Bin) and `ap.restore(node_ids)` (restores from the Recycle Bin), always with explicit `SIM` confirmation, `--dry-run` simulation, and full `audit_log` tracking.

---

## Quick Start (Under 3 Minutes)

### 1. Clone & install in a virtual environment (Python 3.11+)
```bash
git clone https://github.com/<your-username>/amazon-photos-dedup.git
cd amazon-photos-dedup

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

### 3. Run an incremental scan (read-only)
```bash
amazon-dedup scan --include-videos
```
- Downloads lightweight `384px` thumbnails into `thumbnails/`, computes MD5, perceptual hashes (`pHash`), and Laplacian sharpness scores, and persists everything in `state.db`.
- **Makes zero changes** to your Amazon Photos account.
- Subsequent runs are incremental (reusing cached thumbnails and hashes). Use `--refresh` to re-fetch the cloud catalog.

### 4. Launch the local visual review UI
```bash
amazon-dedup serve
```
- Starts a local FastAPI server bound **strictly to `127.0.0.1:8765`** and automatically opens your browser.
- Review duplicates in **Grid Mode** or **Review Queue Mode**, inspect faces/details in the **HD Comparator**, mark false positives as **"Not a duplicate"**, and select copies to move to the Recycle Bin.

### 5. Move selected copies to the Recycle Bin (or restore anytime)
- **From the Web UI:** Click **Move to Recycle Bin**, optionally run **Simulate (Dry-Run)**, and confirm by typing `SIM`. Revert any batch at any time from **History / Restore**.
- **Or from the CLI:**
  ```bash
  amazon-dedup status                 # catalog summary, pending groups, estimated savings
  amazon-dedup trash --dry-run        # preview without touching Amazon Photos
  amazon-dedup trash                  # move selected items to Recycle Bin (requires 'SIM')
  amazon-dedup restore <run_id>       # restore any previous batch via ap.restore()
  ```

---

## Architecture Overview

```mermaid
flowchart LR
    AP["Amazon Photos Cloud<br/>(SafeAmazonPhotos HTTP/1.1)"] -->|Catalog + 384px/1200px thumbs| SCAN["Incremental Scanner"]
    SCAN --> DB[("SQLite state.db<br/>media_nodes · selections<br/>ignored_pairs · audit_log")]
    DB --> DET["Detectors<br/>Exact MD5 · Visual pHash + Sharpness · Videos"]
    DET --> DB
    DB --> WEB["FastAPI Local Server<br/>(127.0.0.1 only)"]
    WEB --> UI["Browser Review UI<br/>Grid · Queue · HD Comparator"]
    UI -->|"Confirm 'SIM'"| TRASH["ap.trash() / ap.restore()<br/>(Recycle Bin Only)"]
    TRASH --> AP
```

---

## Features

### Multi-Layer Duplicate Detection
- **Exact Duplicates (MD5):** Instant grouping of byte-identical photos.
- **Visual Duplicates (pHash + Sharpness):** Perceptual hashing (`imagehash.phash`) for burst shots, re-compressed messaging copies, and format conversions taken on the same day, paired with **Laplacian variance sharpness scoring** (Pillow/NumPy) to automatically highlight the sharpest photo.
- **Video Duplicates (`--include-videos`):** Matches videos by exact MD5 and by same-day heuristic (duration within ±1.5s and file size within ±5%).

### Incremental SQLite State (`state.db`)
- `media_nodes`: Local catalog + cached `phash` and `sharpness_score` (no redundant recomputation).
- `ignored_pairs`: Groups marked as *"Not a duplicate"* are persisted by deterministic `pair_key` so they never reappear as pending across rescans.
- `selections`: Every checkbox or shortcut decision persists automatically.
- `audit_log`: Records every Recycle Bin batch (`run_id`, timestamp, item count, bytes, `node_ids`) for one-command rollback.
- **Legacy migration:** Automatically imports existing `catalog.parquet` and `thumbnails/` directories on first run.

### Interactive Local Web UI (`amazon-dedup serve`)
- **Two Review Modes:**
  - **Grid Mode:** Organized by confidence tiers (*Exact MD5*, *Identical pHash 0*, *Near 1–4*, *Different 5+*, *Videos*), filterable by status (*Pending / Selected / Ignored*), sortable by **largest space saved**, date, or pHash distance, with filename search.
  - **Review Queue Mode:** Focus on one group at a time with a live progress bar, real-time space savings counter, and full keyboard triage.
- **On-Demand HD Visual Comparator:**
  - **4 modes:** `1` Side by Side, `2` Curtain (Before/After slider), `3` A/B Toggle (`Space`), `4` Difference Map (`mix-blend-mode: difference` with `1×–12×` amplification slider).
  - **Synchronized Zoom & Pan** (mouse wheel + drag) to inspect faces and fine detail across both photos simultaneously.
  - Fetches `1200px` thumbnails on demand (`/api/thumb/{node_id}?width=1200`) with local caching and automatic fallback to `384px` when offline.
- **Comparative Metadata:** *"Sharpest"* badge, file format (`.HEIC`/`.JPG`/`.MP4`), capture time delta (`+0s`, `+1s`), size percentage difference (`-%`), and lower-resolution warnings.
- **Safe Actions & Personalization:** Export `to_trash.json`, double-confirmation Recycle Bin modal (`SIM` + Dry-Run), **History / Restore** panel, **Light/Dark theme**, and **PT/EN language toggle**.

### Built-In `amazon-photos==0.0.97` + Python 3.13 Reliability Workarounds
- Overrides `get_folders()` to prevent `TypeError: 'CancelledError' object is not iterable` on Python 3.13.
- Forces `http2=False` with original cookies and bounded concurrency (`max_connections=8`) to avoid Amazon `401` errors on async requests.
- Supports both hyphenated (`ubid-main` / `at-main`) and regional (`ubid-acb*` / `at-acb*`) cookies for automatic TLD detection, plus a `parse_curl_cookies()` helper for *Copy as cURL* snippets.

---

## Keyboard Shortcuts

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
# Incremental scan (reuses state.db & cached thumbnails)
amazon-dedup scan

# Full cloud refresh including videos and custom pHash threshold
amazon-dedup scan --refresh --phash-threshold 6 --include-videos

# Offline scan using only local state.db / catalog.parquet / thumbnails
amazon-dedup scan --offline --include-videos

# Start local web UI (127.0.0.1 only)
amazon-dedup serve --port 8765
amazon-dedup serve --port 8765 --no-browser

# Show catalog stats, pending groups, estimated savings, and audit history
amazon-dedup status

# Move selected items to Recycle Bin (from state.db or exported JSON)
amazon-dedup trash --dry-run
amazon-dedup trash --from-json to_trash.json --dry-run
amazon-dedup trash

# Restore any previously trashed batch
amazon-dedup restore <run_id> --dry-run
amazon-dedup restore <run_id>
```

---

## Troubleshooting & FAQ

- **`401 Unauthorized` from Amazon Photos:** Your browser session cookies in `.env` have expired. Refresh `session-id`, `ubid-*`, and `at-*` from DevTools.
- **Which cookie names should I use?**
  - `amazon.com`: `session-id`, `ubid-main`, `at-main`
  - `amazon.es`: `session-id`, `ubid-acbes`, `at-acbes`
  - `amazon.co.uk`: `session-id`, `ubid-acbuk`, `at-acbuk`
  - `amazon.de`: `session-id`, `ubid-acbde`, `at-acbde`
- **Where is my data stored?** All files (`state.db`, `thumbnails/`, `thumbnails_hd/`, `catalog.parquet`) stay strictly in your local working directory (or `--data-dir`) and are excluded by `.gitignore`. Nothing is ever uploaded to third-party servers.
- **Can I review duplicates offline?** Yes — once scanned, `amazon-dedup serve` works completely offline using `state.db` and `thumbnails/`.

---

## Development & Testing

```bash
pip install -e ".[dev]"
pytest -v
```

The test suite verifies:
- Cookie normalization (`ubid-main`/`at-main`) and *Copy as cURL* extraction.
- Exact MD5 grouping, visual pHash + Laplacian sharpness detection (with synthetic Pillow images), and video duplicate heuristics.
- SQLite persistence (`media_nodes`, `ignored_pairs`, `selections`, `audit_log`) and legacy `catalog.parquet` migration.
- FastAPI REST endpoints with mocked clients (no live Amazon API calls).
- **Static safety test** asserting that no permanent deletion call (`ap.delete()`) exists anywhere in `src/`.

See [CONTRIBUTING.md](CONTRIBUTING.md), [CHANGELOG.md](CHANGELOG.md), [AGENTS.md](AGENTS.md), and [.github/copilot-instructions.md](.github/copilot-instructions.md) for development standards.

---

## Disclaimer & License

This is an **unofficial, community-built** open-source tool and is not affiliated with, endorsed by, or supported by Amazon. Use at your own discretion and always verify your Recycle Bin before emptying it.

Licensed under the **MIT License** — see [LICENSE](LICENSE).
