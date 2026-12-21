# Changelog

All notable changes to this project will be documented in this file.

## [0.1.0] - 2026-12-21

### Added
- Modern `src/` Python package layout with `pyproject.toml` and `amazon-dedup` Typer CLI (`scan`, `serve`, `trash`, `restore`, `status`).
- `SafeAmazonPhotos` client wrapper preserving Python 3.13 `get_folders()` workaround, HTTP/1.1 (`http2=False`) with bounded concurrency, and hyphenated cookie support (`ubid-main`/`at-main`, `ubid-acb*`/`at-acb*`) plus `Copy as cURL` parsing.
- SQLite incremental store (`state.db`) with `media_nodes`, `duplicate_groups`, `ignored_pairs`, `selections`, `audit_log`, and automatic migration of legacy `catalog.parquet` + `thumbnails/`.
- Duplicate detectors for exact MD5, visual pHash + Laplacian sharpness scoring, and duplicate videos (MD5 + duration/size/day heuristic).
- Local FastAPI review server bound strictly to `127.0.0.1` with Grid & Review Queue modes, keyboard shortcuts, interactive 4-mode HD comparator with synchronized Zoom/Pan, double-confirmation Recycle Bin modal, History/Restore panel, Light/Dark theme, and PT/EN toggle.
- `pytest` unit test suite and GitHub Actions CI workflow (Python 3.11–3.13).
