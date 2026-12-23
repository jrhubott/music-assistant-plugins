<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import BackupPanel from "@/components/BackupPanel.vue";
import LightPanel from "@/components/LightPanel.vue";
import OutputGroup from "@/components/OutputGroup.vue";
import RoomView from "@/components/RoomView.vue";
import {
  canRedo,
  canUndo,
  finish,
  hasOtherLights,
  identify,
  isLoaded,
  isReaching,
  isReading,
  lights,
  open,
  outputs,
  previews,
  redo,
  reloadZone,
  reset,
  saveState,
  selected,
  selectedLights,
  toggle,
  undo,
  zone,
} from "@/composables/useEditor";
import { effect, speed } from "@/composables/usePreview";
import { showToast, toast } from "@/composables/useToast";
import type { Point } from "@/helpers/drawing";
import { connectionProblem } from "@/plugins/api";
import { $t } from "@/plugins/i18n";
import type { Light, ViewName } from "@/types";

const VIEWS: ViewName[] = ["plan", "side", "orbit"];

const CLOSE_MS = 300;

const view = ref<ViewName>("plan");
const isAdding = ref(false);
const isDone = ref(false);
const flashOnSelect = ref(false);
const showDefaults = ref(false);
const stack = ref<{ lights: Light[]; at: Point } | null>(null);
const stackMenu = ref<HTMLElement>();
const dialog = ref<HTMLDialogElement>();
const resetting = ref<{ lights: Light[]; title: string } | null>(null);

/** The app whose positions can be shown next to those of the user. */
const app = computed(
  () => outputs.value.find((output) => output.positions_from)?.positions_from,
);
const resetApp = computed(
  () =>
    resetting.value?.lights.find((light) => light.output.positions_from)?.output
      .positions_from,
);
const resetsRow = computed(() =>
  resetting.value?.lights.some((light) => !light.output.positions_from),
);
const status = computed(() => {
  if (isReaching.value) return $t("state.reaching");
  if (isReading.value) return $t("state.reading");
  return $t(`state.${saveState.value}`);
});

function pick(light: Light, event: MouseEvent): void {
  toggle(
    light,
    isAdding.value || event.shiftKey || event.metaKey || event.ctrlKey,
  );
  if (flashOnSelect.value && selected.value.has(light.id))
    void identify(selectedLights.value);
}

async function showStack(found: Light[], at: Point): Promise<void> {
  stack.value = { lights: found, at };
  await nextTick();
  stackMenu.value?.querySelector("button")?.focus({ preventScroll: true });
}

function pickFromStack(light: Light): void {
  stack.value = null;
  toggle(light, false);
  if (flashOnSelect.value) void identify([light]);
}

function askReset(chosen: Light[], title: string): void {
  resetting.value = { lights: chosen, title };
  dialog.value?.showModal();
}

async function confirmReset(): Promise<void> {
  const chosen = resetting.value?.lights ?? [];
  const from = resetApp.value;
  dialog.value?.close();
  if (await reset(chosen))
    showToast(
      from ? $t("reset.done.app", { app: from }) : $t("reset.done.row"),
    );
}

async function done(): Promise<void> {
  if (!(await finish())) {
    showToast($t("done.unsaved"));
    return;
  }
  // still here: a browser may refuse to close a tab that it did not open for the app
  setTimeout(() => (isDone.value = true), CLOSE_MS);
}

function onKey(event: KeyboardEvent): void {
  if (event.key === "Escape") stack.value = null;
  if (!(event.ctrlKey || event.metaKey) || dialog.value?.open) return;
  // a field has an undo of its own
  if (
    event.target instanceof HTMLInputElement ||
    event.target instanceof HTMLTextAreaElement
  )
    return;
  const key = event.key.toLowerCase();
  if (key === "z") {
    event.preventDefault();
    if (event.shiftKey) redo();
    else undo();
  } else if (key === "y") {
    event.preventDefault();
    redo();
  }
}

function onPress(event: PointerEvent): void {
  if (!stackMenu.value?.contains(event.target as Node)) stack.value = null;
}

onMounted(() => {
  addEventListener("keydown", onKey);
  addEventListener("pointerdown", onPress);
  void open();
});
onBeforeUnmount(() => {
  removeEventListener("keydown", onKey);
  removeEventListener("pointerdown", onPress);
});
</script>

<template>
  <header>
    <div class="heading">
      <h1>{{ $t("title") }}</h1>
      <small>{{ zone }}</small>
    </div>
    <span
      v-if="isLoaded"
      role="status"
      :class="saveState === 'failed' ? 'warning' : 'muted'"
      >{{ status }}</span
    >
    <button type="button" :disabled="!canUndo" @click="undo">
      {{ $t("undo") }}
    </button>
    <button type="button" :disabled="!canRedo" @click="redo">
      {{ $t("redo") }}
    </button>
    <button type="button" class="primary" @click="done">
      {{ $t("done") }}
    </button>
  </header>

  <p v-if="isDone" class="notice" role="status">{{ $t("done.close") }}</p>
  <p v-else-if="connectionProblem" class="notice" role="alert">
    {{ $t(`connection.${connectionProblem}`) }}
  </p>
  <div v-else-if="hasOtherLights" class="notice" role="status">
    {{ $t("reload.needed") }}
    <button type="button" @click="reloadZone">{{ $t("reload.button") }}</button>
  </div>

  <p v-if="!isLoaded || !lights.length" class="empty muted">
    {{ isLoaded ? $t("empty") : connectionProblem ? "" : $t("loading") }}
  </p>
  <main v-else>
    <div>
      <div class="bar">
        <div class="switch" role="group" :aria-label="$t('view.label')">
          <button
            v-for="name in VIEWS"
            :key="name"
            type="button"
            :class="name"
            :aria-pressed="view === name"
            @click="view = name"
          >
            {{ $t(`view.${name}`) }}
          </button>
        </div>
        <select v-model="effect" :aria-label="$t('preview.label')">
          <option value="">{{ $t("preview.off") }}</option>
          <option v-for="name in previews" :key="name" :value="name">
            {{ $t("preview.on", { effect: $t(`effect.${name}`) }) }}
          </option>
        </select>
        <button
          type="button"
          :aria-pressed="isAdding"
          @click="isAdding = !isAdding"
        >
          {{ $t("tool.several") }}
        </button>
        <button
          type="button"
          :aria-pressed="flashOnSelect"
          @click="flashOnSelect = !flashOnSelect"
        >
          {{ $t("tool.flash") }}
        </button>
        <button
          v-if="app"
          type="button"
          :aria-pressed="showDefaults"
          @click="showDefaults = !showDefaults"
        >
          {{ $t("tool.defaults", { app }) }}
        </button>
      </div>
      <div class="views" :data-view="view">
        <RoomView
          v-for="name in VIEWS"
          :key="name"
          :view="name"
          :is-adding="isAdding"
          :flash-on-select="flashOnSelect"
          :show-defaults="showDefaults"
          @stack="showStack"
        />
        <div
          v-if="stack"
          ref="stackMenu"
          class="stack"
          :style="{ left: `${stack.at[0]}px`, top: `${stack.at[1] + 14}px` }"
        >
          <small>{{ $t("spot") }}</small>
          <button
            v-for="light in stack.lights"
            :key="light.id"
            type="button"
            @click="pickFromStack(light)"
          >
            {{ light.name }}
          </button>
        </div>
      </div>
      <p class="muted">
        <template v-if="effect && speed > 1.05">
          {{ $t("preview.speed", { speed: Math.round(speed) }) }}
        </template>
        <template v-if="view === 'orbit'">{{ $t("help.orbit") }}</template>
        <template v-else>
          {{ $t("help") }}
          <span class="keys">{{ $t("help.keys") }}</span>
        </template>
      </p>
    </div>
    <aside>
      <LightPanel @reset="askReset" />
      <BackupPanel />
      <section>
        <h2>{{ $t("outputs") }}</h2>
        <OutputGroup
          v-for="output in outputs"
          :key="output.id"
          :output="output"
          @pick="pick"
          @reset="askReset"
        />
      </section>
    </aside>
  </main>

  <div class="toast" role="status" :data-shown="toast !== ''">{{ toast }}</div>
  <dialog ref="dialog" aria-labelledby="reset-title">
    <h2 id="reset-title">{{ resetting?.title }}</h2>
    <p v-if="resetApp">{{ $t("reset.text.app", { app: resetApp }) }}</p>
    <p v-if="resetsRow">{{ $t("reset.text.row") }}</p>
    <div class="row">
      <button type="button" class="primary" @click="confirmReset">
        {{ $t("reset.confirm") }}
      </button>
      <button type="button" @click="dialog?.close()">{{ $t("cancel") }}</button>
    </div>
  </dialog>
</template>
