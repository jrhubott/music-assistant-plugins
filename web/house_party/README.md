# House Party pages

The guest page and the party screen of the House Party plugin, in Vue.

```sh
pnpm install
pnpm check  # formatting, types and tests
pnpm build  # writes providers/house_party/web, which is committed
```

`src/plugins/` connects to the server: `api/` has the commands and events, `auth.ts` signs in with
the code of the link, and `web_player.ts` plays the party on a phone that listens in.
