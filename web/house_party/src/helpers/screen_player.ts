/** Which player a screen shows when its link names one (`?player=`). */

import type { Player } from "@/plugins/api/interfaces";

type Players = Readonly<Record<string, Player>>;

/** Find a player by its id, or else by its name in any case. */
export function findPlayer(
  players: Players,
  idOrName: string,
): Player | undefined {
  if (Object.hasOwn(players, idOrName)) return players[idOrName];
  const name = normalize(idOrName);
  return Object.values(players).find(
    (player) => normalize(player.name) === name,
  );
}

/**
 * Return the group a player plays in, or the player itself while it is alone.
 *
 * The leader of synced players can be in a group too, so this goes up as far as
 * it can.
 */
export function followGroup(players: Players, player: Player): Player {
  const seen = new Set<string>();
  let current = player;
  while (!seen.has(current.player_id)) {
    seen.add(current.player_id);
    const parentId = current.synced_to ?? current.active_group;
    const parent = parentId ? players[parentId] : undefined;
    if (!parent) break;
    current = parent;
  }
  return current;
}

function normalize(name: string): string {
  return name.trim().toLowerCase();
}
