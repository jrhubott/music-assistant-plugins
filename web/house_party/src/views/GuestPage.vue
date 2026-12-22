<template>
  <div class="guest-page">
    <header>
      <span class="truncate font-semibold">
        {{ config?.party_name || "House Party" }}
      </span>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        :aria-label="$t('settings.theme.label')"
        @click="toggleTheme"
      >
        <component :is="isDark ? Sun : Moon" class="size-5" />
      </Button>
    </header>
    <main>
      <PartyGuestView />
    </main>
  </div>
</template>

<script setup lang="ts">
import { Button } from "@/components/ui/button";
import { usePartyConfig } from "@/composables/usePartyConfig";
import { useReloadOnUpdate } from "@/composables/useReloadOnUpdate";
import { isDark, toggleTheme } from "@/composables/useTheme";
import { $t } from "@/plugins/i18n";
import PartyGuestView from "@/views/PartyGuestView.vue";
import { Moon, Sun } from "@lucide/vue";

const { config } = usePartyConfig();
useReloadOnUpdate();
</script>

<style scoped>
.guest-page {
  display: flex;
  height: 100%;
  flex-direction: column;
  padding: var(--device-inset-top) var(--device-inset-right)
    var(--device-inset-bottom) var(--device-inset-left);
}

header {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  padding: 0.25rem 0.75rem;
  border-bottom: 1px solid var(--border);
}

main {
  flex: 1;
  min-height: 0;
}
</style>
