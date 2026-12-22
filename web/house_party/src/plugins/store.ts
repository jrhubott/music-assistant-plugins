/** What the screens share: the player of the party and this device. */

import { computed, reactive } from "vue";
import api from "@/plugins/api";
import { resolvePlayerQueue } from "@/plugins/api/helpers";
import {
  ProviderType,
  type Player,
  type PlayerQueue,
  type QueueItem,
} from "@/plugins/api/interfaces";

interface Store {
  activePlayerId?: string;
  readonly activePlayer?: Player;
  readonly activePlayerQueue?: PlayerQueue;
  readonly curQueueItem?: QueueItem;
  readonly enabledPlugins: ReadonlySet<string>;
  readonly isTouchscreen: boolean;
}

export const store: Store = reactive({
  activePlayerId: undefined,
  activePlayer: computed(() =>
    store.activePlayerId ? api.players[store.activePlayerId] : undefined,
  ),
  activePlayerQueue: computed(() => resolvePlayerQueue(store.activePlayer)),
  curQueueItem: computed(() =>
    store.activePlayerQueue?.active
      ? (store.activePlayerQueue.current_item ?? undefined)
      : undefined,
  ),
  enabledPlugins: computed(
    () =>
      new Set(
        Object.values(api.providers)
          .filter(
            (provider) =>
              provider.type === ProviderType.PLUGIN && provider.available,
          )
          .map((provider) => provider.domain),
      ),
  ),
  isTouchscreen: navigator.maxTouchPoints > 0,
});
