# AGENTS.md

A light controller for Music Assistant, kept in its own repository so that upstream changes do not
touch it. The README explains the design.

- `light_controller/engine/` may import only the standard library and itself, with relative imports.
  Code that needs Music Assistant or Sendspin belongs in `light_controller/adapters/`.
- Prefer small interfaces and composition. A zone must never check which protocol a driver speaks.
- Every output driver must pass the shared checks in `tests/driver_contract.py`.
- Times are integer microseconds on the clock of the audio source; levels are 0.0 to 1.0.
- Never block the event loop.
- `uv run pytest` and `uv run pre-commit run --all-files` must pass.
