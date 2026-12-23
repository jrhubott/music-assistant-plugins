/**
 * Keeps an OLED or plasma screen from wearing out where the picture stands
 * still: the sides of the layout swap, and all of it wanders by a few pixels.
 */

import { onScopeDispose, readonly, ref, watch, type Ref } from "vue";

const TICK_MS = 60_000;
const MIN_SWAP_MS = 10 * TICK_MS;
// A short pause must not move the lyrics away from whoever is singing
const MIN_IDLE_MS = 2 * TICK_MS;

// Wider than a module of the QR codes in karaoke mode, so their pattern blurs
const SHIFT_SCREEN_PART = 0.007;
// Ticks per round trip. Without a common divisor the path covers the whole
// area, and a step is at most 2 pixels on a 1080p screen
const PERIOD_X = 31;
const PERIOD_Y = 23;

export function useAntiBurnIn(
  enabled: Ref<boolean>,
  playing: Ref<boolean>,
  queueItemId: Ref<string | undefined>,
) {
  const swapped = ref(false);
  const shift = ref({ x: 0, y: 0 });
  let ticks = 0;
  let lastSwap = 0;
  let idleSince = 0;
  let timer: ReturnType<typeof setInterval> | undefined;

  const swapWhenDue = () => {
    if (Date.now() - lastSwap < MIN_SWAP_MS) return;
    swapped.value = !swapped.value;
    lastSwap = Date.now();
  };

  const tick = () => {
    ticks++;
    // whole pixels keep the text and the QR codes sharp
    const offset = (period: number) =>
      Math.round(
        window.innerHeight *
          SHIFT_SCREEN_PART *
          Math.sin((2 * Math.PI * ticks) / period),
      );
    shift.value = { x: offset(PERIOD_X), y: offset(PERIOD_Y) };
    if (!playing.value && Date.now() - idleSince >= MIN_IDLE_MS) swapWhenDue();
  };

  const stop = () => {
    clearInterval(timer);
    timer = undefined;
  };

  watch(
    enabled,
    (on) => {
      stop();
      swapped.value = false;
      shift.value = { x: 0, y: 0 };
      ticks = 0;
      lastSwap = idleSince = Date.now();
      if (on) timer = setInterval(tick, TICK_MS);
    },
    { immediate: true },
  );

  watch(playing, () => {
    idleSince = Date.now();
  });

  // While music plays, sides only swap between songs
  watch(queueItemId, (id) => {
    if (enabled.value && id) swapWhenDue();
  });

  onScopeDispose(stop);

  return { swapped: readonly(swapped), shift: readonly(shift) };
}
