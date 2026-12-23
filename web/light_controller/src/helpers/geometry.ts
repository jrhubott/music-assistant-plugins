/** Moves and arranges places in the room. */

import type { Position } from "@/types";

export type Axis = 0 | 1 | 2;
export type Arrangement = "circle" | "walls" | "reverse";
export type Line = [Position, Position];

const AXES: Axis[] = [0, 1, 2];
const CIRCLE_RADIUS = 0.6;
const WALL = 0.9;
const SHORTEST_LINE = 0.1;

export const clamp = (value: number, low = -1, high = 1) =>
  Math.max(low, Math.min(high, value));

/** Move places together, no further than the walls let the outermost ones go. */
export function shift(places: Position[], by: Position): Position[] {
  const step = AXES.map((axis) => {
    const values = places.map((place) => place[axis]);
    return clamp(by[axis], -1 - Math.min(...values), 1 - Math.max(...values));
  });
  return places.map(
    (place) => AXES.map((axis) => clamp(place[axis] + step[axis])) as Position,
  );
}

/** Return the middle of places. */
export function center(places: Position[]): Position {
  return AXES.map(
    (axis) =>
      places.reduce((sum, place) => sum + place[axis], 0) / places.length,
  ) as Position;
}

export function distance(a: Position, b: Position): number {
  return Math.hypot(...AXES.map((axis) => a[axis] - b[axis]));
}

/** Spread a number of places evenly from one end of a line to the other. */
export function spread([from, to]: Line, count: number): Position[] {
  return Array.from({ length: count }, (_, index) => {
    const part = count < 2 ? 0 : index / (count - 1);
    return AXES.map(
      (axis) => from[axis] + (to[axis] - from[axis]) * part,
    ) as Position;
  });
}

/** Return a line to start with: from the first place to the last. */
export function lineThrough(places: Position[]): Line {
  const from: Position = [...places[0]];
  const to: Position = [...places[places.length - 1]];
  if (distance(from, to) >= SHORTEST_LINE) return [from, to];
  return [
    [-0.8, from[1], from[2]],
    [0.8, to[1], to[2]],
  ];
}

/** Arrange places, in their order; each keeps its height. */
export function arrange(kind: Arrangement, places: Position[]): Position[] {
  if (kind === "reverse")
    return places.map((place) => [...place]).reverse() as Position[];
  if (kind === "circle") {
    const middle = center(places);
    const radius = CIRCLE_RADIUS;
    return places.map((place, index) => {
      const angle = (index / places.length) * 2 * Math.PI;
      return [
        clamp(middle[0], radius - 1, 1 - radius) + radius * Math.sin(angle),
        clamp(middle[1], radius - 1, 1 - radius) + radius * Math.cos(angle),
        place[2],
      ];
    });
  }
  // clockwise, from the left end of the front wall
  return places.map((place, index) => {
    const at = (index / places.length) * 4;
    const along = (at % 1) * 2 * WALL - WALL;
    const corners: [number, number][] = [
      [along, WALL],
      [WALL, -along],
      [-along, -WALL],
      [-WALL, along],
    ];
    return [...corners[Math.floor(at)], place[2]] as Position;
  });
}
