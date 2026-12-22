<template>
  <main class="sign-in-problem">
    <PartyPopper :size="56" aria-hidden="true" />
    <h1>{{ $t("sign_in.title") }}</h1>
    <p>{{ $t(page === "screen" ? "sign_in.screen" : "sign_in.guest") }}</p>
    <small v-if="reason">{{ reason }}</small>
  </main>
</template>

<script setup lang="ts">
import { $t } from "@/plugins/i18n";
import { page } from "@/plugins/location";
import { PartyPopper } from "@lucide/vue";

defineProps<{
  /** What the server said, or empty when the page was opened without a link. */
  reason: string;
}>();
</script>

<style scoped>
.sign-in-problem {
  display: flex;
  height: 100%;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 1rem;
  padding: 2rem;
  text-align: center;
}

.sign-in-problem p {
  max-width: 32rem;
}

.sign-in-problem small {
  color: var(--muted-foreground);
}
</style>
