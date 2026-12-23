import { beforeEach, describe, expect, it, vi } from "vitest";
import * as editor from "@/composables/useEditor";
import type { LayoutData, Position } from "@/types";

type Stored = Record<string, Position | null>;

const server = {
  stored: {} as Stored,
  requests: [] as [string, Record<string, unknown>][],
  answer: null as (() => Response) | null,
};

function layout(): LayoutData {
  return {
    zone: "Den",
    previews: ["chase"],
    has_other_lights: false,
    outputs: [
      {
        id: "hue",
        kind: "hue_bridge",
        name: "Den",
        positions_from: "Hue",
        is_silent: false,
        lights: ["a", "b", ""].map((key, index) => ({
          index,
          key,
          name: `Light ${index}`,
          default: [index / 2, 0, 0],
          moved: server.stored[key] ?? null,
        })),
      },
    ],
  };
}

vi.stubGlobal("fetch", async (url: string, options: { body: string }) => {
  const command = url.replace("api/", "");
  const args = JSON.parse(options.body) as Record<string, unknown>;
  server.requests.push([command, args]);
  if (server.answer) return server.answer();
  if (command === "move")
    Object.assign(server.stored, args.positions as Stored);
  if (command === "reset")
    for (const key of args.keys as string[]) server.stored[key] = null;
  return Response.json(
    command === "layout" || command === "reset" ? layout() : {},
  );
});

const light = (key: string) =>
  editor.lights.value.find((found) => found.key === key)!;
const saved = () =>
  vi.waitFor(() => expect(editor.saveState.value).toBe("saved"));

function move(key: string, place: Position, group = ""): void {
  editor.commit(editor.changesTo([light(key)], [place]), group);
}

beforeEach(async () => {
  server.answer = null;
  server.stored = {};
  while (editor.canUndo.value) editor.undo();
  await vi.waitFor(() => expect(editor.saveState.value).not.toBe("saving"));
  server.stored = {};
  server.requests = [];
  editor.select([]);
  await editor.load();
});

describe("moving", () => {
  it("saves a move, and undoes and redoes it", async () => {
    move("a", [0.5, 0.5, 0.5]);
    await saved();
    expect(server.stored).toEqual({ a: [0.5, 0.5, 0.5] });
    editor.undo();
    await saved();
    expect(server.stored).toEqual({ a: null });
    expect(editor.placeOf(light("a"))).toEqual([0, 0, 0]);
    editor.redo();
    await saved();
    expect(server.stored.a).toEqual([0.5, 0.5, 0.5]);
  });

  it("undoes a row of key presses at once", async () => {
    move("a", [0.1, 0, 0], "keys");
    move("a", [0.2, 0, 0], "keys");
    move("b", [0.3, 0, 0], "keys");
    editor.undo();
    expect(light("a").moved).toEqual([0.2, 0, 0]);
    editor.undo();
    expect(light("a").moved).toBeNull();
    await saved();
    expect(server.stored).toEqual({ a: null, b: null });
  });

  it("leaves lights alone that cannot be told apart yet", () => {
    expect(editor.changesTo(editor.lights.value, [[0, 0, 0]]).has("")).toBe(
      false,
    );
  });

  it("keeps what was not saved, and saves it later", async () => {
    server.answer = () => Response.json({ code: "failed" }, { status: 500 });
    move("a", [0.5, 0, 0]);
    await vi.waitFor(() => expect(editor.saveState.value).toBe("failed"));
    server.answer = null;
    await editor.load();
    expect(light("a").moved).toEqual([0.5, 0, 0]);
    move("b", [0.6, 0, 0]);
    await saved();
    expect(server.stored).toEqual({ a: [0.5, 0, 0], b: [0.6, 0, 0] });
  });
});

describe("resetting", () => {
  it("can be undone", async () => {
    move("a", [0.5, 0, 0]);
    expect(await editor.reset(editor.lights.value)).toBe(true);
    expect(light("a").moved).toBeNull();
    editor.undo();
    await saved();
    expect(server.stored.a).toEqual([0.5, 0, 0]);
  });

  it("changes nothing when the bridge does not answer", async () => {
    move("a", [0.5, 0, 0]);
    await saved();
    server.answer = () => Response.json({ code: "silent" }, { status: 503 });
    expect(await editor.reset([light("a")])).toBe(false);
    expect(light("a").moved).toEqual([0.5, 0, 0]);
  });
});

it("takes hidden lights out of the selection", () => {
  editor.select(["a", "b"]);
  editor.toggleOutput(editor.outputs.value[0]);
  expect(editor.selectedLights.value).toEqual([]);
  editor.toggleOutput(editor.outputs.value[0]);
  expect(editor.visibleLights.value).toHaveLength(3);
});

describe("finishing", () => {
  it("closes the page once everything is saved", async () => {
    const close = vi.fn(() =>
      expect(server.stored).toEqual({ a: [0.5, 0, 0] }),
    );
    vi.stubGlobal("window", { close });
    move("a", [0.5, 0, 0]);
    expect(await editor.finish()).toBe(true);
    expect(close).toHaveBeenCalledOnce();
  });

  it("stays open while a change is not saved", async () => {
    const close = vi.fn();
    vi.stubGlobal("window", { close });
    server.answer = () => Response.json({ code: "failed" }, { status: 500 });
    move("a", [0.5, 0, 0]);
    expect(await editor.finish()).toBe(false);
    expect(close).not.toHaveBeenCalled();
  });
});
