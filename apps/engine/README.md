# audit_engine

Pure Python core. No HTTP, no DB. Imported by `api` and `worker`.

Modules:
- `templates/` — template definition → guided Excel (`generator.py`)
- `mapping/` — raw data → canonical template (`detector.py` suggests, `transformer.py` transforms)
- `validation/` — validate data against a template (`validator.py`)
- `tests/` — audit tests (pure functions) + `registry.py`
- `integrity/` — hashing / read-only guarantees
- `engine.py` — `run_audit(...)` orchestration

See `../../docs/ENGINE.md` and `../../docs/AUDIT-TESTS.md`.

```bash
uv sync && uv run pytest -q
```
