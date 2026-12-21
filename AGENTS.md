# Agent Instructions — Amazon Photos Dedup

Follow the repository development standards, architecture patterns, Feature Documentation First workflow, and safety rules defined in [`.github/copilot-instructions.md`](.github/copilot-instructions.md).

## Non-Negotiable Safety Rule

- **NEVER** call `ap.delete()` or introduce permanent media deletion anywhere in `src/`.
- **ONLY** use `ap.trash(node_ids)` (Recycle Bin) and `ap.restore(node_ids)`, always with explicit `SIM` confirmation, `--dry-run` support, and `audit_log` persistence.
- Never commit `.env`, `state.db*`, `catalog.*`, `thumbnails/`, or any personal data.

## Feature Documentation First

Before implementing any new feature, meaningful refactor, or change with functional impact, create or update a Markdown document in `docs/` (`-proposal.md`, `-spec.md`, `-implementation.md`, or `-bugfix.md`) based on [`docs/feature-documentation-template.md`](docs/feature-documentation-template.md) and wait for human review.

## Mandatory Pre-Completion Verification (CI Parity)

Before completing any task that modifies `src/`, `tests/`, or `pyproject.toml`, run the full CI verification suite enforced by [`.github/workflows/ci.yml`](.github/workflows/ci.yml):

```bash
# Run full unit, API, and static safety test suite
pytest -v

# Verify working tree has no untracked personal data or secrets
git status
```

Do not consider a task complete if `pytest -v` fails or if `test_safety_no_permanent_delete_in_package` does not pass.
