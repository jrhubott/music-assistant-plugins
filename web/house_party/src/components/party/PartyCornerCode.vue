<template>
  <!-- Small, for a corner of the TV, where nobody can tap anything -->
  <figure class="corner-code">
    <PartyQRSymbol :value="value" color="#191919" />
    <figcaption>{{ label }}</figcaption>
  </figure>
</template>

<script setup lang="ts">
import PartyQRSymbol from "@/components/party/PartyQRSymbol.vue";

defineProps<{
  value: string;
  label: string;
}>();
</script>

<style scoped>
.corner-code {
  width: var(--party-code-size);
  margin: 0;
  font-size: clamp(0.75rem, 1.9vh, 2rem);
  line-height: 1.35;
}

/* A soft tile instead of bright modules: calmer beside the lyrics, easier to
   scan than an inverted code, and it wears an OLED panel evenly */
.corner-code :deep(.qr-code) {
  width: 100%;
  height: auto;
  background: #c8c8c8;
}

.corner-code figcaption {
  margin-top: 0.4vh;
  overflow: hidden;
  text-align: center;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
