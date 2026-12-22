<template>
  <section
    v-if="status.is_host"
    class="mb-3 flex shrink-0 flex-wrap items-center gap-2 rounded-xl border bg-card p-3 text-sm"
    :aria-label="$t('party.guest_page.host_title')"
  >
    <ShieldCheck :size="16" aria-hidden="true" />
    <span class="min-w-40 flex-1">{{
      $t("party.guest_page.host_active")
    }}</span>
    <Button
      variant="ghost"
      size="sm"
      :aria-expanded="panelOpen"
      @click="panelOpen = !panelOpen"
    >
      {{
        panelOpen
          ? $t("party.guest_page.host_hide_controls")
          : $t("party.guest_page.host_show_controls")
      }}
    </Button>
    <Button variant="ghost" size="sm" :disabled="busy" @click="lock">
      {{ $t("party.guest_page.host_leave") }}
    </Button>
    <PartyHostPanel v-if="panelOpen" :queue="queue" class="w-full" />
  </section>
  <form
    v-else-if="status.enabled && showForm"
    class="mb-3 flex shrink-0 gap-2"
    @submit.prevent="submit"
  >
    <Input
      v-model="pin"
      type="password"
      autocomplete="off"
      class="flex-1"
      :placeholder="$t('party.guest_page.host_pin')"
      :aria-label="$t('party.guest_page.host_pin')"
    />
    <Button type="submit" :disabled="!pin.trim() || busy">
      {{ $t("party.guest_page.host_unlock") }}
    </Button>
    <Button type="button" variant="ghost" @click="closeForm">
      {{ $t("close") }}
    </Button>
  </form>
  <div v-else-if="status.enabled" class="mb-1 flex shrink-0 justify-end">
    <Button variant="ghost" size="sm" @click="showForm = true">
      <Shield :size="14" aria-hidden="true" />
      {{ $t("party.guest_page.host_mode") }}
    </Button>
  </div>
</template>

<script setup lang="ts">
import PartyHostPanel from "@/components/party/PartyHostPanel.vue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { usePartyHost } from "@/composables/party/usePartyHost";
import { usePartyConfig } from "@/composables/usePartyConfig";
import type { PlayerQueue } from "@/plugins/api/interfaces";
import { $t } from "@/plugins/i18n";
import { Shield, ShieldCheck } from "@lucide/vue";
import { ref, watch } from "vue";

defineProps<{ queue: PlayerQueue | null | undefined }>();

const { config } = usePartyConfig();
const { status, busy, refresh, unlock, lock } = usePartyHost();

const showForm = ref(false);
const panelOpen = ref(false);
const pin = ref("");

const closeForm = () => {
  showForm.value = false;
  pin.value = "";
};

const submit = async () => {
  const unlocked = await unlock(pin.value);
  pin.value = "";
  if (unlocked) showForm.value = false;
};

watch(() => config.value?.host_controls_enabled, refresh, { immediate: true });
</script>
