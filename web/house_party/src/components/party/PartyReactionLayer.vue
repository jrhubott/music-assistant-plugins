<template>
  <div
    class="pointer-events-none absolute inset-0 overflow-hidden"
    aria-hidden="true"
  >
    <span
      v-for="reaction in reactions"
      :key="reaction.id"
      :class="[
        'floating-reaction',
        { 'floating-reaction--beside-lyrics': besideLyrics },
      ]"
      :style="{
        '--x': reaction.x,
        '--y': reaction.y,
        '--side': reaction.side,
        '--drift': `${reaction.drift}vw`,
        '--duration': `${reaction.duration}s`,
      }"
      @animationend="remove(reaction.id)"
    >
      <PartyReactionEmoji :emoji="reaction.emoji" />
    </span>
  </div>
</template>

<script setup lang="ts">
import PartyReactionEmoji from "@/components/party/PartyReactionEmoji.vue";
import { ref } from "vue";

defineProps<{ besideLyrics: boolean }>();

interface FloatingReaction {
  id: number;
  emoji: string;
  // where it starts in the area of the reactions, from 0 to 1
  x: number;
  y: number;
  // which edge it rises along beside the lyrics: 0 is left, 1 is right
  side: 0 | 1;
  drift: number;
  duration: number;
}

// Keeps a burst of taps from flooding the screen (and the TV's GPU)
const MAX_ON_SCREEN = 40;
const MAX_DRIFT_VW = 4;
const MIN_DURATION_S = 3.5;
const DURATION_RANGE_S = 2;

const reactions = ref<FloatingReaction[]>([]);
let nextId = 0;

const add = (emoji: string) => {
  if (reactions.value.length >= MAX_ON_SCREEN) return;
  reactions.value.push({
    id: nextId++,
    emoji,
    x: Math.random(),
    y: Math.random(),
    side: Math.random() < 0.5 ? 0 : 1,
    drift: (Math.random() * 2 - 1) * MAX_DRIFT_VW,
    duration: MIN_DURATION_S + Math.random() * DURATION_RANGE_S,
  });
};

const remove = (id: number) => {
  reactions.value = reactions.value.filter((reaction) => reaction.id !== id);
};

defineExpose({ add });
</script>

<style scoped>
/* Reactions start at a random place in the center and stay clear of the QR
   codes, which take up to 30vw on either side */
.floating-reaction {
  --rise: 35vh;
  --sway: var(--drift);
  position: absolute;
  left: calc(38% + var(--x) * 24%);
  top: calc(50% + var(--y) * 30%);
  font-size: clamp(2rem, 6vh, 5rem);
  animation: float-up var(--duration) ease-out forwards;
  will-change: transform, opacity;
}

@keyframes float-up {
  0% {
    transform: translate(-50%, -50%) scale(0.6);
    opacity: 0;
  }
  10% {
    transform: translate(-50%, calc(-50% - 4vh)) scale(1.1);
    opacity: 1;
  }
  100% {
    transform: translate(calc(-50% + var(--sway)), calc(-50% - var(--rise)))
      scale(1);
    opacity: 0;
  }
}

/* On upright screens the QR codes are in the center, so reactions stay below */
@media (max-width: 768px), (max-width: 1024px) and (orientation: portrait) {
  .floating-reaction {
    --rise: 8vh;
    left: calc(15% + var(--x) * 70%);
    top: calc(87% + var(--y) * 6%);
  }
}

/* The lyrics have the center, and the codes and the leaderboard the corners
   below, whichever side they are on. See --karaoke-pad for the width. */
@media (min-width: 769px) {
  .floating-reaction--beside-lyrics {
    --rise: 30vh;
    --sway: calc(var(--drift) * 0.4);
    left: calc(4% + var(--x) * 5% + var(--side) * 87%);
    top: calc(36% + var(--y) * 14%);
    font-size: clamp(1.5rem, min(6vh, 4.5vw), 5rem);
  }
}

@media (prefers-reduced-motion: reduce) {
  .floating-reaction {
    animation-name: fade-in-out;
  }

  @keyframes fade-in-out {
    0%,
    100% {
      opacity: 0;
      transform: translate(-50%, -50%);
    }
    20%,
    80% {
      opacity: 1;
      transform: translate(-50%, -50%);
    }
  }
}
</style>
