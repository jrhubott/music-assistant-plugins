# Light Controller

Drives lights from the music that [Music Assistant](https://music-assistant.io) plays. One zone can
mix several kinds of output, and new protocols plug in as drivers.

**Status:** early development. The engine and the adapters for live music and song data
exist; the Music Assistant provider and the Hue and E1.31 drivers do not yet.

## Design

```text
AUDIO   AudioSource -> timed queue -> AnalysisStage[] -> MusicState
LIGHTS  MusicState -> Effect -> FrameStage[] -> OutputDriver[] (ColorEncoder -> Transport)
```

- `light_controller/engine/` holds all of the above. It never imports Music Assistant or
  Sendspin; `tests/test_boundaries.py` enforces that.
- `light_controller/adapters/` is the only code that touches them. `SendspinSource` joins as a
  light player and reports the music; `SongLookup` finds the stored analysis of the whole song.
- Packages the server ships, such as NumPy, are used at the server's version. This project never
  pins or installs its own.
- A `Zone` joins one source, one effect and any number of outputs. Frames are rendered early enough
  for the slowest output and held back for the faster ones, so all lights change together.

| To add | Implement | In |
|---|---|---|
| A music measurement | `AnalysisStage` and its state class | `engine/audio/stages/` |
| A light show | `Effect` | `engine/effects/` |
| A correction on every frame | `FrameStage` | `engine/frames/` |
| A protocol or device | `OutputDriver`, then register it in a `DriverRegistry` | `engine/outputs/` |

`FlashLimit` reduces rapid flashing per light. It is not a certified photosensitivity safeguard.

## Development

```sh
uv sync
scripts/check.sh  # lint, then types and tests against both supported server versions
```

`.venv` holds the stable server and `.venv-dev` the development one. Their versions are the
`server-stable` and `server-dev` groups in `pyproject.toml`; after raising one, copy the Sendspin
requirements from `music_assistant/providers/sendspin/manifest.json` of that version.

## License

Apache 2.0
