# AGENTS.md

A light controller for Music Assistant, kept in its own repository so that upstream changes do not
touch it. The README explains the design.

- `light_controller/engine/` may import the standard library, the packages in `SERVER_PACKAGES` of
  `tests/test_boundaries.py`, and itself with relative imports.
  Code that needs Music Assistant or Sendspin belongs in `light_controller/adapters/`.
- `light_controller/drivers/` may also import the packages in `PROVIDER_PACKAGES`, always at the
  version that the provider of the server asks for.
- Shared packages such as NumPy always come from the server: never pin or require them here. To use
  another one in the engine, add it to `SERVER_PACKAGES`; every supported server must ship it.
- `light_controller/outputs/` holds one `OutputKind` per protocol. The setup flow and the provider must
  never check which kind an output is.
- Keep the fields of stored output settings loadable: give a new field a default, never rename one.
- `manifest.json` must accept the version of a package that each supported server installs.
- `scripts/install.py` runs in the build of the server images: only use what the server has.
- Every screen, field, option and error needs its text in `strings.json`.
- Prefer small interfaces and composition. A zone must never check which protocol a driver speaks.
- Every output driver must pass the shared checks in `tests/driver_contract.py`, and be tested
  against a simulated device.
- Tests never contact real lights. ZHA's network settings hold the network key: never log them.
- Times are integer microseconds on the clock of the audio source; levels are 0.0 to 1.0.
- An effect sees the music only through `MusicState`. Use `heard` for every event since the last
  frame and `ahead` for what is still to come.
- The shows in `HUE_SHOWS` must keep looking like the recorded frames, unless a change is meant to be
  seen.
- Never block the event loop.
- `scripts/check.sh` must pass. It checks against the stable and the development server.
