<template>
  <SignInProblem v-if="signInError !== null" :reason="signInError" />
  <template v-else-if="wasReady">
    <PartyDashboardView v-if="page === 'screen'" />
    <GuestPage v-else />
  </template>
  <div
    v-if="showConnecting"
    class="connecting"
    :class="{ 'connecting--over': wasReady }"
    role="status"
  >
    <Spinner class="size-6" />
    <span>{{ $t("login.reconnecting") }}</span>
  </div>
  <Toaster
    position="top-center"
    rich-colors
    :theme="isDark ? 'dark' : 'light'"
  />
</template>

<script setup lang="ts">
import SignInProblem from "@/components/SignInProblem.vue";
import { Toaster } from "@/components/ui/sonner";
import { Spinner } from "@/components/ui/spinner";
import { isDark } from "@/composables/useTheme";
import api, { ConnectionState } from "@/plugins/api";
import { signInError } from "@/plugins/auth";
import { $t } from "@/plugins/i18n";
import { page } from "@/plugins/location";
import { defineAsyncComponent, ref, watch } from "vue";

const PartyDashboardView = defineAsyncComponent(
  () => import("@/views/PartyDashboardView.vue"),
);
const GuestPage = defineAsyncComponent(() => import("@/views/GuestPage.vue"));

// Most drops are over before anyone notices, so they are not announced at once
const ANNOUNCE_DELAY_MS = 3000;

// The page stays up while the connection is away
const wasReady = ref(false);
const showConnecting = ref(false);
let announceTimer: ReturnType<typeof setTimeout> | undefined;

watch(
  () => api.state.value === ConnectionState.READY || signInError.value !== null,
  (settled) => {
    clearTimeout(announceTimer);
    showConnecting.value = false;
    if (api.state.value === ConnectionState.READY) wasReady.value = true;
    if (settled) return;
    announceTimer = setTimeout(() => {
      showConnecting.value = true;
    }, ANNOUNCE_DELAY_MS);
  },
  { immediate: true },
);
</script>

<style scoped>
.connecting {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.75rem;
  color: var(--muted-foreground);
}

.connecting--over {
  inset: 1rem auto auto 50%;
  transform: translateX(-50%);
  padding: 0.5rem 1rem;
  border-radius: 999px;
  background: var(--popover);
  color: var(--popover-foreground);
  box-shadow: 0 2px 12px rgb(0 0 0 / 35%);
}
</style>
