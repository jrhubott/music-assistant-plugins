/** What the user may do here, and the player that shows and samples play on. */

import { reloadOn, sendCommand } from "@/plugins/api";
import type { Player, Station } from "@/types";
import { computed, ref } from "vue";

interface Context {
  can_edit: boolean;
  can_pick_dj: boolean;
  players: Player[];
}

export const canEdit = ref(false);
export const canPickDj = ref(false);
export const players = ref<Player[]>([]);
export const activePlayerId = ref("");

export const activePlayer = computed(() => findPlayer(activePlayerId.value));

export async function loadContext(): Promise<void> {
  const context = await sendCommand<Context>("context");
  canEdit.value = context.can_edit;
  canPickDj.value = context.can_pick_dj;
  players.value = context.players;
  if (!activePlayer.value) {
    const first =
      context.players.find((player) => player.playing) ?? context.players[0];
    activePlayerId.value = first?.player_id ?? "";
  }
}
reloadOn("players_updated", loadContext);

function findPlayer(playerId: string | undefined): Player | undefined {
  return players.value.find((player) => player.player_id === playerId);
}

/** The player a show starts on: its own while that is available, else the picked one. */
export function resolveShowPlayerId(
  show: Pick<Station, "default_player_id">,
): string {
  return findPlayer(show.default_player_id)?.player_id ?? activePlayerId.value;
}
