# Music Assistant plugins

Community plugins for [Music Assistant](https://music-assistant.io).

| Plugin | What it does |
|---|---|
| [Light Controller](providers/light_controller/README.md) | Light shows that follow the music, on any mix of Hue lights and E1.31 (DMX) fixtures. Also sends music data to consoles, Home Assistant and MQTT. |
| [ElevenLabs Text-to-speech](providers/elevenlabs_tts/README.md) | Turns text into speech using the voices of your ElevenLabs account. |
| [House Party](providers/house_party/README.md) | Guests request songs from their phone, and a screen shows the queue, the lyrics and the reactions. |

They are not part of Music Assistant and its team does not support them. Report a problem in the
[issues](https://github.com/jrhubott/music-assistant-plugins/issues) of this repository and name the
plugin.

## Development

```sh
uv sync
scripts/check.sh  # lint, then types and tests against both supported server versions
```

Each plugin is a folder in `providers/`, named after its domain, with its tests in the folder of the
same name in `tests/`. Servers install only the plugin's own folder, so it holds a copy of the
license.

The pages of House Party are built from `web/house_party/` with Node.js and pnpm. The result is
committed in the plugin, so installing it needs neither; see its
[README](web/house_party/README.md).

`.venv` holds the stable server and `.venv-dev` the development one. Their versions are the
`server-stable` and `server-dev` groups in `pyproject.toml`; after raising one, copy the
requirements of its `sendspin` and `hue_entertainment` providers from their `manifest.json`.

## Release

Each plugin has its own version. Publish a GitHub release, not a pre-release, whose tag is the
domain and the version:

| Plugin | Tag |
|---|---|
| Light Controller | `light_controller-v1.2.3` |
| ElevenLabs Text-to-speech | `elevenlabs_tts-v1.2.3` |
| House Party | `house_party-v1.2.3` |

Once a plugin is in the [community catalog](https://github.com/music-assistant/community-catalog),
the catalog finds a new release within the hour and shows its text in the Marketplace as
"What's new".

The Home Assistant apps of [ha-apps](https://github.com/jrhubott/ha-apps) build all plugins in.
Their build runs `scripts/install.py`, which adds them to the server's own providers and fails when
the server does not suit one or already has it. A plain tag such as `v0.2.0` marks a commit for the
apps, and `plugin_version` in `channels.json` there names the tag each app uses. The catalog ignores
these tags, so do not make a GitHub release of them.

## License

Apache 2.0
