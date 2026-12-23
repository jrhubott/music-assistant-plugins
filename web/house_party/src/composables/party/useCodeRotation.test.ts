import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, ref, type EffectScope } from "vue";
import { useCodeRotation } from "./useCodeRotation";

describe("useCodeRotation", () => {
  let scope: EffectScope;
  const hasCode = ref(true);
  const hasList = ref(true);
  let showCode: ReturnType<typeof useCodeRotation>;

  const wait = async (seconds: number) => {
    await nextTick();
    vi.advanceTimersByTime(seconds * 1000);
  };

  beforeEach(() => {
    vi.useFakeTimers();
    hasCode.value = true;
    hasList.value = true;
    scope = effectScope();
    showCode = scope.run(() => useCodeRotation(hasCode, hasList))!;
  });

  afterEach(() => {
    scope.stop();
    vi.useRealTimers();
  });

  it("shows the code for 20 seconds, then the list for 10", async () => {
    await wait(19);
    expect(showCode.value).toBe(true);
    await wait(1);
    expect(showCode.value).toBe(false);
    await wait(9);
    expect(showCode.value).toBe(false);
    await wait(1);
    expect(showCode.value).toBe(true);
    await wait(20);
    expect(showCode.value).toBe(false);
  });

  it("keeps the code while the list is empty", async () => {
    hasList.value = false;
    for (let i = 0; i < 12; i++) {
      await wait(10);
      expect(showCode.value).toBe(true);
    }
    hasList.value = true;
    await wait(20);
    expect(showCode.value).toBe(false);
  });

  it("goes back to the code when a new party empties the list", async () => {
    await wait(20);
    expect(showCode.value).toBe(false);
    hasList.value = false;
    await wait(0);
    expect(showCode.value).toBe(true);
  });

  it("only shows the list without a code", async () => {
    hasCode.value = false;
    for (let i = 0; i < 6; i++) {
      await wait(10);
      expect(showCode.value).toBe(false);
    }
  });
});
