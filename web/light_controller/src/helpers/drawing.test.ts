import { expect, it } from "vitest";
import { glowOf, project, unproject } from "@/helpers/drawing";
import type { Position } from "@/types";

it.each(["plan", "side"] as const)(
  "moves a light in the %s view as far as the pointer",
  (view) => {
    const from: Position = [0.1, 0.2, 0.3];
    const by = unproject(view, [40, -25], 500, 300);
    const to = from.map((part, axis) => part + by[axis]) as Position;
    const [x1, y1] = project(view, from, 500, 300, 0);
    const [x2, y2] = project(view, to, 500, 300, 0);
    expect(x2 - x1).toBeCloseTo(40);
    expect(y2 - y1).toBeCloseTo(-25);
  },
);

it("has the front at the top and the ceiling at the top", () => {
  expect(project("plan", [0, 1, 0], 300, 300, 0)[1]).toBe(30);
  expect(project("side", [0, 0, 1], 300, 300, 0)[1]).toBe(30);
});

it("shows how bright a color is apart from its hue", () => {
  expect(glowOf(0, 0, 0)).toEqual(["rgb(0 0 0)", 0]);
  expect(glowOf(51, 0, 0)).toEqual(["rgb(255 0 0)", 0.2]);
});
