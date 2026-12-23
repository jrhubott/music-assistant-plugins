# House DJ page

The page of the House DJ plugin, in Vue.

```sh
pnpm install
pnpm check  # formatting, types and tests
pnpm build  # writes providers/house_dj/web, which is committed
```

`src/plugins/api.ts` calls `providers/house_dj/web.py` and listens for its events.
`src/helpers/house_dj.ts` turns the hosts and shows into what the editors show, and back.
