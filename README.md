# Music Assistant plugins

Community plugins for [Music Assistant](https://music-assistant.io).

| Plugin | What it does |
|---|---|
| [Light Controller](providers/light_controller/README.md) | Light shows that follow the music, on any mix of Hue lights and E1.31 (DMX) fixtures. Also sends music data to consoles, Home Assistant and MQTT. |
| [ElevenLabs Text-to-speech](providers/elevenlabs_tts/README.md) | Turns text into speech using the voices of your ElevenLabs account. |
| [House DJ](providers/house_dj/README.md) | An AI host talks between the songs of your playlists, or of whatever is playing. |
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

The pages of House DJ, House Party and Light Controller are built from `web/` with Node.js and pnpm.
The result is committed in the plugin, so installing it needs neither; see the READMEs of
[House DJ](web/house_dj/README.md), [House Party](web/house_party/README.md) and
[Light Controller](web/light_controller/README.md).

`.venv` holds the stable server and `.venv-dev` the development one. Their versions are the
`server-stable` and `server-dev` groups in `pyproject.toml`; after raising one, copy the
requirements of its `sendspin` and `hue_entertainment` providers from their `manifest.json`.

## Release

Each plugin has its own version. Publish a GitHub release, not a pre-release, whose tag is the
domain and the version, on a commit of `main`:

| Plugin | Tag |
|---|---|
| Light Controller | `light_controller-v1.2.3` |
| ElevenLabs Text-to-speech | `elevenlabs_tts-v1.2.3` |
| House DJ | `house_dj-v1.2.3` |
| House Party | `house_party-v1.2.3` |

The private catalog below picks it up within minutes and shows its text in the Marketplace as
"What's new". Servers look for updates once a day, or when you refresh the Marketplace. Nobody
has to update the app or restart the server.

Never move the tag of a release or delete a release that is in the catalog: the catalog stops
updating until it is back. To withdraw a bad version, block it in [`catalog.json`](catalog.json) and
release a newer one:

```json
"house_party": {
  "added": "2026-12-22T00:00:00Z",
  "blocked_versions": {"0.5.0": "Loses the queue"}
}
```

A server with that version stops the plugin at its next check. `"status": "blocked"` with a
`"reason"` does the same for every version, and `"withdrawn"` only stops new installs. A version
that crashes while it loads goes back to the one before it by itself, but a first install has none
to go back to.

## Private catalog

A Music Assistant server reads one community catalog. The
[Home Assistant apps](https://github.com/jrhubott/ha-apps) read this one:

```
https://jrhubott.github.io/music-assistant-plugins/v1/{channel}.json
```

It is the [official catalog](https://github.com/music-assistant/community-catalog) with every entry
unchanged, blocked and withdrawn ones included, plus the plugins of this repository.
[`scripts/catalog.py`](scripts/catalog.py) builds it from the official catalog and the releases here,
and [`catalog.yml`](.github/workflows/catalog.yml) publishes it after a release and every 30 minutes.
A version blocked by the official catalog therefore reaches these servers at most about half an hour
later than others.

Nothing is published, and the last published catalog stays in place, when:

- the official catalog can't be fetched, or has a schema or status the script does not know
- the official catalog has a plugin with the same domain as one here
- a release is not on `main`, or a published version changed or is gone
- a plugin would be refused by the server

The workflow then fails and GitHub sends an email. Fix it soon: until then new blocks of the official
catalog don't arrive either. GitHub also stops the schedule after 60 days without activity in this
repository; turn it on again under Actions.

If the official catalog ever accepts one of these plugins, remove it from `catalog.json`. Its
entry then comes from there.

Try a change to the catalog, or a release, without publishing anything:

```sh
python3 scripts/catalog.py site                 # the real releases
python3 scripts/catalog.py site --local CLONE   # the tags of a local clone
```

### Who can change it

The catalog decides which code the servers run. It can be changed by:

- whoever can push to `main` here, publish a release, or run or change its workflows: the owner,
  and any token or app the owner gave write access
- the maintainers of the official catalog, for the plugins they list, as on any server
- GitHub, which runs the workflow and hosts the pages, the releases and the code

A pull request can't: its workflows get no permission to publish, and only `main` can deploy the
pages. The workflow uses only GitHub's own actions, pinned to commits, and the script uses only
Python's standard library. The job that reads the outside catalog has read access and no more; a
separate job publishes the result. Servers check each download against the content hash in the
catalog, so a changed archive is refused.

## Plugins built into an app

An app that does not read the private catalog yet has the plugins built in. Its build runs
`scripts/install.py`, which adds them to the server's own providers and fails when the server does
not suit one or already has it. A plain tag such as `v0.4.0` marks a commit for that, and
`plugin_version` in `channels.json` of ha-apps names it. The catalog ignores these tags, so do not
make a GitHub release of them.

## License

Apache 2.0
