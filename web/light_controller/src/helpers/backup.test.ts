import { describe, expect, it } from "vitest";
import { readBackup, writeBackup } from "@/helpers/backup";
import type { Light, Output, Position } from "@/types";

function row(
  outputId: string,
  places: Record<string, Position | null>,
  name = "Den",
): Light[] {
  const output = { id: outputId, kind: "hue_bridge", name } as Output;
  return Object.entries(places).map(([tail, moved], index) => ({
    id: `${outputId}:${index}`,
    index,
    number: index + 1,
    key: `${outputId}/${tail}`,
    name: `Lamp ${tail}`,
    default: [0, 0, 0],
    moved,
    output,
  }));
}

const text = writeBackup("Den", row("x", { a: [0.5, 0, -1], b: null }));

describe("reading an export", () => {
  it("puts back what changed since", () => {
    const now = row("x", { a: null, b: [1, 1, 1] });
    expect(readBackup(text, now)).toEqual({
      changes: new Map([
        ["x/a", [0.5, 0, -1]],
        ["x/b", null],
      ]),
      found: 2,
      missing: 0,
    });
  });

  it("changes nothing when all is the same", () => {
    const now = row("x", { a: [0.5, 0, -1], b: null });
    expect(readBackup(text, now)!.changes.size).toBe(0);
  });

  it("finds the lights of a zone that was set up again", () => {
    const now = row("new", { b: null, a: null, c: null });
    expect(readBackup(text, now)!.changes).toEqual(
      new Map([["new/a", [0.5, 0, -1]]]),
    );
  });

  it("finds a light with another key by its name", () => {
    const now = row("x", { other: null });
    now[0].name = "Lamp a";
    const result = readBackup(text, now)!;
    expect(result.changes).toEqual(new Map([["x/other", [0.5, 0, -1]]]));
    expect(result.missing).toBe(1);
  });

  it("does not guess between outputs that look the same", () => {
    const now = [...row("y", { a: null }), ...row("z", { a: null })];
    expect(readBackup(text, now)).toEqual({
      changes: new Map(),
      found: 0,
      missing: 2,
    });
  });

  it("refuses anything else", () => {
    const lights = row("x", { a: null });
    const wrong = [
      "",
      "{",
      "null",
      "[]",
      "{}",
      text.replace('"version": 1', '"version": 2'),
      text.replace("0.5", "1.5"),
      text.replace("0.5", '"0.5"'),
      text.replace('"outputs"', '"others"'),
    ];
    for (const other of wrong) expect(readBackup(other, lights)).toBeNull();
  });
});
