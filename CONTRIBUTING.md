# Contributing to Amazon Photos Dedup

Thank you for your interest in contributing!

## Core Safety Rule

This project **MUST NEVER** call `ap.delete()` or perform permanent deletion of user media.
All removal operations must strictly use `ap.trash(node_ids)` (Recycle Bin) with explicit user confirmation and `--dry-run` support, alongside `ap.restore(node_ids)` for reversibility.

Our test suite enforces this invariant statically in `tests/test_api_and_safety.py`.

## Development Setup

```bash
python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

pip install -e ".[dev]"
pytest -v
```

## Pull Request Guidelines

1. Never commit `.env`, `state.db`, `catalog.parquet`, `thumbnails/`, or any personal data.
2. Add or update unit tests in `tests/` for new features or bug fixes.
3. Ensure `pytest -v` passes completely before opening a PR.
