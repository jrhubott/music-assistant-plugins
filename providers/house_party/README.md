# House Party

Guests scan a QR code and request songs from their phone. A screen in the room shows the queue, the
lyrics and what the guests send. It grew out of the Party plugin of
[Music Assistant](https://music-assistant.io) and brings its own pages, so it does not need any
changes to the app.

**Status:** early development.

## Use

Add House Party under Settings. If Party is set up, the first start copies its settings and then
switches Party off. Party keeps its own settings and can be switched on again.

- **Party screen:** open "House Party screen" in the menu of Music Assistant.
- **TV or tablet:** create a TV link in the settings and open it in the browser on that screen. It
  keeps working until you revoke it. Anyone who has the link can see the screen.
- **Several TVs:** all can use the same link. Add options to its end to make a screen differ from the
  settings, such as `&player=Family%20Room&karaoke=on`:

  | Option | On that screen |
  |---|---|
  | `player=Kitchen` | Shows this player, by its name or id, or its group while it is in one |
  | `karaoke=on` or `off` | Shows the lyrics, or the queue |
  | `lyrics_delay=300` | Delays the lyrics, from -5000 to 5000 milliseconds |
  | `burn_in=on` or `off` | Protects the screen against burn-in, or does not |
  | `title=Kitchen` | Shows this at the top instead of the party name |
  | `codes=off` | Hides the QR codes and the tips |
  | `guests=off` | Hides everything from guests as well: names, shout-outs, reactions, requests, skip votes and the Top DJs |

  Guests always request songs for the player of the party, also on a screen that shows another one.
- **Guests:** switch on guest access. The party screen then shows the QR code, and one for the
  guest Wi-Fi above it when you fill that in. In karaoke mode the two are in opposite corners, and
  the party code takes turns with the Top DJs. Switching guest access off ends the party.
- **Just us:** Just Us Mode takes the QR codes, the party name and the tips off the party screen, for
  when there are no guests. Switch it at the top of the settings, or on the party screen: move the
  mouse or touch the screen, and a button appears at the top. It changes only the screen, so guests
  who joined earlier can still request songs. "Hide the Exit Button in Full Screen" hides this
  button too, for a screen that guests can reach.
- **Hosts:** set a host PIN of at least 6 characters. Whoever enters it on the guest page can control
  the music, remove requests and block devices.

After moving from Party, guests have to scan the new QR code and each TV needs a new link.

When Music Assistant is behind a reverse proxy, guests need `/house_party`, `/ws`, `/imageproxy` and,
to listen in on their phone, `/sendspin`.

The party screen cannot be cast from the app and has no visualizer. Guest access is switched in the
settings, not on the screen.

## Design

- `provider.py` holds the party itself and the `house_party/...` commands.
- `migration.py` takes over from Party, once.
- `links.py` makes the guest link, the TV link and the one-time link of the menu.
- `web.py` serves the pages in `web/`.
- `web/` is built from `web/house_party/` in the repository: never edit it by hand.
