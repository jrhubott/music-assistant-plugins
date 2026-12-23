# House DJ

An AI host talks between your songs, like a DJ on the radio. Give any player a host that talks about
whatever is playing, or turn a playlist into a show. It grew out of the AI Radio plugin of
[Music Assistant](https://music-assistant.io) and brings its own page, so it does not need any
changes to the app.

**Status:** early development.

## Use

House DJ needs a provider that can write text with AI and one that can speak, such as Home Assistant.
Add House DJ under Settings and pick both.

If AI Radio is set up, the first start copies its engines, options, hosts, shows and active DJs, and
then switches AI Radio off. Nothing is asked unless an engine is gone. Shows stay the same entries of
your library, so favorites remain. AI Radio keeps its own files and can be switched on again; House
DJ then leaves it alone.

Open "House DJ" in the menu of Music Assistant:

- **Hosts:** the personality, voice and language of a host, and what it talks about when. "Try it"
  plays a sample on the player picked at the top.
- **Shows:** a playlist with a host.
- **DJs:** pick the host of each player.

The menu of a playlist also has "Play with House DJ". It plays the show of that playlist, and makes
one with your first host if there is none.

Next goes straight to the next song, without the break in between.

The page has to be opened again from the menu after 12 hours, or after 15 minutes without a
connection. Editing hosts and shows takes an administrator.

Blending the voice into the music needs a server that can mix the two. Its settings are hidden on
others, where the host talks between the songs.

## Design

- `provider.py` loads the plugin and holds its commands, `house_dj/...`.
- `migration.py` takes over from AI Radio, once.
- `queue_dj.py` puts breaks into the queues that have a host.
- `rendering.py` writes and speaks a break when it is about to play; `preview.py` does so for a sample.
- `hosts.py`, `storage.py` and `models.py` hold the hosts, their segments and the shows.
- `compat.py` holds what differs between servers.
- `web.py` answers the page in `web/`, which is built from `web/house_dj/` in the repository: never
  edit it by hand.
