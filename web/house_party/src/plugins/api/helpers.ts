import api from ".";
import type {
  ItemMapping,
  MediaItemType,
  Player,
  PlayerQueue,
  ProviderInstance,
} from "./interfaces";

/** The queue a player plays, or undefined while it plays something else. */
export function resolvePlayerQueue(player?: Player): PlayerQueue | undefined {
  if (!player) return undefined;
  if (player.active_source) return api.queues[player.active_source];
  const ownQueue = api.queues[player.player_id];
  return ownQueue?.active ? ownQueue : undefined;
}

/**
 * The name of a music source. The accounts of a streaming service all offer the
 * same music, so those go by the name of the service.
 */
export function providerServiceName(provider: ProviderInstance): string {
  if (!provider.is_streaming_provider) return provider.name;
  return api.providerManifests[provider.domain]?.name || provider.name;
}

/** The provider whose icon marks an item, or "library" for one in the library. */
export function getItemIconDomain(item: MediaItemType | ItemMapping): string {
  if (!("provider_mappings" in item)) return item.provider;
  const mappings = item.provider_mappings ?? [];
  if (item.favorite || mappings.some((mapping) => mapping.in_library)) {
    return "library";
  }
  return mappings[0]?.provider_domain ?? item.provider;
}
