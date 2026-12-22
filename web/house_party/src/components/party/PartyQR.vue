<template>
  <div ref="qrContainer" class="qr-container">
    <div v-if="loading" class="qr-loading">
      <Spinner class="size-12" />
    </div>
    <div
      v-else-if="qrCodeUrl"
      class="flex flex-wrap items-start justify-center"
    >
      <!-- A phone can't scan its own screen, so the Wi-Fi code is left out there -->
      <PartyWifiQR
        v-if="wifi && showWifi"
        class="max-md:hidden"
        :wifi="wifi"
        :size="qrSize"
        :color="qrDark"
      />
      <div
        v-show="showJoinCode"
        class="qr-display"
        :style="{
          '--qr-size': qrSize + 'px',
          '--qr-color': props.qrDark,
        }"
      >
        <component
          :is="showCopyLink ? 'button' : 'div'"
          v-bind="qrCopyAttrs"
          :class="{ 'qr-link': showCopyLink }"
        >
          <PartyQRSymbol :value="qrCodeUrl" :size="qrSize" :color="qrDark" />
          <Transition name="copy-toast">
            <div
              v-if="copyFeedback"
              class="copy-bubble"
              :class="{ 'copy-bubble--error': !copySucceeded }"
            >
              <Check v-if="copySucceeded" :size="16" />
              <AlertCircle v-else :size="16" />
              {{ copyFeedback }}
            </div>
          </Transition>
        </component>
        <p
          v-if="qrText"
          :style="{ width: qrSize + 'px', textAlign: 'center' }"
          class="qr-text"
        >
          {{ qrText }}
        </p>
        <InvitationShareActions
          v-if="showCopyLink"
          ref="shareActions"
          class="qr-actions"
          variant="ghost-outline"
          :join-link="qrCodeUrl"
          :title="shareTitle"
          :description="shareDescription"
          :copy-label="$t('party.copy_link')"
          :copied-label="$t('party.link_copy_success')"
          :more-options-label="$t('party.more_share_options')"
          :share-label="$t('party.share_invitation')"
          :share-failed-message="$t('party.share_failed')"
          @copied="handleCopyResult"
        />
      </div>
    </div>
    <div v-else class="qr-error">
      <AlertCircle :size="64" />
      <p>{{ $t("party.qr_failed") }}</p>
      <p class="qr-hint">{{ $t("party.check_network") }}</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import InvitationShareActions from "@/components/InvitationShareActions.vue";
import PartyQRSymbol from "@/components/party/PartyQRSymbol.vue";
import PartyWifiQR from "@/components/party/PartyWifiQR.vue";
import { Spinner } from "@/components/ui/spinner";
import { usePartyConfig } from "@/composables/usePartyConfig";
import api from "@/plugins/api";
import { EventType, type PartyWifi } from "@/plugins/api/interfaces";
import { $t } from "@/plugins/i18n";
import { store } from "@/plugins/store";
import { AlertCircle, Check } from "@lucide/vue";
import { computed, onBeforeUnmount, onMounted, ref } from "vue";

const props = withDefaults(
  defineProps<{
    qrDark?: string;
    // Show the Wi-Fi and join codes in turn, where there is no room for both
    alternate?: boolean;
  }>(),
  {
    qrDark: "#FFFFFF",
    alternate: false,
  },
);

const emit = defineEmits<{ available: [value: boolean] }>();

const { config: partyConfig } = usePartyConfig();

const qrText = computed(
  () => partyConfig.value?.qr_text?.trim() || $t("party.qr_default_text"),
);
const showCopyLink = computed(() => partyConfig.value?.show_copy_link ?? true);
const qrCopyAttrs = computed(() =>
  showCopyLink.value
    ? {
        type: "button",
        "aria-label": $t("party.copy_link"),
        onClick: copyUrlToClipboard,
      }
    : {},
);
const shareTitle = computed(() => {
  const partyName = partyConfig.value?.party_name?.trim();
  return partyName
    ? $t("party.share_named_title", [partyName])
    : $t("party.share_title");
});
const shareDescription = computed(
  () => partyConfig.value?.qr_text?.trim() || $t("party.share_description"),
);

const qrContainer = ref<HTMLElement | null>(null);
const shareActions = ref<InstanceType<typeof InvitationShareActions> | null>(
  null,
);
const qrCodeUrl = ref<string>("");
const wifi = ref<PartyWifi | null>(null);
// Long enough to get a phone out and scan before the other code takes over.
const ALTERNATE_INTERVAL_MS = 15000;
const wifiTurn = ref(false);
const showWifi = computed(() => !props.alternate || wifiTurn.value);
const showJoinCode = computed(
  () => !wifi.value || !props.alternate || !wifiTurn.value,
);
let alternateTimer: ReturnType<typeof setInterval> | undefined;
const guestAccessEnabled = ref<boolean>(false);
const loading = ref(true);
const qrSize = ref(320);
const copyFeedback = ref<string>("");
const copySucceeded = ref(false);
let copyFeedbackTimeout: ReturnType<typeof setTimeout> | undefined;
let resizeObserver: ResizeObserver | null = null;
let unsubProviders: (() => void) | undefined;
let unsubCoreState: (() => void) | undefined;
let unmounted = false;

function copyUrlToClipboard() {
  void shareActions.value?.copyLink();
}

function handleCopyResult(success: boolean) {
  copySucceeded.value = success;
  copyFeedback.value = success
    ? $t("party.link_copy_success")
    : $t("party.link_copy_fail");
  if (copyFeedbackTimeout) clearTimeout(copyFeedbackTimeout);
  copyFeedbackTimeout = setTimeout(() => {
    copyFeedback.value = "";
  }, 2000);
}

onMounted(async () => {
  if (props.alternate) {
    alternateTimer = setInterval(() => {
      wifiTurn.value = !wifiTurn.value;
    }, ALTERNATE_INTERVAL_MS);
  }
  await generateQRCode();
  if (unmounted) return;

  // Set up ResizeObserver to regenerate QR code when container size changes
  if (qrContainer.value) {
    resizeObserver = new ResizeObserver(() => {
      qrSize.value = calculateQRSize();
    });
    resizeObserver.observe(qrContainer.value);
  }

  // Subscribe to PROVIDERS_UPDATED to detect when party provider is
  // loaded/unloaded. Config refresh is handled by the composable automatically.
  unsubProviders = api.subscribe(EventType.PROVIDERS_UPDATED, async () => {
    if (store.enabledPlugins.has("house_party")) {
      await generateQRCode();
    } else {
      guestAccessEnabled.value = false;
      qrCodeUrl.value = "";
      emit("available", false);
    }
  });
  // Subscribe to CORE_STATE_UPDATED to detect when remote access is toggled,
  // which changes the party join URL between local and remote.
  unsubCoreState = api.subscribe(EventType.CORE_STATE_UPDATED, async () => {
    if (store.enabledPlugins.has("house_party")) {
      await generateQRCode();
    }
  });
});

onBeforeUnmount(() => {
  unmounted = true;
  clearInterval(alternateTimer);
  if (copyFeedbackTimeout) clearTimeout(copyFeedbackTimeout);
  resizeObserver?.disconnect();
  unsubProviders?.();
  unsubCoreState?.();
});

function calculateQRSize() {
  if (!qrContainer.value) return 320;
  const containerWidth = qrContainer.value.clientWidth;
  const containerHeight = qrContainer.value.clientHeight;
  // Use the smaller dimension, leaving room for the text and sharing controls.
  // Two codes side by side each get half the width, less their own padding.
  const availableSize =
    wifi.value && !props.alternate
      ? Math.min(containerWidth / 2 - 40, containerHeight - 180)
      : Math.min(containerWidth, containerHeight) - 180;
  // Clamp between 160 and 1024 for usability (supports 4K displays)
  return Math.max(160, Math.min(1024, availableSize));
}

// The join code must still show when the Wi-Fi details can't be read.
async function fetchWifi(): Promise<PartyWifi | null> {
  try {
    return (await api.sendCommand("house_party/wifi")) as PartyWifi | null;
  } catch (error) {
    console.error("Failed to get the guest Wi-Fi:", error);
    return null;
  }
}

async function generateQRCode() {
  loading.value = true;
  try {
    const url = (await api.sendCommand("house_party/url")) as string | null;

    guestAccessEnabled.value = !!url;

    if (!url) {
      qrCodeUrl.value = "";
      return;
    }

    wifi.value = await fetchWifi();
    // Setting the URL is enough — the symbol is derived from it.
    qrCodeUrl.value = url;
    qrSize.value = calculateQRSize();
  } catch (error) {
    console.error("Failed to generate QR code:", error);
    guestAccessEnabled.value = false;
    qrCodeUrl.value = "";
  } finally {
    loading.value = false;
    emit("available", guestAccessEnabled.value);
  }
}
</script>

<style scoped>
.qr-container {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
}

.qr-display {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  gap: 0.5rem;
  padding: 1rem;
  padding-bottom: 0.5rem;
}

.qr-link {
  position: relative;
  display: block;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  cursor: pointer;
  transition:
    transform 0.2s ease,
    opacity 0.2s ease;
}

.qr-link:hover {
  transform: scale(1.05);
  opacity: 0.9;
}

.qr-link:focus-visible {
  outline: 3px solid var(--qr-color);
  outline-offset: 4px;
}

.qr-text {
  margin: 0;
}

.qr-actions {
  margin-top: 0.25rem;
}

.qr-actions :deep([data-slot="button"]) {
  background: rgba(127, 127, 127, 0.12);
  color: var(--qr-color);
}

.qr-actions :deep([data-slot="button"]:hover) {
  background: rgba(127, 127, 127, 0.28);
  color: var(--qr-color);
}

.copy-bubble {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: black;
  color: white;
  font-size: 0.9rem;
  font-weight: 600;
  border-radius: 8px;
  white-space: nowrap;
  pointer-events: none;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.4);
}

.copy-bubble--error {
  background: #991b1b;
}

.copy-toast-enter-active {
  transition: all 0.2s ease-out;
}

.copy-toast-leave-active {
  transition: all 0.3s ease-in;
}

.copy-toast-enter-from {
  opacity: 0;
  transform: translate(-50%, -50%) scale(0.8);
}

.copy-toast-leave-to {
  opacity: 0;
  transform: translate(-50%, -50%) scale(0.8);
}

.qr-error {
  text-align: center;
  opacity: 0.6;
}

.qr-error p {
  margin-top: 0.5rem;
  color: rgba(255, 100, 100, 0.8);
}

.qr-hint {
  font-size: 0.75rem;
  margin-top: 0.25rem !important;
  opacity: 0.7;
}
</style>
