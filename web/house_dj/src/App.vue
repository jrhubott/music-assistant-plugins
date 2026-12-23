<template>
  <main class="mx-auto w-full max-w-7xl p-4 md:p-6">
    <div
      v-if="connectionProblem === 'expired'"
      class="py-24 text-center"
      role="alert"
    >
      <h1 class="text-lg font-semibold">{{ $t("expired.title") }}</h1>
      <p class="mt-1 text-sm text-muted-foreground">
        {{ $t("expired.description") }}
      </p>
    </div>
    <div v-else-if="loadError" class="py-24 text-center" role="alert">
      <h1 class="text-lg font-semibold">{{ $t("error.title") }}</h1>
      <p class="mt-1 text-sm text-muted-foreground">{{ loadError }}</p>
      <Button class="mt-4" variant="outline" @click="start">
        {{ $t("error.retry") }}
      </Button>
    </div>
    <div v-else-if="!ready" class="flex justify-center py-24">
      <Spinner class="size-8 text-muted-foreground" />
    </div>
    <HomeView v-else />
  </main>

  <p
    v-if="ready && connectionProblem === 'offline'"
    class="fixed top-4 left-1/2 z-50 -translate-x-1/2 rounded-full border bg-popover px-4 py-2 text-sm shadow-lg"
    role="status"
  >
    {{ $t("offline") }}
  </p>
  <ConfirmDialog />
  <Toaster
    position="top-center"
    rich-colors
    :theme="isDark ? 'dark' : 'light'"
  />
</template>

<script setup lang="ts">
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import HomeView from "@/components/HomeView.vue";
import { Button } from "@/components/ui/button";
import { Toaster } from "@/components/ui/sonner";
import { Spinner } from "@/components/ui/spinner";
import { isDark } from "@/composables/useTheme";
import { errorMessage } from "@/helpers/house_dj";
import { connectionProblem, listen } from "@/plugins/api";
import { $t } from "@/plugins/i18n";
import { loadContext } from "@/plugins/session";
import { ref } from "vue";

const ready = ref(false);
const loadError = ref("");

async function start() {
  loadError.value = "";
  try {
    await loadContext();
  } catch (error) {
    loadError.value = errorMessage(error);
    return;
  }
  ready.value = true;
  listen();
}

void start();
</script>
