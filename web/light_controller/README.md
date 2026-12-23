# Light Controller page

The page of the Light Controller plugin, where the user places the lights of a zone. In Vue.

```sh
pnpm install
pnpm check  # formatting, types and tests
pnpm build  # writes providers/light_controller/web, which is committed
```

- `src/plugins/api.ts` calls `providers/light_controller/web.py` and listens for its events.
- `src/composables/useEditor.ts` holds the lights, saves every change and can undo it.
- `src/helpers/` has the geometry and the drawing. `RoomView.vue` draws without Vue, because a zone
  can have hundreds of lights that all change color at once.
