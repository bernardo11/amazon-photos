# <Feature / Change Title>

- **Type**: Proposal | Spec | Implementation | Bugfix
- **Status**: Draft | In Review | Approved | Implemented
- **Date**: YYYY-MM-DD

---

## 1. Context

Why is this change needed? Link any related issues, user feedback, or bugs.

## 2. Goal

What concrete outcome should this change achieve?

## 3. Scope

### In Scope
- Item 1
- Item 2

### Out of Scope
- Item 1

## 4. Architecture, API & Data-Model Impact

- **CLI (`cli.py`)**: New commands, flags, or output changes.
- **SQLite (`store.py`)**: Schema changes, new tables/columns, migration path for existing `state.db`.
- **Detectors (`detectors/`)**: Algorithm changes, performance/memory implications.
- **Web API & UI (`web/`)**: New/modified endpoints, keyboard shortcuts, accessibility, PT/EN i18n keys.

## 5. Safety & Privacy Review

- [ ] Does **not** introduce any permanent deletion (`ap.delete()` remains strictly forbidden).
- [ ] Mutating actions require `SIM` confirmation, support `--dry-run`, and record in `audit_log`.
- [ ] Local server remains bound strictly to `127.0.0.1` with path-traversal protection.
- [ ] No credentials or personal media metadata are logged or written to tracked files.

## 6. Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Example risk | Medium | Mitigation strategy |

## 7. Acceptance Criteria

- [ ] Criterion 1
- [ ] Unit/API tests added in `tests/` and `pytest -v` passes
- [ ] Documentation updated (`README.md`, `CHANGELOG.md` if user-facing)
