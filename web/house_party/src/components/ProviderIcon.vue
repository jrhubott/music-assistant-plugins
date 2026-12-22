<template>
  <LibraryBig
    v-if="domain === 'library'"
    :size="size"
    :aria-label="$t('in_library')"
  />
  <img
    v-else-if="icon"
    :src="icon"
    :width="size"
    :height="size"
    :alt="manifest?.name"
    :title="manifest?.name"
  />
</template>

<script setup lang="ts">
import { isDark } from "@/composables/useTheme";
import api from "@/plugins/api";
import { ProviderIconVariant } from "@/plugins/api/interfaces";
import { $t } from "@/plugins/i18n";
import { LibraryBig } from "@lucide/vue";
import { computed, watchEffect } from "vue";

const props = defineProps<{ domain: string; size: number }>();

// an item names the provider by its domain or by an account of it
const providerDomain = computed(
  () => api.providers[props.domain]?.domain ?? props.domain.split("--")[0],
);
const manifest = computed(() => api.providerManifests[providerDomain.value]);
const variant = computed(() => {
  const available = manifest.value?.icon_images ?? [];
  const wanted = isDark.value
    ? [ProviderIconVariant.DARK, ProviderIconVariant.DEFAULT]
    : [ProviderIconVariant.DEFAULT];
  return wanted.find((name) => available.includes(name));
});
const icon = computed(
  () => api.providerIcons[`${providerDomain.value}:${variant.value}`],
);

watchEffect(() => {
  if (variant.value) {
    void api.loadProviderIcon(providerDomain.value, variant.value);
  }
});
</script>
