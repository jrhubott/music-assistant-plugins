<script setup lang="ts">
/** What is selected: its place in numbers, and what can be done with it. */

import { computed } from "vue";
import {
  changesTo,
  commit,
  identify,
  line,
  movableLights as movable,
  outputs,
  placeOf,
  selectedLights,
  startLine,
} from "@/composables/useEditor";
import { arrange, center, clamp, shift } from "@/helpers/geometry";
import type { Arrangement, Axis } from "@/helpers/geometry";
import { $n, $t } from "@/plugins/i18n";
import type { Light, Position } from "@/types";

const emit = defineEmits<{ reset: [lights: Light[], title: string] }>();

const AXES: Axis[] = [0, 1, 2];
const ARRANGEMENTS: Arrangement[] = ["circle", "walls", "reverse"];

const one = computed(() =>
  selectedLights.value.length === 1 ? selectedLights.value[0] : null,
);
const moved = computed(() =>
  selectedLights.value.filter((light) => light.moved !== null),
);
const middle = computed(() => center(selectedLights.value.map(placeOf)));
/** How the lights that were not moved got their places. */
const hint = computed(() => {
  const sources = new Set(outputs.value.map((output) => output.positions_from));
  return [
    $t("none.text"),
    ...[...sources].map((app) =>
      app ? $t("none.app", { app }) : $t("none.row"),
    ),
  ].join(" ");
});

const badge = computed(() => {
  if (!one.value) return $t("badge.count", { count: moved.value.length });
  if (one.value.moved) return $t("badge.moved");
  const app = one.value.output.positions_from;
  return app ? $t("badge.app", { app }) : $t("badge.row");
});

const resetText = computed(() => {
  const from = new Set(
    selectedLights.value.map((light) => light.output.positions_from),
  );
  if (from.size > 1) return $t("reset.mixed");
  const [app] = from;
  return app ? $t("reset.app", { app }) : $t("reset.row");
});

function setAxis(axis: Axis, event: Event): void {
  const input = event.target as HTMLInputElement;
  const wanted = input.valueAsNumber;
  if (Number.isFinite(wanted) && movable.value.length) {
    const by: Position = [0, 0, 0];
    by[axis] = clamp(wanted / 100) - middle.value[axis];
    line.value = null;
    commit(changesTo(movable.value, shift(movable.value.map(placeOf), by)));
  }
  // what the walls or an empty field did not allow
  input.value = shown(axis);
}

const shown = (axis: Axis) => String(Math.round(middle.value[axis] * 100));

function rearrange(kind: Arrangement): void {
  line.value = null;
  commit(changesTo(movable.value, arrange(kind, movable.value.map(placeOf))));
}

function reset(): void {
  const title = one.value
    ? $t("reset.title.light", { name: one.value.name })
    : $t("reset.title.several", { count: moved.value.length });
  emit("reset", moved.value, title);
}
</script>

<template>
  <section aria-live="polite">
    <template v-if="!selectedLights.length">
      <h2>{{ $t("none.title") }}</h2>
      <p class="muted">{{ hint }}</p>
    </template>
    <template v-else>
      <h2>
        {{ one ? one.name : $t("selection", { count: selectedLights.length }) }}
      </h2>
      <p class="badges">
        <span :class="['tag', { moved: moved.length }]">{{ badge }}</span>
        <small v-if="one">{{ $t(`kind.${one.output.kind}`) }}</small>
      </p>
      <p v-if="!movable.length" class="muted">{{ $t("fixed") }}</p>
      <template v-else>
        <div class="numbers">
          <label v-for="axis in AXES" :key="axis">
            {{ $t(`axis.${axis}`) }}
            <input
              type="number"
              min="-100"
              max="100"
              :value="shown(axis)"
              @change="setAxis(axis, $event)"
            />
          </label>
        </div>
        <small>{{ $n("axis.hint", selectedLights.length) }}</small>
        <div class="row">
          <button type="button" class="primary" @click="identify(movable)">
            {{ $n("flash", selectedLights.length) }}
          </button>
          <button type="button" :disabled="!moved.length" @click="reset">
            {{ resetText }}
          </button>
        </div>
        <template v-if="movable.length > 2">
          <h3>{{ $t("arrange") }}</h3>
          <div class="row">
            <button type="button" @click="startLine">
              {{ $t("arrange.line") }}
            </button>
            <button
              v-for="kind in ARRANGEMENTS"
              :key="kind"
              type="button"
              @click="rearrange(kind)"
            >
              {{ $t(`arrange.${kind}`) }}
            </button>
          </div>
          <p v-if="line" class="muted">{{ $t("arrange.hint") }}</p>
        </template>
      </template>
    </template>
  </section>
</template>
