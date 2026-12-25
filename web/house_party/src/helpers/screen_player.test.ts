import { describe, expect, it } from "vitest";
import { findPlayer, followGroup } from "@/helpers/screen_player";
import type { Player } from "@/plugins/api/interfaces";

function playersOf(...players: Partial<Player>[]): Record<string, Player> {
  return Object.fromEntries(
    players.map((player) => [
      player.player_id,
      { synced_to: null, active_group: null, ...player } as Player,
    ]),
  );
}

describe("findPlayer", () => {
  const players = playersOf(
    { player_id: "a1", name: "Kitchen" },
    { player_id: "b2", name: "Living Room" },
    { player_id: "c3", name: "a1" },
  );

  it("takes an id before a name", () => {
    expect(findPlayer(players, "a1")?.player_id).toBe("a1");
  });

  it("takes a name in any case", () => {
    expect(findPlayer(players, " living room ")?.player_id).toBe("b2");
  });

  it("finds nothing by another name", () => {
    expect(findPlayer(players, "Attic")).toBeUndefined();
    expect(findPlayer(players, "constructor")).toBeUndefined();
  });
});

describe("followGroup", () => {
  it("keeps a player that is alone", () => {
    const players = playersOf({ player_id: "a" });
    expect(followGroup(players, players.a).player_id).toBe("a");
  });

  it("goes to the leader of synced players", () => {
    const players = playersOf(
      { player_id: "a", synced_to: "b" },
      { player_id: "b" },
    );
    expect(followGroup(players, players.a).player_id).toBe("b");
  });

  it("goes to the group, also by way of the leader", () => {
    const players = playersOf(
      { player_id: "a", synced_to: "b" },
      { player_id: "b", active_group: "group" },
      { player_id: "group" },
    );
    expect(followGroup(players, players.a).player_id).toBe("group");
    expect(followGroup(players, players.b).player_id).toBe("group");
  });

  it("stays with the player when the group is out of reach", () => {
    const players = playersOf({ player_id: "a", active_group: "hidden" });
    expect(followGroup(players, players.a).player_id).toBe("a");
  });

  it("ends when players point at each other", () => {
    const players = playersOf(
      { player_id: "a", synced_to: "b" },
      { player_id: "b", synced_to: "a" },
    );
    expect(["a", "b"]).toContain(followGroup(players, players.a).player_id);
  });
});
