# Light Controller

Drives lights from the music that [Music Assistant](https://music-assistant.io) plays. One zone can
mix several kinds of output, and new protocols plug in as drivers.

**Status:** early development. The engine, the adapters for live music and song data, and the
light shows exist; the Music Assistant provider and the Hue and E1.31 drivers do not yet.

## Design

```text
AUDIO   AudioSource -> timed queue -> AnalysisStage[] -> MusicState
LIGHTS  MusicState -> Effect -> FrameStage[] -> OutputDriver[] (ColorEncoder -> Transport)
```

- `light_controller/engine/` holds all of the above. It never imports Music Assistant or
  Sendspin; `tests/test_boundaries.py` enforces that.
- `light_controller/adapters/` is the only code that touches them. `SendspinSource` joins as a
  light player and reports the music; `SongLookup` finds the stored analysis of the whole song,
  and `TrackFollower` tells which track plays and which one takes over.
- Packages the server ships, such as NumPy, are used at the server's version. This project never
  pins or installs its own.
- A `Zone` joins one source, one effect and any number of outputs. Frames are rendered early enough
  for the slowest output and held back for the faster ones, so all lights change together.

| To add | Implement | In |
|---|---|---|
| A music measurement | `AnalysisStage` and its state class | `engine/audio/stages/` |
| A light show | `Effect`, then name it in `EFFECTS` | `engine/effects/` |
| A look of the party modes | `Look`, then add it to `PartyAutoEffect` or `EFFECTS` | `engine/effects/party/` |
| A correction on every frame | `FrameStage` | `engine/frames/` |
| A protocol or device | `OutputDriver`, then register it in a `DriverRegistry` | `engine/outputs/` |

## Light shows

`create_effect(name)` makes one of the shows in `EFFECTS`. They come from the Hue plugin of a Music
Assistant fork and look the same:

- `smooth`, `ambient`, `flashing` and `energetic` move the cover colors; `party` uses vivid ones.
- `party_auto` follows the song: it picks looks by section, builds up to drops and adds white hits.
- `chase`, `shockwave`, `color_slam`, `two_tone`, `rhythm_section`, `confetti` and `warm_up` show
  a single look of the party modes.

These shows hold colors at their own ceiling, and the party modes limit flashes themselves because
they plan white hits ahead. Do not add `GamutLimit` or `FlashLimit` to a zone that runs them: that
would dim the white.

`FlashLimit` reduces rapid flashing per light. It is not a certified photosensitivity safeguard.

## Development

```sh
uv sync
scripts/check.sh  # lint, then types and tests against both supported server versions
```

`tests/test_effects.py` compares the shows with frames recorded from the Hue plugin. For a full
comparison, run its renderer from a clone of the server fork next to this one:

```sh
.venv/bin/python scripts/compare_with_hue.py ../server --ref fork/stable
```

With `--record` it writes the recorded frames again. After changing a show on purpose, take it out
of `shows()` in `tests/shows.py`: it is no longer meant to look like the plugin.

`.venv` holds the stable server and `.venv-dev` the development one. Their versions are the
`server-stable` and `server-dev` groups in `pyproject.toml`; after raising one, copy the Sendspin
requirements from `music_assistant/providers/sendspin/manifest.json` of that version.

## License

Apache 2.0
