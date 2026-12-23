<script setup lang="ts">
/** The room from one side. Lights can be selected and dragged, except in 3D. */

import {
  computed,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  watch,
} from "vue";
import {
  changesTo,
  commit,
  draft,
  flash,
  hiddenOutputs,
  identify,
  isMoved,
  lights,
  line,
  movableLights,
  placeOf,
  select,
  selected,
  selectedLights,
  toggle,
  visibleLights,
} from "@/composables/useEditor";
import { frames, glowAt } from "@/composables/usePreview";
import { project, RoomDrawing, unproject } from "@/helpers/drawing";
import type { Box, Glow, Point } from "@/helpers/drawing";
import { clamp, distance, shift, spread } from "@/helpers/geometry";
import type { Line } from "@/helpers/geometry";
import { $t } from "@/plugins/i18n";
import type { Light, Position, ViewName } from "@/types";

const props = defineProps<{
  view: ViewName;
  isAdding: boolean;
  flashOnSelect: boolean;
  showDefaults: boolean;
}>();
const emit = defineEmits<{ stack: [lights: Light[], at: Point] }>();

const STEP = 0.02;
const BIG_STEP = 0.1;
const FLASH_MS = 2000;
const FLASH_PERIOD_MS = 500;
const DRAG_FROM = 4;
const HANDLE_REACH = 22;
const MENU_REACH = 110;

type Drag = { from: Point } & (
  | { kind: "box"; keep: string[] }
  | { kind: "line"; end: 0 | 1; ends: Line; lights: Light[] }
  | {
      kind: "lights";
      light: Light;
      wasSelected: boolean;
      stack: Light[];
      lights: Light[];
      places: Position[];
      hasMoved: boolean;
    }
);

const svg = ref<SVGSVGElement>();
const box = shallowRef<Box | null>(null);
const turn = ref(0.5);
let drawing: RoomDrawing | undefined;
let drag: Drag | null = null;
let turning: { x: number; turn: number } | null = null;
let request = 0;

const isTurnable = computed(() => props.view === "orbit");

/** Return what the lights show now; null for the colors of their outputs. */
function glow(now: number): ((light: Light) => Glow) | null {
  const preview = glowAt(now);
  const { ids, since } = flash.value;
  const passed = now - since;
  if (passed > FLASH_MS || !ids.size) return preview;
  const isOn = passed % FLASH_PERIOD_MS < FLASH_PERIOD_MS / 2;
  const color = isOn ? "#fff" : "#333";
  return (light) => {
    if (ids.has(light.id)) return [color, 1];
    return preview?.(light) ?? [light.output.color, 1];
  };
}

function draw(now = performance.now()): void {
  drawing?.draw({
    lights: lights.value,
    isHidden: (light) => hiddenOutputs.value.has(light.output.id),
    selected: selected.value,
    placeOf,
    isMoved,
    glowOf: glow(now),
    showDefaults: props.showDefaults,
    line: line.value,
    box: box.value,
    turn: turn.value,
  });
}

/** Draw at the next frame, and at each one while something plays. */
function schedule(): void {
  if (request) return;
  request = requestAnimationFrame((now) => {
    request = 0;
    draw(now);
    if (frames.value || now - flash.value.since < FLASH_MS + 100) schedule();
  });
}

watch(
  [
    lights,
    selected,
    hiddenOutputs,
    draft,
    line,
    box,
    turn,
    flash,
    frames,
    () => props.showDefaults,
  ],
  schedule,
);

const resizes = new ResizeObserver(schedule);
onMounted(() => {
  drawing = new RoomDrawing(svg.value!, props.view);
  resizes.observe(svg.value!);
  schedule();
});
onBeforeUnmount(() => {
  resizes.disconnect();
  cancelAnimationFrame(request);
});

function pointOf(event: PointerEvent): Point {
  const { left, top } = svg.value!.getBoundingClientRect();
  return [event.clientX - left, event.clientY - top];
}

function inPicture(place: Position): Point {
  const { clientWidth, clientHeight } = svg.value!;
  return project(props.view, place, clientWidth, clientHeight, turn.value);
}

const gap = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1]);

/** Return the lights at a point, the best match first. */
function lightsAt(point: Point, reach: number) {
  return visibleLights.value
    .map((light) => ({ light, gap: gap(inPicture(placeOf(light)), point) }))
    .filter((found) => found.gap < reach)
    .sort(
      (a, b) =>
        Number(selected.value.has(b.light.id)) -
          Number(selected.value.has(a.light.id)) || a.gap - b.gap,
    );
}

function pick(light: Light, isAdding: boolean): void {
  toggle(light, isAdding);
  if (props.flashOnSelect && selected.value.has(light.id))
    void identify(selectedLights.value);
}

function press(event: PointerEvent): void {
  if (event.button || !event.isPrimary) return;
  svg.value!.focus({ preventScroll: true });
  svg.value!.setPointerCapture(event.pointerId);
  if (isTurnable.value) {
    turning = { x: event.clientX, turn: turn.value };
    return;
  }
  const from = pointOf(event);
  const isAdding =
    props.isAdding || event.shiftKey || event.metaKey || event.ctrlKey;
  const end = line.value?.findIndex(
    (place) => gap(inPicture(place), from) < HANDLE_REACH,
  );
  if (line.value && (end === 0 || end === 1)) {
    const moving = movableLights.value;
    drag = { kind: "line", from, end, ends: line.value, lights: moving };
    return;
  }
  const found = lightsAt(from, event.pointerType === "mouse" ? 14 : 24);
  if (!found.length) {
    drag = { kind: "box", from, keep: isAdding ? [...selected.value] : [] };
    return;
  }
  const { light, gap: nearest } = found[0];
  const wasSelected = selected.value.has(light.id);
  if (isAdding || !wasSelected) pick(light, isAdding);
  const moving = movableLights.value;
  const stack = found
    .filter(
      (other) =>
        Math.abs(other.gap - nearest) < 4 &&
        distance(placeOf(other.light), placeOf(light)) < 0.012,
    )
    .map((other) => other.light);
  drag = {
    kind: "lights",
    from,
    light,
    wasSelected,
    stack: isAdding ? [] : stack,
    lights: moving,
    places: moving.map(placeOf),
    hasMoved: false,
  };
}

function move(event: PointerEvent): void {
  if (turning) {
    turn.value = turning.turn + (event.clientX - turning.x) / 160;
    return;
  }
  if (!drag || !event.isPrimary) return;
  const point = pointOf(event);
  if (drag.kind === "box") {
    box.value = [...drag.from, ...point];
    return;
  }
  const { clientWidth, clientHeight } = svg.value!;
  const by = unproject(
    props.view,
    [point[0] - drag.from[0], point[1] - drag.from[1]],
    clientWidth,
    clientHeight,
  );
  // Seen from the side, a drag only changes the height, so that a light keeps its place on the floor.
  if (props.view === "side") by[0] = 0;
  if (drag.kind === "line") {
    const ends: Line = [...drag.ends];
    [ends[drag.end]] = shift([ends[drag.end]], by);
    line.value = ends;
    draft.value = changesTo(drag.lights, spread(ends, drag.lights.length));
    return;
  }
  if (!drag.hasMoved && gap(point, drag.from) < DRAG_FROM) return;
  if (!drag.lights.length) return;
  drag.hasMoved = true;
  line.value = null;
  draft.value = changesTo(drag.lights, shift(drag.places, by));
}

function release(): void {
  turning = null;
  const ended = drag;
  drag = null;
  if (!ended) return;
  if (ended.kind === "box") {
    const area = box.value;
    box.value = null;
    select([...ended.keep, ...(area ? lightsIn(area) : [])]);
    return;
  }
  if (draft.value) {
    commit(draft.value);
    return;
  }
  if (ended.kind === "line") return;
  // a tap on one of several selected lights selects just that one
  if (ended.stack.length && ended.wasSelected && selected.value.size > 1)
    pick(ended.light, false);
  if (ended.stack.length < 2) return;
  // the menu is placed in the box around the views
  const { top, width } = svg.value!.getBoundingClientRect();
  const { top: outerTop } = svg.value!.parentElement!.getBoundingClientRect();
  emit("stack", ended.stack, [
    clamp(ended.from[0], MENU_REACH, width - MENU_REACH),
    ended.from[1] + top - outerTop,
  ]);
}

function lightsIn([x1, y1, x2, y2]: Box): string[] {
  return visibleLights.value
    .filter((light) => {
      const [x, y] = inPicture(placeOf(light));
      return (
        x >= Math.min(x1, x2) &&
        x <= Math.max(x1, x2) &&
        y >= Math.min(y1, y2) &&
        y <= Math.max(y1, y2)
      );
    })
    .map((light) => light.id);
}

function cancel(): void {
  if (drag?.kind === "line") line.value = drag.ends;
  drag = null;
  turning = null;
  box.value = null;
  draft.value = null;
}

function onKey(event: KeyboardEvent): void {
  const step = event.shiftKey ? BIG_STEP : STEP;
  if (isTurnable.value) {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    turn.value += event.key === "ArrowLeft" ? -0.15 : 0.15;
    return;
  }
  const isSide = props.view === "side";
  const steps: Record<string, Position> = {
    ArrowLeft: [-step, 0, 0],
    ArrowRight: [step, 0, 0],
    ArrowUp: isSide ? [0, 0, step] : [0, step, 0],
    ArrowDown: isSide ? [0, 0, -step] : [0, -step, 0],
    PageUp: [0, 0, step],
    PageDown: [0, 0, -step],
  };
  const by = steps[event.key];
  if (by) {
    const moving = movableLights.value;
    if (!moving.length || drag) return;
    event.preventDefault();
    line.value = null;
    commit(changesTo(moving, shift(moving.map(placeOf), by)), "keys");
  } else if (event.key === "," || event.key === ".") {
    const all = visibleLights.value;
    if (!all.length) return;
    const at = all.findIndex((light) => selected.value.has(light.id));
    const next =
      event.key === "." ? at + 1 : (at < 0 ? 0 : at) - 1 + all.length;
    pick(all[next % all.length], false);
  } else if (event.key === "Escape") {
    if (drag) cancel();
    else select([]);
  } else if (
    event.key.toLowerCase() === "a" &&
    (event.ctrlKey || event.metaKey)
  ) {
    event.preventDefault();
    select(visibleLights.value.map((light) => light.id));
  }
}
</script>

<template>
  <svg
    ref="svg"
    :class="['room', view]"
    tabindex="0"
    role="application"
    :aria-label="$t(`view.${view}.description`)"
    @pointerdown="press"
    @pointermove="move"
    @pointerup="release"
    @pointercancel="cancel"
    @keydown="onKey"
  />
</template>
