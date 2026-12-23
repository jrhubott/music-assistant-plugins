import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, ref, type EffectScope } from "vue";
import { useAntiBurnIn } from "./useAntiBurnIn";

const MINUTE = 60_000;

describe("useAntiBurnIn", () => {
  let scope: EffectScope;
  const enabled = ref(true);
  const playing = ref(true);
  const song = ref<string | undefined>("a");
  let screen: ReturnType<typeof useAntiBurnIn>;

  const wait = async (minutes: number) => {
    await nextTick(); // a pause counts from here
    vi.advanceTimersByTime(minutes * MINUTE);
    await nextTick();
  };

  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal("innerHeight", 1080);
    enabled.value = true;
    playing.value = true;
    song.value = "a";
    scope = effectScope();
    screen = scope.run(() => useAntiBurnIn(enabled, playing, song))!;
  });

  afterEach(() => {
    scope.stop();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("swaps at the first song change after 10 minutes, not during a song", async () => {
    await wait(5);
    song.value = "b";
    await wait(20);
    expect(screen.swapped.value).toBe(false);
    song.value = "c";
    await nextTick();
    expect(screen.swapped.value).toBe(true);
  });

  it("keeps swapping every 10 minutes while paused", async () => {
    playing.value = false;
    await wait(9);
    expect(screen.swapped.value).toBe(false);
    await wait(1);
    expect(screen.swapped.value).toBe(true);
    await wait(10);
    expect(screen.swapped.value).toBe(false);
  });

  it("does not swap during a short pause", async () => {
    await wait(30);
    playing.value = false;
    await wait(1);
    expect(screen.swapped.value).toBe(false);
    playing.value = true;
    await wait(5);
    expect(screen.swapped.value).toBe(false);
  });

  it.each([true, false])(
    "wanders in small steps with playing at %s",
    async (isPlaying) => {
      playing.value = isPlaying;
      const seen = new Set<string>();
      let last = screen.shift.value;
      for (let minute = 0; minute < 180; minute++) {
        await wait(1);
        const { x, y } = screen.shift.value;
        expect(Math.abs(x - last.x)).toBeLessThanOrEqual(3);
        expect(Math.abs(y - last.y)).toBeLessThanOrEqual(3);
        expect(Math.max(Math.abs(x), Math.abs(y))).toBeLessThanOrEqual(8);
        seen.add(`${x},${y}`);
        last = { x, y };
      }
      expect(seen.size).toBeGreaterThan(80);
    },
  );

  it("stands still when switched off", async () => {
    playing.value = false;
    await wait(15);
    enabled.value = false;
    await wait(30);
    expect(screen.swapped.value).toBe(false);
    expect(screen.shift.value).toEqual({ x: 0, y: 0 });
  });
});
