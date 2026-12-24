# Light Controller

Drives lights from the music that [Music Assistant](https://music-assistant.io) plays, and shares what
it hears with lighting consoles and Home Assistant. One zone can mix several kinds of output, and new
protocols plug in as drivers.

**Status:** early development. The Hue Bridge output runs on real lights; the others have only been
tested against simulated devices.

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
- Music data over E1.31: for a console or software such as QLC+ that runs its own show. See
  [Music data](#music-data).
- Music data to Home Assistant: a device with sensors for automations.
- Song and light show details on an [MQTT topic](#mqtt-topic), as one JSON message per zone.

The settings of an instance choose the light show, the brightness and the delay of each output.
They apply while the music plays.

## Light positions

Shows such as Chase and Shockwave depend on where the lights are. To see the
lights of a zone in one picture, across its outputs, and to move them, choose **Reconfigure** for the
zone in the settings of Music Assistant, then **Place the lights**. It opens in a new tab and needs a
user who may change settings.

- Drag lights on the view from above, and in the height view to raise or lower them. The 3D view only
  shows the room. Numbers and the arrow keys do the same, and everything can be undone.
- Select several lights to move them together, or to put them on a line, in a circle or along the
  walls. Long rows can be selected by number.
- **Flash** makes the real lights blink. During a show it blinks on top of it. Without music it takes
  only the outputs of those lights for a few seconds, and never from another zone or a Hue app that
  streams to them.
- **Preview** shows what a light show makes of the layout, without music and without the lights.
- **Export** gives the positions as text to copy and keep, and **Import** puts them back from that text
  or from a file with it. It also finds the lights in a zone that was set up again. Music Assistant
  does not let the page of a plugin download files, so the text has to be copied.
- Everything is saved as you go. **Done** closes the page.

| Lights | Until you move them | Reset |
|---|---|---|
| Hue Bridge | Where the Hue app has them, also after you change that. This is read when the zone starts, when music starts and when the page opens. | Reads the bridge again. If it does not answer, nothing changes. |
| Hue lamps on ZHA, E1.31 | On an even row | Back to that row |

Only the lights you moved are stored. They keep their place when a light gets another name, when the
Hue area or a row changes, and after an update of the plugin. Lights that are away keep it too, for
when they return. When lights were added to or taken from a Hue area, the page offers to reload the
zone.

## Design

```text
AUDIO   AudioSource -> timed queue -> AnalysisStage[] -> MusicState
LIGHTS  MusicState -> Effect -> FrameStage[] -> OutputDriver[] (ColorEncoder -> Transport)
DATA    MusicState -> MusicDriver[]
```

- `engine/` holds all of the above. It never imports Music Assistant or
  Sendspin; `tests/light_controller/test_boundaries.py` enforces that.
- `drivers/` holds the protocols. They know the engine, but not Music Assistant.
- `adapters/` is the only code that touches Music Assistant and Sendspin. `SendspinSource` joins as
  a light player and reports the music; `SongLookup` finds the stored analysis of the whole song,
  and `TrackFollower` tells which track plays and which one takes over. `ZhaNetwork` finds the Hue
  lamps of ZHA in Home Assistant, and `HassMqtt` publishes on its MQTT.
- `outputs/` connects the drivers to the setup screens. An `OutputKind` asks for the
  settings of its protocol, stores them and makes the driver; `setup_flow.py` and `provider.py` only
  know that interface.
- `positions.py` reads and writes the places the user gave to lights, apart from the outputs. The
  `Zone` puts them over those of the drivers, so a driver only gives each `Light` a key that lasts.
- `web.py` answers the page of the light positions, which is built from
  [`web/light_controller/`](https://github.com/jrhubott/music-assistant-plugins/tree/main/web/light_controller).
  The page never gets the settings of an output. `engine/preview.py` runs the real effects on made-up
  music for it, and `engine/identify.py` makes lights flash.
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
| A protocol or device with lights | `OutputDriver` | `drivers/` |
| A system that takes the music itself | `MusicDriver` | `drivers/` |
| A value for consoles | `Signal`, at the end of `SIGNALS` | `engine/signals.py` |
| Its setup screens | `OutputKind`, then list it in `OUTPUT_KINDS` | `outputs/` |

## Outputs

| Driver | Lights | Notes |
|---|---|---|
| `E131Driver` | DMX fixtures and LED controllers on E1.31 (sACN) | Any number of universes, by multicast or to one host. A `Fixture` sets its address, channel order and fixed channels. |
| `E131MusicDriver` | None | Sends the [music data](#music-data) as DMX values. |
| `HomeAssistantDriver` | None | Announces a device over MQTT. |
| `MqttInfoDriver` | None | Publishes the song, the settings and what Party Auto found on an [MQTT topic](#mqtt-topic). |
| `HueBridgeDriver` | An entertainment area of a Hue bridge | Uses the encrypted stream of the bridge. |
| `HueZigbeeDriver` | Hue lamps on ZHA, without a bridge | Needs ZHA to run on Ziggurat. Other brands do not support this stream. |

A Hue bridge and a Zigbee network each take one stream at a time. The newest one wins, and the one
before gets its turn again when that ends (`SharedLine`). This only works between the drivers here:
do not run the Hue plugin of Music Assistant on the same bridge or network at the same time.

On closing, the Hue drivers give the lights back as they were. The E1.31 driver turns its lights
off and announces the end of its stream, so a console with a lower priority can take over.

## Music data

These outputs share the music instead of colors. A zone can have them next to lights or on their own.

### E1.31

The values go out 30 times per second while music plays, on 43 channels from the address you choose.
Use a universe that no lights use. Channels keep their place in later versions; new ones are added at
the end.

| Channel | Value | 0 to 255 |
|---|---|---|
| 1 | Playing | 255 while the zone runs |
| 2 | Loudness | Follows every hit |
| 3 | Energy | Loudness over several seconds |
| 4 | Trend | 128 is steady, above it builds, below it fades |
| 5, 6, 7 | Bass, mid, treble | |
| 8 | Hit | Jumps on a sudden sound, then fades |
| 9 | Beat | Jumps to 255 on each beat, then fades |
| 10 | Bar | The same, on the first beat of a bar only |
| 11, 12 | Beat and bar progress | Rises from 0 to 255 |
| 13 | Beat number | 1 for the first beat of the bar, 0 when unknown |
| 14 | Tempo | Beats per minute |
| 15, 16 | Dominant frequency | Its place from 60 Hz to 4 kHz, and its strength |
| 17 | Section | 0 unknown, 50 breakdown, 100 calm, 150 groove, 200 peak |
| 18 | Vocals | 255 while someone sings |
| 19 | Build-up | Rises from 0 to 255 toward a drop |
| 20 | Drop | Jumps to 255 on a drop, then fades for a second |
| 21 to 23 | Primary cover color | Red, green, blue |
| 24 to 26 | Accent cover color | Red, green, blue |
| 27 to 43 | Frequency bands | From low to high |

Channels 17 to 20 need a song that Music Assistant has analyzed; without that they stay at 0. When
the music ends, all channels go to 0 and the stream ends.

### Home Assistant

Needs the Home Assistant plugin, and MQTT in Home Assistant; Music Assistant itself needs no broker
settings. The device appears the first time music plays and has sensors for playing, loudness, tempo,
section, style, vocals, build-up and the two cover colors. They change at most twice per second, and
small changes of loudness and tempo are left out, because Home Assistant stores every change. Beats are
too fast for it: use E1.31 for those.

Removing the output, or the zone, removes the device.

### MQTT topic

Publishes one JSON message per zone, by default to `light_controller/<zone name>/info`. It goes through
the MQTT of Home Assistant too, and has the same needs. Home Assistant makes no sensors from it: use the
output above for those, or both.

The message goes out when something in it changes, at most twice per second, and the broker keeps the
last one. When the music ends, `playing` becomes false and all but `zone` and `settings` becomes null.
Changed settings appear while music plays, or when it next does. Later versions may add fields.

| Field | Value |
|---|---|
| `zone`, `playing` | The name of the zone, and whether it plays |
| `song` | `title`, `artists`, `album`, `duration` in seconds, `genres`, and `started_at`: about when it started, in UTC. After a seek, that moves so that it still gives the position. |
| `next_song` | The same for the next song in the queue, without `started_at` |
| `settings` | What you chose for the zone, also where awesome mode overrides it. `effects` has the choice for each effect of Party Auto. |
| `auto` | What Party Auto runs; null with other light shows. See below. |
| `now` | `show`, the `look` and `phase` of the party modes, the `section` of the song, `vocals`, `building` and `next_drop_at` |

In `auto`:

| Field | Value |
|---|---|
| `style` | `chill`, `groove`, `club` or `rave` |
| `chosen_by` | `song`, `setting`, or `default` for a song that is not analyzed |
| `effects`, `white_amount`, `strobes`, `blackout_beats`, `colors` | What it uses for this song; `colors` is null for all cover colors, and `white_amount` is `off` without white flashes |
| `analyzed` | Whether Music Assistant has analyzed the song. The fields below are only there when it has. |
| `score`, `reasons` | How hard the song hits, and what each measurement added to that. Below -0.75 is chill, from 1.75 club and from 3.5 rave. |
| `tempo`, `loudness`, `energy`, `danceability` | What was measured: beats per minute, LUFS, 1 to 10 and 0 to 1 |
| `sections`, `drops` | The parts of the song and its drops, in seconds from its start |

Removing the output or the zone, or changing the topic, removes the old message from the broker.

## Light shows

`create_effect(name)` makes one of the shows in `EFFECTS`. Those in `HUE_SHOWS` come from the Hue
plugin of a Music Assistant fork and look the same:

- `smooth`, `ambient`, `flashing` and `energetic` move the cover colors; `party` uses vivid ones.
- `party_auto` follows the song: it picks looks by section, builds up to drops and adds white hits.
  The setting "No white flashes" leaves out all of its white hits, flashes and strobes, also in
  awesome mode. It does not change the other shows.
- `chase`, `shockwave`, `color_slam`, `two_tone`, `rhythm_section`, `confetti` and `warm_up` show
  a single look of the party modes.

`loudness` and `frequency` are new: they follow the loudness and the dominant frequency.

The shows hold colors at their own ceiling, and the party modes limit flashes themselves because
they plan white hits ahead. Do not add `GamutLimit` or `FlashLimit` to a zone that runs them: that
would dim the white.

`FlashLimit` reduces rapid flashing per light. It is not a certified photosensitivity safeguard.

## Development

The [README of the repository](../../README.md) tells how to run the checks. The commands below run
from the root of the repository.

To try the setup screens, run `.venv/bin/python scripts/demo.py`. It serves Music Assistant with the
plugin on this computer only, with a simulated Hue bridge and an empty temporary library.

`tests/light_controller/test_effects.py` compares the shows with frames recorded from the Hue
plugin. For a full comparison, run its renderer from a clone of the server fork next to this one:

```sh
.venv/bin/python scripts/compare_with_hue.py ../server --ref fork/stable
```

With `--record` it writes the recorded frames again. After changing a show on purpose, take it out
of `shows()` in `tests/light_controller/shows.py`: it is no longer meant to look like the plugin.

## License

Apache 2.0
