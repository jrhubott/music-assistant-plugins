<template>
  <div
    class="flex flex-col items-center gap-2 p-4 pb-2"
    data-testid="party-wifi-qr"
  >
    <PartyQRSymbol :value="wifi.qr_data" :size="size" :color="color" />
    <p class="m-0 text-center break-words" :style="{ width: `${size}px` }">
      {{ $t("party.wifi_qr_text") }}
      <strong class="block">{{ wifi.name }}</strong>
    </p>
  </div>
</template>

<script setup lang="ts">
import { $t } from "@/plugins/i18n";
import PartyQRSymbol from "@/components/party/PartyQRSymbol.vue";
import type { PartyWifi } from "@/plugins/api/interfaces";

defineProps<{
  wifi: PartyWifi;
  size: number;
  color: string;
}>();
</script>
