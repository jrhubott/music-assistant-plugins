/** The lights of the zone: where they are, which are selected, and what changed. */

import { computed, ref, shallowRef } from "vue";
import { showToast } from "@/composables/useToast";
import { lineThrough, spread } from "@/helpers/geometry";
import type { Line } from "@/helpers/geometry";
import {
  CommandError,
  connectionProblem,
  listen,
  sendCommand,
} from "@/plugins/api";
import { $t } from "@/plugins/i18n";
import type { Changes, LayoutData, Light, Output, Position } from "@/types";

const COLORS = [
  "#e08a00",
  "#9a6bff",
  "#12a594",
  "#e5484d",
  "#3e7bfa",
  "#d6409f",
];
const DENSE_FROM = 21;
// Steps with the arrow keys that follow each other this fast are undone together.
const SAME_CHANGE_MS = 700;
const RETRY_MS = 5000;
// Tells the changes of this page from those of others.
const SOURCE = Math.random().toString(36).slice(2);

interface Edit {
  before: Changes;
  after: Changes;
  group: string;
  at: number;
}

const layout = shallowRef<Omit<LayoutData, "outputs"> | null>(null);
export const outputs = shallowRef<Output[]>([]);
export const lights = shallowRef<Light[]>([]);
export const selected = shallowRef<ReadonlySet<string>>(new Set());
export const hiddenOutputs = shallowRef<ReadonlySet<string>>(new Set());
/** The line that the selected lights are spread on, while it can be dragged. */
export const line = shallowRef<Line | null>(null);
/** Places while the user drags; they are not stored yet. */
export const draft = shallowRef<Changes | null>(null);
export const saveState = ref<"saved" | "saving" | "failed">("saved");
/** Counts up when the server has other places than before. */
export const revision = ref(0);
export const isReading = ref(false);
/** While lights are taken over to flash, which can take a second. */
export const isReaching = ref(false);

const past = shallowRef<Edit[]>([]);
const future = shallowRef<Edit[]>([]);
let unsaved: Changes = new Map();
let saving: Promise<void> | null = null;

export const zone = computed(() => layout.value?.zone ?? "");
export const previews = computed(() => layout.value?.previews ?? []);
export const isLoaded = computed(() => layout.value !== null);
export const hasOtherLights = computed(
  () => layout.value?.has_other_lights ?? false,
);
export const canUndo = computed(() => past.value.length > 0);
export const canRedo = computed(() => future.value.length > 0);
export const visibleLights = computed(() =>
  lights.value.filter((light) => !hiddenOutputs.value.has(light.output.id)),
);
export const selectedLights = computed(() =>
  lights.value.filter((light) => selected.value.has(light.id)),
);

export function placeOf(light: Light): Position {
  return draft.value?.get(light.key) ?? light.moved ?? light.default;
}

export function isMoved(light: Light): boolean {
  return light.moved !== null || (draft.value?.has(light.key) ?? false);
}

const canMove = (light: Light) => light.key !== "";
/** The selected lights that can be moved. */
export const movableLights = computed(() =>
  selectedLights.value.filter(canMove),
);

/** Return the changes that put lights on new places. */
export function changesTo(moving: Light[], places: Position[]): Changes {
  const changes: Changes = new Map();
  moving.forEach((light, index) => {
    if (canMove(light)) changes.set(light.key, places[index]);
  });
  return changes;
}

/** Number the lights that share a name, such as the parts of a light strip. */
function withNumbers(names: string[]): string[] {
  const seen = new Map<string, number>();
  return names.map((name) => {
    if (names.indexOf(name) === names.lastIndexOf(name)) return name;
    seen.set(name, (seen.get(name) ?? 0) + 1);
    return `${name} ${seen.get(name)}`;
  });
}

function show(data: LayoutData): void {
  const { outputs: groups, ...rest } = data;
  layout.value = rest;
  const all: Light[] = [];
  outputs.value = groups.map(({ lights: own, ...group }, at) => {
    const output: Output = {
      ...group,
      color: COLORS[at % COLORS.length],
      count: own.length,
      isDense: own.length >= DENSE_FROM,
    };
    const names = withNumbers(own.map((light) => light.name));
    own.forEach((light, index) =>
      all.push({
        ...light,
        name: names[index],
        // what was not saved yet is newer than what the server knows
        moved: unsaved.has(light.key) ? unsaved.get(light.key)! : light.moved,
        id: light.key || `#${light.index}`,
        number: index + 1,
        output,
      }),
    );
    return output;
  });
  lights.value = all;
  const ids = new Set(all.map((light) => light.id));
  selected.value = new Set([...selected.value].filter((id) => ids.has(id)));
  revision.value++;
}

function report(error: unknown): void {
  const code = error instanceof CommandError ? error.code : "failed";
  showToast($t(`error.${code}`));
}

/** Load the lights; `refresh` reads them from their devices first. */
export async function load(refresh = false): Promise<void> {
  isReading.value = refresh;
  try {
    show(await sendCommand<LayoutData>("layout", { refresh }));
  } catch (error) {
    if (!isLoaded.value) report(error);
  } finally {
    if (refresh) isReading.value = false;
  }
}

/** Show the lights as last known, then as they are now, and follow changes. */
export async function open(): Promise<void> {
  await load();
  listen((source) => {
    if (source !== SOURCE) void load();
  });
  await load(true);
}

function apply(changes: Changes): void {
  lights.value = lights.value.map((light) =>
    changes.has(light.key)
      ? { ...light, moved: changes.get(light.key)! }
      : light,
  );
  for (const [key, place] of changes) unsaved.set(key, place);
  void save();
}

/** Store what changed, one request after the other. */
function save(): Promise<void> {
  saving ??= (async () => {
    while (unsaved.size) {
      saveState.value = "saving";
      const changes = unsaved;
      unsaved = new Map();
      try {
        await sendCommand("move", {
          positions: Object.fromEntries(changes),
          source: SOURCE,
        });
      } catch (error) {
        // the later changes are the newer ones
        unsaved = new Map([...changes, ...unsaved]);
        if (saveState.value === "saving") report(error);
        saveState.value = "failed";
        if (error instanceof CommandError && error.code === "offline")
          setTimeout(() => void save(), RETRY_MS);
        return;
      }
    }
    saveState.value = "saved";
    revision.value++;
  })().finally(() => (saving = null));
  return saving;
}

/** Move lights; changes of the same group in a row are undone together. */
export function commit(changes: Changes, group = ""): void {
  draft.value = null;
  if (!changes.size) return;
  const before: Changes = new Map();
  for (const light of lights.value)
    if (changes.has(light.key)) before.set(light.key, light.moved);
  const last = past.value.at(-1);
  const at = Date.now();
  if (
    group &&
    last?.group === group &&
    at - last.at < SAME_CHANGE_MS &&
    last.after.size === changes.size &&
    [...changes.keys()].every((key) => last.after.has(key))
  ) {
    past.value = [...past.value.slice(0, -1), { ...last, after: changes, at }];
  } else {
    past.value = [...past.value, { before, after: changes, group, at }];
  }
  future.value = [];
  apply(changes);
}

export function undo(): void {
  const edit = past.value.at(-1);
  if (!edit) return;
  past.value = past.value.slice(0, -1);
  future.value = [...future.value, edit];
  line.value = null;
  apply(edit.before);
}

export function redo(): void {
  const edit = future.value.at(-1);
  if (!edit) return;
  future.value = future.value.slice(0, -1);
  past.value = [...past.value, edit];
  line.value = null;
  apply(edit.after);
}

/** Put lights back to their outputs' places, read again. Can be undone. */
export async function reset(resetting: Light[]): Promise<boolean> {
  const moved = resetting.filter((light) => light.moved !== null);
  if (!moved.length) return true;
  await save();
  const before: Changes = new Map(
    moved.map((light) => [light.key, light.moved]),
  );
  const after: Changes = new Map(moved.map((light) => [light.key, null]));
  isReading.value = true;
  try {
    const data = await sendCommand<LayoutData>("reset", {
      keys: [...after.keys()],
      source: SOURCE,
    });
    line.value = null;
    past.value = [...past.value, { before, after, group: "", at: Date.now() }];
    future.value = [];
    show(data);
    return true;
  } catch (error) {
    report(error);
    return false;
  } finally {
    isReading.value = false;
  }
}

/** The lights that flash, in the picture as in the room, since a moment. */
export const flash = shallowRef<{ ids: ReadonlySet<string>; since: number }>({
  ids: new Set(),
  since: 0,
});

export async function identify(flashing: Light[]): Promise<void> {
  const keyed = flashing.filter(canMove);
  if (!keyed.length) return;
  isReaching.value = true;
  try {
    await sendCommand("identify", { keys: keyed.map((light) => light.key) });
    flash.value = {
      ids: new Set(keyed.map((light) => light.id)),
      since: performance.now(),
    };
  } catch (error) {
    report(error);
  } finally {
    isReaching.value = false;
  }
}

export async function reloadZone(): Promise<void> {
  await save();
  try {
    await sendCommand("reload");
    // the server ends the address of the page together with the zone
    connectionProblem.value = "expired";
  } catch (error) {
    report(error);
  }
}

export function select(ids: Iterable<string>): void {
  selected.value = new Set(ids);
  line.value = null;
}

/** Select one light, or add it to or take it from the others. */
export function toggle(light: Light, isAdding: boolean): void {
  const ids = new Set(isAdding ? selected.value : []);
  if (isAdding && selected.value.has(light.id)) ids.delete(light.id);
  else ids.add(light.id);
  select(ids);
}

export function toggleOutput(output: Output): void {
  const hidden = new Set(hiddenOutputs.value);
  if (!hidden.delete(output.id)) hidden.add(output.id);
  hiddenOutputs.value = hidden;
  // nobody should move what they do not see
  select(
    selectedLights.value
      .filter((light) => !hidden.has(light.output.id))
      .map((light) => light.id),
  );
}

/** Spread the selected lights on a line whose ends can then be dragged. */
export function startLine(): void {
  const chosen = movableLights.value;
  const ends = lineThrough(chosen.map(placeOf));
  commit(changesTo(chosen, spread(ends, chosen.length)));
  line.value = ends;
}

/**
 * Save what is left to save and close the page.
 *
 * @returns Whether everything is saved.
 */
export async function finish(): Promise<boolean> {
  await save();
  if (saveState.value === "failed") return false;
  window.close();
  return true;
}
