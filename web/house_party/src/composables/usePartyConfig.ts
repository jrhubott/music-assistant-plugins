/**
 * Shared composable for party configuration.
 * Fetches party/config once and shares reactive state across components,
 * avoiding redundant API calls when multiple components need the same config.
 */

import { ref } from "vue";
import api from "@/plugins/api";
import {
  type EventMessage,
  EventType,
  type PartyConfig,
  type PartyProviderEvent,
} from "@/plugins/api/interfaces";
import { applyScreenOptions } from "@/helpers/screen_options";
import { screenOptions } from "@/plugins/location";
import { store } from "@/plugins/store";

const config = ref<PartyConfig | null>(null);
const loading = ref(false);
const loaded = ref(false);

let fetchPromise: Promise<PartyConfig | null> | null = null;

/**
 * Fetch party config, deduplicating concurrent requests.
 * Returns the cached config if already loaded, unless force is true.
 */
async function fetchConfig(force = false): Promise<PartyConfig | null> {
  if (loaded.value && !force) {
    return config.value;
  }

  // Deduplicate concurrent fetches
  if (fetchPromise && !force) {
    return fetchPromise;
  }

  loading.value = true;
  fetchPromise = (async () => {
    try {
      const result = (await api.sendCommand(
        "house_party/config",
      )) as PartyConfig;
      config.value = applyScreenOptions(result, screenOptions);
      loaded.value = true;
      return config.value;
    } catch {
      config.value = null;
      loaded.value = true;
      return null;
    } finally {
      loading.value = false;
      fetchPromise = null;
    }
  })();

  return fetchPromise;
}

let subscribed = false;

/**
 * Subscribe to PROVIDERS_UPDATED and CORE_STATE_UPDATED so the shared
 * config ref auto-refreshes whenever the party provider is reloaded
 * or remote access is toggled.
 */
function ensureSubscribed() {
  if (subscribed) return;
  subscribed = true;

  api.subscribe(EventType.PROVIDERS_UPDATED, async () => {
    if (store.enabledPlugins.has("house_party")) {
      await fetchConfig(true);
    } else {
      config.value = null;
      loaded.value = true;
    }
  });

  // The party goes on when only its screen changes, so no provider is updated
  api.subscribe(EventType.PROVIDER_EVENT, async (evt: EventMessage) => {
    const data = evt.data as PartyProviderEvent | undefined;
    if (data?.event === "config_updated") await fetchConfig(true);
  });

  // Remote access toggle fires CORE_STATE_UPDATED; refresh config so the
  // join URL switches between local and remote.
  api.subscribe(EventType.CORE_STATE_UPDATED, async () => {
    if (store.enabledPlugins.has("house_party")) {
      await fetchConfig(true);
    }
  });
}

export function usePartyConfig() {
  ensureSubscribed();
  return {
    config,
    loading,
    loaded,
    fetchConfig,
  };
}
