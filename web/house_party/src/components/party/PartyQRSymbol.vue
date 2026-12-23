<template>
  <svg
    class="qr-code block rounded-lg shadow-[0_2px_8px_rgba(0,0,0,0.2)]"
    :viewBox="`0 0 ${extent} ${extent}`"
    :width="size"
    :height="size"
    shape-rendering="crispEdges"
    aria-hidden="true"
  >
    <path :d="modulesPath" :fill="color" />
  </svg>
</template>

<script setup lang="ts">
import QRCode from "qrcode";
import { computed } from "vue";

const props = defineProps<{
  value: string;
  size?: number;
  color: string;
}>();

// Quiet zone around the symbol, in modules.
const QR_MARGIN = 2;

const modules = computed(() => QRCode.create(props.value).modules);
const extent = computed(() => modules.value.size + QR_MARGIN * 2);

// One 1x1 module square per dark bit; the viewBox scales it to any size, so
// resizing and recolouring stay pure attribute updates.
const modulesPath = computed(() => {
  const { size, data } = modules.value;
  let path = "";
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      if (data[y * size + x]) {
        path += `M${x + QR_MARGIN} ${y + QR_MARGIN}h1v1h-1z`;
      }
    }
  }
  return path;
});
</script>
