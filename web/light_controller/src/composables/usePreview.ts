/** Plays what the plugin's own effects make of the layout. */

import { ref, shallowRef, watch } from "vue";
import { revision, saveState } from "@/composables/useEditor";
import { showToast } from "@/composables/useToast";
import { glowOf } from "@/helpers/drawing";
import type { Glow } from "@/helpers/drawing";
import { sendCommand } from "@/plugins/api";
import { $t } from "@/plugins/i18n";
import type { Light, PreviewData } from "@/types";

interface Frames {
  bytes: Uint8Array;
  rate: number;
  count: number;
  /** The bytes of one frame. */
  size: number;
}

/** The effect that plays, empty for none. */
export const effect = ref("");
export const speed = ref(1);
export const frames = shallowRef<Frames | null>(null);

async function load(name: string): Promise<void> {
  try {
    const data = await sendCommand<PreviewData>("preview", { effect: name });
    // the user may have picked another one in the meantime
    if (effect.value !== name) return;
    const bytes = Uint8Array.from(atob(data.frames), (character) =>
      character.charCodeAt(0),
    );
    speed.value = data.speed;
    frames.value = {
      bytes,
      rate: data.rate,
      count: data.count,
      size: bytes.length / data.count,
    };
  } catch {
    if (effect.value !== name) return;
    effect.value = "";
    showToast($t("error.preview"));
  }
}

watch(effect, (name) => {
  frames.value = null;
  if (name) void load(name);
});
watch(revision, () => {
  if (effect.value && saveState.value === "saved") void load(effect.value);
});

/** Return the colors of the lights at a moment, null without a preview. */
export function glowAt(now: number): ((light: Light) => Glow) | null {
  if (!frames.value) return null;
  const { bytes, rate, count, size } = frames.value;
  const start = (Math.floor((now / 1000) * rate) % count) * size;
  return ({ index }) => {
    const at = start + index * 3;
    return glowOf(bytes[at] ?? 0, bytes[at + 1] ?? 0, bytes[at + 2] ?? 0);
  };
}
