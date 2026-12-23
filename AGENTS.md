# AGENTS.md

Community plugins for Music Assistant, kept in their own repository so that upstream changes do not
touch them. Each is a folder in `providers/`; its README explains it.

## All plugins

- They run on unmodified servers: use nothing that only a fork of the server has without checking
  for it.
- They follow the
  [community catalog rules](https://github.com/music-assistant/.github/blob/main/COMMUNITY_CATALOG_RULES.md).
- Never rename a folder in `providers/` or its `domain`: servers keep the settings under it.
- Every screen, field, option and error needs its text in `strings.json`.
- Never block the event loop.
- A new plugin also needs an entry in `catalog.json`.
- Never move or delete the tag or release of a published version, and never change `scripts/catalog.py`
  to accept what it refuses without the owner's yes: servers run what the catalog names.
- `scripts/catalog.py` uses only the standard library, and keeps official entries as they are.
- The address of the catalog is in the apps. Renaming the repository would break it.
- `LICENSE` is copied into each plugin, because servers install only that folder.
- `scripts/check.sh` must pass. It checks against the stable and the development server.

## ElevenLabs Text-to-speech

- Tests never contact ElevenLabs; `FakeElevenLabs` answers for it.
- `speech_cues` exists only on servers built from the fork.

## House DJ

- The page in `providers/house_dj/web/` is built from `web/house_dj/`. After a change there, run
  `pnpm check` and `pnpm build` in that folder and commit the result.
- The server runs the page in a sandbox: it has no storage and no cookies, and reaches only the
  addresses below its own. `web.py` answers those, as the user who opened the page.
- A command of the page needs the same scope as the command of the API that it calls.
- The texts of the page are in `web/house_dj/src/translations/`, those of the settings in
  `strings.json`.
- `compat.py` holds everything that differs between servers. Blending the voice into the music, and
  `speech_cues`, exist only on servers built from the fork.
- On the development server a queue has an id of its own; on the stable one it is that of its player.
- The takeover from AI Radio runs once, and changes AI Radio only after House DJ has loaded. It never
  changes AI Radio's files.
- Keep the `house_dj_...` keys of `extra_attributes`: queues are stored with them.
- Tests never contact an AI or a voice.

## House Party

- The pages in `providers/house_party/web/` are built from `web/house_party/`. After a change there,
  run `pnpm check` and `pnpm build` in that folder and commit the result.
- The pages use only what an unmodified server offers, and never the code of the app.
- Work out every address from `src/plugins/location.ts`: Home Assistant and proxies serve the pages
  below a path.
- The texts of the pages are in `web/house_party/src/translations/`, those of the settings in
  `strings.json`.
- Migration works on the stored settings. Never log or decrypt the host PIN or the Wi-Fi password.
- Keep the `party_...` keys of `extra_attributes`: queues are stored with them.

## Light Controller

Paths are relative to `providers/light_controller/`, and those of tests to the repository.

- `engine/` may import the standard library, the packages in `SERVER_PACKAGES` of
  `tests/light_controller/test_boundaries.py`, and itself with relative imports.
  Code that needs Music Assistant or Sendspin belongs in `adapters/`.
- `drivers/` may also import the packages in `PROVIDER_PACKAGES`, always at the
  version that the provider of the server asks for.
- Shared packages such as NumPy always come from the server: never pin or require them here. To use
  another one in the engine, add it to `SERVER_PACKAGES`; every supported server must ship it.
- `outputs/` holds one `OutputKind` per protocol. The setup flow and the provider must
  never check which kind an output is.
- Keep the fields of stored output settings loadable: give a new field a default, never rename one.
- `manifest.json` must accept the version of a package that each supported server installs.
- `scripts/install.py` runs in the build of the server images: only use what the server has.
- Prefer small interfaces and composition. A zone must never check which protocol a driver speaks.
- The places in `SIGNALS` are public: consoles are programmed for them. Never move or remove one; add
  new ones at the end, and to the table in the README.
- Give every light a `Light.key` that starts with the `key_prefix` of its output and lasts when others
  come and go: the places the user chose are stored under it. Never change how a key is made.
- An effect gets another list of lights when the user moves them. Take the new places from it, but
  never start the show again.
- The setup flow opens the page. Do not declare it in the manifest: the app would list it in its main
  menu. A link of an action in the settings can not open it, because the app refuses those of
  community plugins to its own address.
- The page in `web/` is built from `web/light_controller/`. After a change there, run `pnpm check` and
  `pnpm build` in that folder and commit the result. Never send it the settings of an output.
- Every driver must pass the shared checks in `tests/light_controller/driver_contract.py`,
  and be tested against a simulated device.
- Tests never contact real lights. ZHA's network settings hold the network key: never log them.
- Times are integer microseconds on the clock of the audio source; levels are 0.0 to 1.0.
- An effect sees the music only through `MusicState`. Use `heard` for every event since the last
  frame and `ahead` for what is still to come.
- The shows in `HUE_SHOWS` must keep looking like the recorded frames, unless a change is meant to be
  seen.
