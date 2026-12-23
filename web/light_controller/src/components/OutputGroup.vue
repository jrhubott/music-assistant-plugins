<script setup lang="ts">
/** One output with the list of its lights. */

import { computed, ref } from "vue";
import {
  hiddenOutputs,
  lights,
  select,
  selected,
  toggleOutput,
} from "@/composables/useEditor";
import { $n, $t } from "@/plugins/i18n";
import type { Light, Output } from "@/types";

const props = defineProps<{ output: Output }>();
const emit = defineEmits<{
  pick: [light: Light, event: MouseEvent];
  reset: [lights: Light[], title: string];
}>();

const own = computed(() =>
  lights.value.filter((light) => light.output.id === props.output.id),
);
const moved = computed(() => own.value.filter((light) => light.moved));
const isHidden = computed(() => hiddenOutputs.value.has(props.output.id));
const isOpen = ref(!props.output.isDense);
const from = ref(1);
const to = ref(Math.ceil(props.output.count / 2));

function show(): void {
  if (isHidden.value) toggleOutput(props.output);
}

function selectAll(): void {
  show();
  select(own.value.map((light) => light.id));
}

function selectNumbers(): void {
  show();
  const [first, last] = [from.value, to.value].sort((a, b) => a - b);
  select(
    own.value
      .filter(({ number }) => number >= first && number <= last)
      .map((light) => light.id),
  );
}

function pick(light: Light, event: MouseEvent): void {
  show();
  emit("pick", light, event);
}

function tagOf(light: Light): string {
  if (light.moved) return $t("tag.moved");
  const app = light.output.positions_from;
  return app ? $t("tag.app", { app }) : $t("tag.row");
}
</script>

<template>
  <div class="group">
    <span class="dot" :style="{ background: output.color }" />
    <strong>{{ output.name }}</strong>
    {{ " " }}
    <small>
      {{ $t(`kind.${output.kind}`) }}, {{ $n("output.lights", output.count) }},
      {{ $t("badge.count", { count: moved.length }) }}
    </small>
    <p v-if="output.is_silent" class="warning">{{ $t("output.silent") }}</p>
    <div class="row">
      <button type="button" @click="selectAll">
        {{ $t("output.select") }}
      </button>
      <button
        type="button"
        :disabled="!moved.length"
        @click="
          emit('reset', moved, $t('reset.title.output', { name: output.name }))
        "
      >
        {{
          output.positions_from
            ? $t("reset.all.app", { app: output.positions_from })
            : $t("reset.all.row")
        }}
      </button>
      <button
        type="button"
        :aria-pressed="isHidden"
        @click="toggleOutput(output)"
      >
        {{ isHidden ? $t("output.show") : $t("output.hide") }}
      </button>
    </div>
    <form
      v-if="output.isDense"
      class="row"
      novalidate
      @submit.prevent="selectNumbers"
    >
      <small>{{ $t("output.numbers") }}</small>
      <input
        v-model.number="from"
        type="number"
        min="1"
        :max="output.count"
        :aria-label="$t('output.from')"
      />
      <small>{{ $t("output.to") }}</small>
      <input
        v-model.number="to"
        type="number"
        min="1"
        :max="output.count"
        :aria-label="$t('output.to')"
      />
      <button type="submit">{{ $t("output.pick") }}</button>
    </form>
    <details
      :open="isOpen"
      @toggle="isOpen = ($event.target as HTMLDetailsElement).open"
    >
      <summary>{{ $t("output.list") }}</summary>
      <div v-if="isOpen" class="list">
        <button
          v-for="light in own"
          :key="light.id"
          type="button"
          :aria-pressed="selected.has(light.id)"
          @click="pick(light, $event)"
        >
          <span>{{ light.name }}</span>
          <span :class="['tag', { moved: light.moved }]">{{
            tagOf(light)
          }}</span>
        </button>
      </div>
    </details>
  </div>
</template>
