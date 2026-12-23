import { describe, expect, it } from "vitest";
import { arrange, lineThrough, shift, spread } from "@/helpers/geometry";
import type { Position } from "@/types";

describe("shift", () => {
  it("keeps the shape of a group at a wall", () => {
    const places: Position[] = [
      [0.5, 0, 0],
      [0.9, 0.2, 0],
    ];
    const [first, second] = shift(places, [0.5, 0.1, 0]);
    expect(first[0]).toBeCloseTo(0.6);
    expect(second[0]).toBeCloseTo(1);
    expect(first[1]).toBeCloseTo(0.1);
  });
});

describe("lines", () => {
  it("spreads lights evenly between the ends", () => {
    const line: [Position, Position] = [
      [-1, 0, 0],
      [1, 1, 0.5],
    ];
    expect(spread(line, 3)).toEqual([
      [-1, 0, 0],
      [0, 0.5, 0.25],
      [1, 1, 0.5],
    ]);
    expect(spread(line, 1)).toEqual([[-1, 0, 0]]);
  });

  it("starts with a visible line when all lights are in one spot", () => {
    const spot: Position = [0.3, 0.4, 0.5];
    expect(lineThrough([spot, spot])).toEqual([
      [-0.8, 0.4, 0.5],
      [0.8, 0.4, 0.5],
    ]);
  });
});

describe("arrange", () => {
  const corner = Array.from({ length: 60 }, (): Position => [0.9, 0.9, 0.3]);

  it.each(["circle", "walls"] as const)("keeps a %s in the room", (kind) => {
    const places = arrange(kind, corner);
    expect(new Set(places.map(String)).size).toBe(60);
    for (const [x, y, z] of places) {
      expect(Math.max(Math.abs(x), Math.abs(y))).toBeLessThanOrEqual(1);
      expect(z).toBe(0.3);
    }
  });

  it("puts lights on all four walls", () => {
    const places = arrange("walls", corner);
    for (const wall of [-0.9, 0.9])
      for (const axis of [0, 1])
        // a corner counts for both its walls
        expect(
          places.filter((place) => place[axis] === wall).length,
        ).toBeGreaterThanOrEqual(15);
  });

  it("reverses the order", () => {
    const places: Position[] = [
      [0, 0, 0],
      [1, 1, 1],
    ];
    expect(arrange("reverse", places)).toEqual([
      [1, 1, 1],
      [0, 0, 0],
    ]);
  });
});
