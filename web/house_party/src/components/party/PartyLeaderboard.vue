<template>
  <section
    v-if="rows.length || joinUrl"
    ref="card"
    :class="
      cn(
        'pointer-events-none absolute z-10 w-[var(--party-leaderboard-width)] rounded-[1.2vh] bg-black/35 px-[1.6vh] py-[1.2vh] text-white backdrop-blur-md',
        !lightText && 'bg-white/55 text-foreground',
        joinUrl &&
          'w-[max(var(--party-leaderboard-width),calc(var(--party-code-size)+4vh))]',
      )
    "
    :style="cornerStyle"
    :aria-label="$t('party.leaderboard_title')"
  >
    <div v-if="titled" class="mb-[0.8vh] flex items-center gap-[1vh] font-bold">
      <Trophy class="size-[2.8vh] shrink-0" aria-hidden="true" />
      <span class="truncate text-[clamp(1rem,2.4vh,2.2rem)]">
        {{ $t("party.leaderboard_title") }}
      </span>
    </div>
    <!-- The code and the list share a cell, so the tile keeps its size -->
    <div class="grid">
      <PartyCornerCode
        v-if="joinUrl"
        :class="face(showCode, 'justify-self-center')"
        :aria-hidden="!showCode"
        :value="joinUrl"
        :label="config?.qr_text?.trim() || $t('party.join_label')"
      />
      <TransitionGroup
        v-if="rows.length"
        tag="ol"
        name="rank"
        :class="
          face(
            !showCode,
            'min-w-0',
            joinUrl ? 'grid grid-rows-5' : 'flex flex-col gap-[0.4vh]',
          )
        "
        :aria-hidden="showCode"
      >
        <li
          v-for="(entry, rank) in rows"
          :key="entry.name"
          class="flex items-center gap-[1vh] text-[clamp(0.9rem,2vh,1.8rem)]"
        >
          <span class="w-[3vh] shrink-0 text-center">{{ medal(rank) }}</span>
          <span class="min-w-0 flex-1 truncate font-semibold">
            {{ entry.name }}
          </span>
          <span
            class="flex shrink-0 items-center gap-[0.5vh] tabular-nums opacity-75"
            :aria-label="stats(entry)"
          >
            <ListMusic class="size-[2vh]" aria-hidden="true" />
            <span aria-hidden="true">{{ entry.requests }}</span>
            <template v-if="entry.boosts">
              <Rocket class="ml-[0.5vh] size-[2vh]" aria-hidden="true" />
              <span aria-hidden="true">{{ entry.boosts }}</span>
            </template>
          </span>
        </li>
      </TransitionGroup>
    </div>
  </section>
</template>

<script setup lang="ts">
import PartyCornerCode from "@/components/party/PartyCornerCode.vue";
import { useCodeRotation } from "@/composables/party/useCodeRotation";
import { usePartyConfig } from "@/composables/usePartyConfig";
import { cn } from "@/lib/utils";
import type { PartyLeaderboardEntry } from "@/plugins/api/interfaces";
import { $t } from "@/plugins/i18n";
import { ListMusic, Rocket, Trophy } from "@lucide/vue";
import {
  computed,
  onBeforeUnmount,
  onMounted,
  useTemplateRef,
  watch,
} from "vue";

const props = defineProps<{
  leaderboard: PartyLeaderboardEntry[];
  titled: boolean;
  // the party code that takes turns with the list, if any
  joinUrl: string;
  lightText: boolean;
  // anti burn-in: what is on the left goes right, so the card goes left
  swapped: boolean;
}>();

const emit = defineEmits<{
  // px from the card's top edge to the bottom of the screen, 0 when hidden,
  // so the dashboard can keep the rest clear of the card
  space: [px: number];
}>();

// rows kept short so the card stays in the corner
const MAX_ROWS = 5;
const MEDALS = ["🥇", "🥈", "🥉"];

const { config } = usePartyConfig();
const rows = computed(() => props.leaderboard.slice(0, MAX_ROWS));

const showCode = useCodeRotation(
  computed(() => !!props.joinUrl),
  computed(() => rows.value.length > 0),
);
const face = (shown: boolean, ...classes: string[]) =>
  cn(
    "col-start-1 row-start-1 transition-opacity duration-700",
    !shown && "opacity-0",
    ...classes,
  );

const cornerStyle = computed(() => ({
  bottom: "calc(var(--party-edge) + var(--party-tip-bar, 0px))",
  [props.swapped ? "left" : "right"]: "var(--party-edge)",
}));

const GAP_PX = 12;
const card = useTemplateRef<HTMLElement>("card");

const measure = () => {
  const el = card.value;
  const parent = el?.offsetParent as HTMLElement | null | undefined;
  emit("space", el && parent ? parent.clientHeight - el.offsetTop + GAP_PX : 0);
};

let observer: ResizeObserver | null = null;
watch(card, (el, old) => {
  if (old) observer?.unobserve(old);
  if (el) observer?.observe(el);
  measure();
});
onMounted(() => {
  observer = new ResizeObserver(measure);
  if (card.value) observer.observe(card.value);
  window.addEventListener("resize", measure);
  measure();
});
onBeforeUnmount(() => {
  observer?.disconnect();
  window.removeEventListener("resize", measure);
  emit("space", 0);
});

const medal = (position: number) => MEDALS[position] ?? `${position + 1}.`;

const stats = (entry: PartyLeaderboardEntry) =>
  [
    $t("party.leaderboard_requests", [entry.requests]),
    entry.boosts ? $t("party.leaderboard_boosts", [entry.boosts]) : null,
  ]
    .filter(Boolean)
    .join(", ");
</script>

<style scoped>
.rank-move {
  transition: transform 0.6s ease;
}
</style>
