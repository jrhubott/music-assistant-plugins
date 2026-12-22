# Light Controller

Drives lights from the music that [Music Assistant](https://music-assistant.io) plays. One zone can
mix several kinds of output, and new protocols plug in as drivers.

**Status:** early development. The plugin works in Music Assistant, with its setup screens and
settings, but has only been tested against simulated devices, not real lights.

## Use

Each instance of the plugin is a zone: one light player that can be grouped with speakers. Its setup
screens name the zone and add, change and remove any mix of outputs. Add the plugin again for
another zone.

- Hue Bridge: pair by pressing its button, then choose an entertainment area. A bridge that is
  paired already can be used by other zones without pairing again. A zone can use one area per
  bridge.
- Hue lamps on ZHA: choose the lamps.
- E1.31: a light, or a row of the same lights or pixels, with its universe and address. A row that
  does not fit goes on in the next universe. Lights that go to the same receiver can share a
  universe.

The settings of an instance choose the light show, the brightness and the delay of each output.
They apply while the music plays.

## Design

```text
AUDIO   AudioSource -> timed queue -> AnalysisStage[] -> MusicState
LIGHTS  MusicState -> Effect -> FrameStage[] -> OutputDriver[] (ColorEncoder -> Transport)
```

- `light_controller/engine/` holds all of the above. It never imports Music Assistant or
  Sendspin; `tests/test_boundaries.py` enforces that.
- `light_controller/drivers/` holds the protocols. They know the engine, but not Music Assistant.
- `light_controller/adapters/` is the only code that touches Music Assistant and Sendspin. `SendspinSource` joins as a
  light player and reports the music; `SongLookup` finds the stored analysis of the whole song,
  and `TrackFollower` tells which track plays and which one takes over. `ZhaNetwork` finds the Hue
  lamps of ZHA in Home Assistant.
- `light_controller/outputs/` connects the drivers to the setup screens. An `OutputKind` asks for the
  settings of its protocol, stores them and makes the driver; `setup_flow.py` and `provider.py` only
  know that interface.
- `options.py` holds the settings that can change while music plays, `strings.json` all texts.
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
| A protocol or device | `OutputDriver` | `drivers/` |
| Its setup screens | `OutputKind`, then list it in `OUTPUT_KINDS` | `outputs/` |

## Outputs

| Driver | Lights | Notes |
|---|---|---|
| `E131Driver` | DMX fixtures and LED controllers on E1.31 (sACN) | Any number of universes, by multicast or to one host. A `Fixture` sets its address, channel order and fixed channels. |
| `HueBridgeDriver` | An entertainment area of a Hue bridge | Uses the encrypted stream of the bridge. |
| `HueZigbeeDriver` | Hue lamps on ZHA, without a bridge | Needs ZHA to run on Ziggurat. Other brands do not support this stream. |

A Hue bridge and a Zigbee network each take one stream at a time. The newest one wins, and the one
before gets its turn again when that ends (`SharedLine`). This only works between the drivers here:
do not run the Hue plugin of Music Assistant on the same bridge or network at the same time.

On closing, the Hue drivers give the lights back as they were. The E1.31 driver turns its lights
off and announces the end of its stream, so a console with a lower priority can take over.

## Light shows

`create_effect(name)` makes one of the shows in `EFFECTS`. Those in `HUE_SHOWS` come from the Hue
plugin of a Music Assistant fork and look the same:

- `smooth`, `ambient`, `flashing` and `energetic` move the cover colors; `party` uses vivid ones.
- `party_auto` follows the song: it picks looks by section, builds up to drops and adds white hits.
- `chase`, `shockwave`, `color_slam`, `two_tone`, `rhythm_section`, `confetti` and `warm_up` show
  a single look of the party modes.

`loudness` and `frequency` are new: they follow the loudness and the dominant frequency.

The shows hold colors at their own ceiling, and the party modes limit flashes themselves because
they plan white hits ahead. Do not add `GamutLimit` or `FlashLimit` to a zone that runs them: that
would dim the white.

`FlashLimit` reduces rapid flashing per light. It is not a certified photosensitivity safeguard.

## Development

```sh
uv sync
scripts/check.sh  # lint, then types and tests against both supported server versions
```

To try the setup screens, run `.venv/bin/python scripts/demo.py`. It serves Music Assistant with the
plugin on this computer only, with a simulated Hue bridge and an empty temporary library.

`tests/test_effects.py` compares the shows with frames recorded from the Hue plugin. For a full
comparison, run its renderer from a clone of the server fork next to this one:

```sh
.venv/bin/python scripts/compare_with_hue.py ../server --ref fork/stable
```

With `--record` it writes the recorded frames again. After changing a show on purpose, take it out
of `shows()` in `tests/shows.py`: it is no longer meant to look like the plugin.

`.venv` holds the stable server and `.venv-dev` the development one. Their versions are the
`server-stable` and `server-dev` groups in `pyproject.toml`; after raising one, copy the
requirements of its `sendspin` and `hue_entertainment` providers from their `manifest.json`.

## Release

The Home Assistant apps of [ha-apps](https://github.com/jrhubott/ha-apps) include the plugin.
Their build runs `scripts/install.py`, which adds the plugin to the server's own providers and fails
when the server does not suit it. To release a version, tag it here and set `plugin_version` in
`channels.json` there.

## License

Apache 2.0
