<template>
  <div
    :class="[
      'party-view',
      { 'party-view--tips': showTipBar, 'party-view--shifted': antiBurnIn },
    ]"
    :style="[
      gradientBackgroundStyle,
      { '--shift-x': `${shift.x}px`, '--shift-y': `${shift.y}px` },
    ]"
  >
    <!-- Blurred album art background: separate element so the browser can cache the texture -->
    <div
      v-if="albumArtUrl"
      class="background-image"
      :style="{ backgroundImage: `url(${albumArtUrl})` }"
    ></div>
    <!-- Access Error -->
    <div v-if="accessError" class="party-content access-error-content">
      <div class="access-error">
        <Speaker :size="80" class="text-destructive" />
        <h2 class="access-error-title">
          {{ accessErrorTitle }}
        </h2>
        <p class="access-error-message">
          {{ accessErrorDetail }}
        </p>
      </div>
    </div>

    <div
      v-else
      :class="[
        'party-content',
        {
          'party-content--karaoke': karaokeMode,
          'party-content--album-art': !!albumArtUrl,
          'party-content--light-text': useLightChrome,
          'party-content--leaderboard': hasLeaderboard,
          'party-content--swapped': swapped,
        },
      ]"
      :style="{ '--party-leaderboard-space': `${leaderboardSpace}px` }"
    >
      <!-- Topbar -->
      <div
        data-testid="party-topbar"
        :class="[
          'absolute top-0 left-0 right-0 z-10 flex items-center justify-between gap-3 px-4 py-2',
          { 'flex-row-reverse': swapped },
        ]"
        style="background: transparent"
      >
        <!-- Party name: left, or right while the anti burn-in swap is on -->
        <span
          class="font-semibold select-none truncate min-w-0"
          :style="{
            color: chromeTextColor,
            fontSize: 'clamp(0.85rem, 1.5vw, 1.5rem)',
          }"
        >
          {{ partyName }}
        </span>

        <!-- Controls: opposite the party name -->
        <div class="flex items-center gap-2 shrink-0">
          <!-- Guest access badge sits ahead of the icon cluster -->
          <template v-if="!isFullscreen && !justUs && !screenOptions.hideCodes">
            <Badge v-if="qrAvailable" variant="warning">
              <WifiIcon :size="11" />
              <span class="max-md:sr-only">
                {{ $t("party.guest_access_enabled") }}
              </span>
            </Badge>
            <Badge v-else variant="info">
              <WifiOff :size="11" />
              <span class="max-md:sr-only">
                {{ $t("party.guest_access_disabled") }}
              </span>
            </Badge>
          </template>

          <Button
            v-if="showJustUsButton"
            variant="ghost-icon"
            size="icon-sm"
            :aria-label="justUsLabel"
            :aria-pressed="justUs"
            :title="justUsLabel"
            @click="toggleJustUs"
          >
            <QrCode v-if="justUs" class="size-[13px]" />
            <House v-else class="size-[13px]" />
          </Button>

          <!-- Fullscreen: minimize button -->
          <Button
            v-if="showMinimizeButton"
            variant="ghost-icon"
            size="icon-sm"
            :aria-label="$t('tooltip.exit_fullscreen')"
            @click="goFullscreen(false)"
          >
            <Minimize2 class="size-[13px]" />
          </Button>

          <!-- Non-fullscreen: actions -->
          <Button
            v-if="!isFullscreen && !antiBurnIn"
            variant="ghost-icon"
            size="icon-sm"
            :aria-label="$t('tooltip.enter_fullscreen')"
            :title="$t('tooltip.enter_fullscreen')"
            @click="goFullscreen(true)"
          >
            <Maximize2 class="size-[13px]" />
          </Button>
        </div>
      </div>
      <!-- Karaoke Mode: lyrics above, then in a row the Wi-Fi code, the track stack
           and the tile that the leaderboard shares with the party code -->
      <template v-if="karaokeMode">
        <div v-show="codesShown" class="karaoke-qr">
          <PartyQR
            wifi-only
            @available="qrAvailable = $event"
            @join-url="joinUrl = $event"
          />
        </div>

        <div
          :class="[
            'karaoke-lyrics',
            { 'karaoke-lyrics--reactions': partyConfig?.enable_reactions },
          ]"
        >
          <LyricsViewer
            :media-item="store.curQueueItem?.media_item"
            :position="lyricsElapsedTime"
            :stream-details="store.curQueueItem?.streamdetails"
            :lyrics="currentLyrics.plain"
            :lrc-lyrics="currentLyrics.synced"
            :anticipation="10"
            :highlight-ahead="highlightAhead"
            :offset="lyricsOffset"
            :word-highlight="wordHighlight"
            break-cue
          />
        </div>

        <div class="karaoke-track-stack">
          <div v-if="queueEmpty" class="empty-state empty-state--karaoke">
            <Music :size="60" class="empty-icon" />
            <h2 class="empty-title">
              {{
                codesShown
                  ? $t("party.empty_queue_message")
                  : $t("party.nothing_playing")
              }}
            </h2>
          </div>
          <TransitionGroup
            v-else
            name="track-slide"
            tag="div"
            class="track-list track-list--karaoke"
          >
            <PartyTrackCard
              v-for="item in visibleItems"
              :key="item.queue_item_id"
              :queue-item="item"
              :position="getPosition(item)"
              :is-playing="isPlaying"
              :request-badge-color="requestBadgeColor"
              :boost-badge-color="boostBadgeColor"
              :force-white-text="useLightChrome"
            />
          </TransitionGroup>
        </div>
      </template>

      <!-- Normal Mode -->
      <!-- on a phone it fills the space between the top bar and "Powered by" and scrolls -->
      <div
        v-else
        class="contents [@media(max-width:768px)]:absolute [@media(max-width:768px)]:top-12 [@media(max-width:768px)]:right-2 [@media(max-width:768px)]:bottom-[max(calc(var(--party-edge)+2rem),var(--party-leaderboard-space))] [@media(max-width:768px)]:left-2 [@media(max-width:768px)]:flex [@media(max-width:768px)]:flex-col [@media(max-width:768px)]:gap-1 [@media(max-width:768px)]:overflow-y-auto"
      >
        <!-- QR Code and Lyrics -->
        <div
          v-show="codesShown || displayLyrics"
          :class="[
            'qr-section',
            {
              'qr-section--with-lyrics': displayLyrics,
              'qr-section--lyrics-only': displayLyrics && !codesShown,
            },
          ]"
        >
          <div
            v-show="codesShown"
            class="qr-wrapper"
            :style="swapped && displayLyrics ? { order: 1 } : undefined"
          >
            <PartyQR :qr-dark="qrDarkColor" @available="qrAvailable = $event" />
          </div>
          <div
            v-if="displayLyrics"
            :class="['lyrics-section', { 'lyrics-section--full': !codesShown }]"
          >
            <LyricsViewer
              :media-item="store.curQueueItem?.media_item"
              :position="lyricsElapsedTime"
              :stream-details="store.curQueueItem?.streamdetails"
              :lyrics="currentLyrics.plain"
              :lrc-lyrics="currentLyrics.synced"
              :highlight-ahead="highlightAhead"
              :offset="lyricsOffset"
              :text-color="lyricsTextColor"
              :word-highlight="wordHighlight"
              break-cue
            />
          </div>
        </div>

        <!-- Track Stack or Empty State -->
        <div class="track-stack" :style="swapped ? { order: -1 } : undefined">
          <!-- Empty State: with guest access, invite guests to pick the first song -->
          <div v-if="queueEmpty && codesShown" class="empty-state">
            <h2 class="empty-title">
              {{ $t("party.empty_queue_title") }}
            </h2>
            <p class="empty-message">
              {{ $t("party.empty_queue_message") }}
            </p>
          </div>
          <div v-else-if="queueEmpty" class="empty-state">
            <Music :size="120" class="empty-icon" />
            <h2 class="empty-title">
              {{ $t("party.nothing_playing") }}
            </h2>
            <p class="empty-message">
              {{ $t("party.get_started") }}
            </p>
          </div>

          <!-- Track List -->
          <TransitionGroup
            v-else
            name="track-slide"
            tag="div"
            class="track-list"
          >
            <PartyTrackCard
              v-for="item in visibleItems"
              :key="item.queue_item_id"
              :queue-item="item"
              :position="getPosition(item)"
              :is-playing="isPlaying"
              :request-badge-color="requestBadgeColor"
              :boost-badge-color="boostBadgeColor"
              :force-white-text="useLightChrome"
            />
          </TransitionGroup>
        </div>
      </div>
    </div>
    <PartyTipCaption
      v-if="showTipBar"
      :tips="tips"
      :light-text="useLightChrome"
    />
    <!-- Reactions, request animations and the leaderboard -->
    <PartyScreenExtras
      v-if="!accessError"
      :party-instance-id="partyInstanceId"
      :light-text="useLightChrome"
      :request-badge-color="requestBadgeColor"
      :boost-badge-color="boostBadgeColor"
      :swapped="swapped"
      :karaoke="karaokeMode"
      :join-url="tileJoinUrl"
      @leaderboard-space="leaderboardSpace = $event"
    />
  </div>
</template>

<script setup lang="ts">
import { $t } from "@/plugins/i18n";
import LyricsViewer from "@/components/LyricsViewer.vue";
import PartyQR from "@/components/party/PartyQR.vue";
import PartyTipCaption from "@/components/party/PartyTipCaption.vue";
import PartyScreenExtras from "@/components/party/PartyScreenExtras.vue";
import PartyTrackCard from "@/components/party/PartyTrackCard.vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useLyricsElapsedTime } from "@/composables/lyrics/useLyricsElapsedTime";
import { useAntiBurnIn } from "@/composables/party/useAntiBurnIn";
import { usePartyConfig } from "@/composables/usePartyConfig";
import { useReloadOnUpdate } from "@/composables/useReloadOnUpdate";
import { partyTips } from "@/helpers/party_tips";
import { findPlayer, followGroup } from "@/helpers/screen_player";
import {
  type ImageColorPalette,
  getMediaItemImage,
  getMediaItemImageUrl,
  paletteFromServer,
} from "@/helpers/utils";
import api from "@/plugins/api";
import {
  type EventMessage,
  EventType,
  MediaType,
  PlaybackState,
  type QueueItem,
  type Track,
} from "@/plugins/api/interfaces";
import { screenOptions } from "@/plugins/location";
import { store } from "@/plugins/store";
import {
  House,
  Maximize2,
  Minimize2,
  Music,
  QrCode,
  Speaker,
  WifiIcon,
  WifiOff,
} from "@lucide/vue";
import { useIdle, useMediaQuery } from "@vueuse/core";
import Color from "color";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { isDark } from "@/composables/useTheme";

const {
  config: partyConfig,
  loaded: configLoaded,
  fetchConfig,
} = usePartyConfig();
useReloadOnUpdate();

// Set by the unmount hook, so the async work below can tell that the view it
// belongs to is gone before it acts on a result.
let unmounted = false;

const { player: screenPlayer } = screenOptions;

const refreshPartyPlayer = async () => {
  // the link of this screen names its player
  if (screenPlayer) return;
  let partyPlayerId: string | null;
  try {
    partyPlayerId = await api.sendCommand<string | null>("house_party/player");
  } catch (error) {
    // The party plugin loads a few seconds after the server starts accepting
    // connections; PROVIDERS_UPDATED brings us back here once it has.
    console.error("Failed to fetch party player:", error);
    return;
  }
  // Leaving the view mid-request would otherwise hand the whole app the party
  // player, over whatever the next route picked.
  if (unmounted) return;
  accessError.value = "";
  if (partyPlayerId) {
    store.activePlayerId = partyPlayerId;
    if (!api.players[partyPlayerId]) {
      accessError.value = "no_access";
    }
  }
};

// The player that the link names, or its group while it plays in one. It can join
// or leave a group, or show up after the server has started.
const linkedPlayer = computed(() => {
  if (!screenPlayer) return undefined;
  const player = findPlayer(api.players, screenPlayer);
  return player && followGroup(api.players, player);
});

const qrAvailable = ref(true); // Optimistic default; PartyQR emits false if guest access disabled
// Just Us Mode leaves everything for guests off the screen
const justUs = computed(() => partyConfig.value?.just_us ?? false);
// Not before the config is there, or the codes would flash up in Just Us Mode
const codesShown = computed(
  () =>
    qrAvailable.value &&
    configLoaded.value &&
    !justUs.value &&
    !screenOptions.hideCodes,
);
const displayLyrics = computed(() => karaokeMode.value); // Lyrics shown whenever karaoke mode is on
const joinUrl = ref("");
// A phone can't scan its own screen
const isPhone = useMediaQuery("(max-width: 768px)");
const tileJoinUrl = computed(() =>
  karaokeMode.value && codesShown.value && !isPhone.value ? joinUrl.value : "",
);
const leaderboardSpace = ref(0); // px the corner leaderboard takes from the bottom
const hasLeaderboard = computed(() => leaderboardSpace.value > 0);
const karaokeMode = ref(false); // Whether karaoke mode layout is active
const highlightAhead = ref(true); // Whether lyric highlight finishes at LRC time
const wordHighlight = computed(() => partyConfig.value?.word_highlight ?? true);
// The configured lyrics delay, in milliseconds, holds the lyrics back to match
// speakers that play late; LyricsViewer takes it as a seconds offset forward.
const MS_PER_SECOND = 1000;
const lyricsOffset = computed(() => {
  const delayMs = partyConfig.value?.lyrics_delay ?? 0;
  return delayMs ? -delayMs / MS_PER_SECOND : 0;
});
const antiBurnIn = ref(false);
const accessError = ref("");
const accessErrorTitle = computed(() =>
  screenPlayer
    ? $t("party.player_not_found", { player: screenPlayer })
    : $t("party.no_player_access"),
);
const accessErrorDetail = computed(() =>
  $t(
    screenPlayer
      ? "party.player_not_found_detail"
      : "party.no_player_access_detail",
  ),
);
if (screenPlayer) {
  watch(
    () => linkedPlayer.value?.player_id,
    (playerId) => {
      store.activePlayerId = playerId;
      accessError.value = playerId ? "" : "not_found";
    },
    { immediate: true },
  );
}
// Badge colors (hex values from config)
const requestBadgeColor = ref("");
const boostBadgeColor = ref("");
const isFullscreen = ref(false);
const showMinimizeButton = computed(
  () => isFullscreen.value && !hideBackButton.value && !antiBurnIn.value,
);
const darkBackground = computed(() => !!albumArtUrl.value);
const gradientNeedsLightText = computed(() => {
  if (darkBackground.value) return false;
  const coverImageColorCode = isDark.value
    ? colorPalette.value.darkColor || "#1a1a1a"
    : colorPalette.value.lightColor || "#f5f5f5";
  const bgColor = Color(coverImageColorCode);
  return Color("white").contrast(bgColor) >= Color("black").contrast(bgColor);
});
const useLightChrome = computed(
  () => darkBackground.value || gradientNeedsLightText.value,
);
const chromeTextColor = computed(() =>
  useLightChrome.value ? "#FFFFFF" : "rgba(var(--rgb-on-surface), 0.9)",
);
const qrDarkColor = computed(() =>
  useLightChrome.value ? "#FFFFFF" : "#000000",
);

const partyName = computed(
  () =>
    screenOptions.title ??
    (justUs.value ? null : (partyConfig.value?.party_name ?? null)),
);
const hideBackButton = computed(
  () => partyConfig.value?.hide_back_button ?? false,
);
// The button is there only while someone is at the screen, and not where guests
// can reach it. A screen without guests would not show what it does.
const JUST_US_BUTTON_MS = 5000;
const { idle: nobodyThere } = useIdle(JUST_US_BUTTON_MS, {
  initialState: true,
  events: ["mousemove", "mousedown", "touchstart", "keydown"],
  listenForVisibilityChange: false,
});
const showJustUsButton = computed(
  () =>
    !!partyConfig.value &&
    !hideBackButton.value &&
    !screenOptions.hideGuests &&
    !nobodyThere.value,
);
const justUsLabel = computed(() =>
  $t(justUs.value ? "party.just_us_off" : "party.just_us_on"),
);
const toggleJustUs = async () => {
  try {
    // the server answers with an event that updates the config on every screen
    await api.sendCommand("house_party/just_us", { enabled: !justUs.value });
  } catch (error) {
    // the reason is shown already
    console.error("Failed to switch Just Us Mode:", error);
  }
};
const partyInstanceId = computed(
  () =>
    Object.values(api.providers).find((p) => p.domain === "house_party")
      ?.instance_id,
);

const goFullscreen = (fullscreen: boolean) => {
  isFullscreen.value = fullscreen;
  if (fullscreen) {
    document.documentElement.requestFullscreen?.();
  } else if (document.fullscreenElement) {
    document.exitFullscreen?.();
  }
};

// Follow along when user exits browser fullscreen via Escape
const onFullscreenChange = () => {
  if (!document.fullscreenElement && isFullscreen.value) {
    isFullscreen.value = false;
  }
};
onMounted(() => {
  if (typeof document !== "undefined") {
    document.addEventListener("fullscreenchange", onFullscreenChange);
  }
});
onBeforeUnmount(() => {
  if (typeof document !== "undefined") {
    document.removeEventListener("fullscreenchange", onFullscreenChange);
  }
});

// Compact mode: hide previous tracks on small screens to reclaim space
const compactQuery = window.matchMedia(
  "(max-width: 768px), (max-width: 1024px) and (orientation: portrait)",
);
const isCompact = ref(compactQuery.matches);
const handleCompactChange = (e: MediaQueryListEvent) => {
  isCompact.value = e.matches;
};
compactQuery.addEventListener("change", handleCompactChange);
onBeforeUnmount(() => {
  compactQuery.removeEventListener("change", handleCompactChange);
});

// The track cards show the queue's position, so their play state comes from
// the queue too.
const isPlaying = computed(
  () => store.activePlayerQueue?.state === PlaybackState.PLAYING,
);
const { swapped, shift } = useAntiBurnIn(
  antiBurnIn,
  isPlaying,
  computed(() => store.curQueueItem?.queue_item_id),
);

// Queue items state
const queueItems = ref<QueueItem[]>([]);
const lastFetchedOffset = ref<number>(0);

// Lyrics state
const currentLyrics = ref<{ plain: string | null; synced: string | null }>({
  plain: null,
  synced: null,
});

const fetchLyrics = async () => {
  currentLyrics.value = { plain: null, synced: null };

  const mediaItem = store.curQueueItem?.media_item;
  if (!mediaItem || mediaItem.media_type !== MediaType.TRACK) return;

  const track = mediaItem as Track;
  const existingPlain = track.metadata.lyrics?.trim() || null;
  const existingSynced = track.metadata.lrc_lyrics?.trim() || null;

  if (existingPlain || existingSynced) {
    currentLyrics.value = { plain: existingPlain, synced: existingSynced };
    return;
  }

  try {
    const [lyrics, lrcLyrics] = await api.getTrackLyrics(track);
    currentLyrics.value = { plain: lyrics, synced: lrcLyrics };
    if (lyrics || lrcLyrics) {
      track.metadata = {
        ...track.metadata,
        ...(lyrics && { lyrics }),
        ...(lrcLyrics && { lrc_lyrics: lrcLyrics }),
      };
    }
  } catch (error) {
    console.error("Failed to fetch track lyrics:", error);
  }
};

const lyricsEnabled = computed(() => karaokeMode.value);
const lyricsTextColor = computed(() =>
  albumArtUrl.value ? "#FFFFFF" : isDark.value ? "#FFFFFF" : "#000000",
);
const { elapsedTime: lyricsElapsedTime } = useLyricsElapsedTime(lyricsEnabled);

const colorPalette = computed<ImageColorPalette>(() =>
  paletteFromServer(store.activePlayer?.current_media?.palette),
);

// Single list of visible items for the unified TransitionGroup
const visibleItems = computed(() => {
  if (!store.activePlayerQueue) return [];
  const currentIndex = store.activePlayerQueue.current_index || 0;
  const offset = lastFetchedOffset.value;

  // Karaoke mode: current + next only; compact: current + 2 next; normal: 2 prev + current + 2 next
  const isKaraokeCompact = karaokeMode.value && isCompact.value;
  const isKaraoke = karaokeMode.value && !isCompact.value;
  const startDelta = isCompact.value || karaokeMode.value ? 0 : -2;
  const count = isKaraokeCompact ? 1 : isKaraoke ? 2 : isCompact.value ? 3 : 5;
  const items: QueueItem[] = [];

  for (let i = 0; i < count; i++) {
    const queuePosition = currentIndex + startDelta + i;
    const relativeIdx = queuePosition - offset;

    if (relativeIdx >= 0 && relativeIdx < queueItems.value.length) {
      const item = queueItems.value[relativeIdx];
      if (item) {
        items.push(item);
      }
    }
  }

  return items;
});

const queueEmpty = computed(
  () => !store.curQueueItem && !visibleItems.value.length,
);
const tips = computed(() =>
  partyTips(partyConfig.value, codesShown.value, queueEmpty.value),
);
const showTipBar = computed(() => !accessError.value && tips.value.length > 0);

// Helper to compute position for each item
const getPosition = (item: QueueItem) => {
  if (!store.activePlayerQueue) return "current";
  const currentIndex = store.activePlayerQueue.current_index || 0;
  const offset = lastFetchedOffset.value;

  // Find the queue position of this item
  const relativeIdx = queueItems.value.findIndex(
    (q) => q?.queue_item_id === item.queue_item_id,
  );

  if (relativeIdx === -1) return "current";

  const queuePosition = offset + relativeIdx;
  const delta = queuePosition - currentIndex;

  if (delta === -2) return "previous-2";
  if (delta === -1) return "previous-1";
  if (delta === 0) return "current";
  if (delta === 1) return "next-1";
  if (delta === 2) return "next-2";

  return "current";
};

// Queue data fetching with identity preservation
const fetchQueueItems = async (force = false) => {
  if (!store.activePlayerQueue) {
    queueItems.value = [];
    lastFetchedOffset.value = 0;
    return;
  }

  const currentIndex = store.activePlayerQueue.current_index || 0;
  const offset = Math.max(0, currentIndex - 2);
  // Fetch 6 items: 2 previous + current + 2 next + 1 buffer for smooth transitions
  const limit = 6;

  // Only fetch if we've moved outside our current buffer (unless forced)
  // Check if current position is still within our fetched range
  const isWithinBuffer =
    queueItems.value.length > 0 &&
    currentIndex >= lastFetchedOffset.value &&
    currentIndex < lastFetchedOffset.value + queueItems.value.length - 2;

  if (!force && isWithinBuffer) {
    return;
  }

  const queueId = store.activePlayerQueue.queue_id;
  try {
    const newItems = await api.getPlayerQueueItems(queueId, limit, offset);
    // the screen went on to another queue, which gets its own items
    if (store.activePlayerQueue?.queue_id !== queueId) return;

    // Preserve object identity for items that haven't changed
    // This is critical for Vue's transition system to detect moves vs add/remove
    const merged: QueueItem[] = [];
    for (let i = 0; i < newItems.length; i++) {
      const newItem = newItems[i];
      // Find if this item already exists in our current array
      const existing = queueItems.value.find(
        (item) => item?.queue_item_id === newItem?.queue_item_id,
      );
      if (existing) {
        // Merge all new fields into the existing object to keep data fresh
        Object.assign(existing, newItem);
        merged.push(existing);
      } else {
        merged.push(newItem);
      }
    }

    queueItems.value = merged;
    lastFetchedOffset.value = offset;
  } catch (error) {
    console.error("Failed to fetch queue items:", error);
    queueItems.value = [];
    lastFetchedOffset.value = 0;
  }
};

// Album art URL for the blurred background element. Resolved the same way as
// the track cards, so a radio stream blurs its live artwork rather than the
// station logo sitting on the queue item.
const albumArtUrl = computed(() => {
  const img = getMediaItemImage(store.curQueueItem);
  return img ? getMediaItemImageUrl(img) || "" : "";
});

// Gradient background style (used when album art is disabled, or as fallback)
// oxlint false positive: every code path returns (early `{}` + final object),
// which ESLint's vue/return-in-computed-property correctly accepts.
// oxlint-disable-next-line vue/return-in-computed-property
const gradientBackgroundStyle = computed(() => {
  // When using album art, the .background-image element handles visuals
  if (albumArtUrl.value) {
    return {};
  }

  const LIGHT_TEXT_COLOR = Color("white");
  const DARK_TEXT_COLOR = Color("black");
  const MIN_CONTRAST = 5;
  const ADJUSTMENT_INCREMENT = 0.05;

  const coverImageColorCode = isDark.value
    ? colorPalette.value.darkColor || "#1a1a1a"
    : colorPalette.value.lightColor || "#f5f5f5";

  let bgColor = Color(coverImageColorCode);

  const lightContrast = LIGHT_TEXT_COLOR.contrast(bgColor);
  const darkContrast = DARK_TEXT_COLOR.contrast(bgColor);

  const isLight = lightContrast >= darkContrast;
  let contrast = Math.max(lightContrast, darkContrast);

  if (contrast < MIN_CONTRAST) {
    let adjustment = ADJUSTMENT_INCREMENT;

    while (contrast < MIN_CONTRAST && adjustment <= 0.5) {
      if (isLight) {
        bgColor = bgColor.darken(ADJUSTMENT_INCREMENT);
      } else {
        bgColor = bgColor.lighten(ADJUSTMENT_INCREMENT);
      }

      contrast = isLight
        ? LIGHT_TEXT_COLOR.contrast(bgColor)
        : DARK_TEXT_COLOR.contrast(bgColor);
      adjustment += ADJUSTMENT_INCREMENT;
    }
  }

  return {
    background: `linear-gradient(135deg, ${bgColor.hex()} 0%, ${bgColor.darken(0.2).hex()} 100%)`,
    transition: "background 0.8s ease-in-out",
  };
});

// Screen Wake Lock to prevent display from sleeping
let wakeLock: WakeLockSentinel | null = null;

const requestWakeLock = async () => {
  if ("wakeLock" in navigator) {
    try {
      const sentinel = await navigator.wakeLock.request("screen");
      // The request can outlive the view, and the unmount hook has no way to
      // reach a sentinel that did not exist while it ran.
      if (unmounted) {
        sentinel.release();
        return;
      }
      wakeLock = sentinel;
      sentinel.addEventListener("release", () => {
        console.debug("Wake lock released");
        wakeLock = null;
        // Re-acquire wake lock if document is still visible
        // This handles cases where the system releases it unexpectedly
        if (!unmounted && document.visibilityState === "visible") {
          requestWakeLock();
        }
      });
      console.debug("Wake lock acquired");
    } catch (err) {
      console.debug("Wake lock request failed:", err);
    }
  }
};

const handleVisibilityChange = () => {
  if (document.visibilityState === "visible" && !wakeLock) {
    // Re-acquire wake lock when page becomes visible again
    requestWakeLock();
  }
};

// Lifecycle and event subscriptions
// onMounted subscribes after its awaits, where the component is no longer the
// active instance and onBeforeUnmount would be a no-op, so the subscriptions
// are collected here for the unmount hook registered at setup level.
const unsubscribers: Array<() => void> = [];

onMounted(async () => {
  // Registered before the first await, so that leaving the view while one is
  // still pending cannot attach the listener after the unmount hook has
  // already removed it.
  document.addEventListener("visibilitychange", handleVisibilityChange);

  // Subscribed before the first request as well, so that one failing or being
  // slow cannot leave the screen without updates.

  // Subscribe to queue item updates
  unsubscribers.push(
    api.subscribe(EventType.QUEUE_ITEMS_UPDATED, (evt: EventMessage) => {
      if (evt.object_id !== store.activePlayerQueue?.queue_id) return;
      // Force refetch when items are added/removed (e.g., Play Next)
      // This ensures the view updates even if we're "within buffer"
      fetchQueueItems(true);
    }),
  );

  // Subscribe to queue updates (for index changes)
  unsubscribers.push(
    api.subscribe(EventType.QUEUE_UPDATED, (evt: EventMessage) => {
      if (evt.object_id !== store.activePlayerQueue?.queue_id) return;
      // Don't force refetch for index changes - let buffer optimization work
      fetchQueueItems();
    }),
  );

  // Subscribe to provider updates to detect party player config changes
  unsubscribers.push(
    api.subscribe(EventType.PROVIDERS_UPDATED, async () => {
      await refreshPartyPlayer();
      if (!unmounted) fetchQueueItems(true);
    }),
  );

  // Re-resolve party player when a different queue starts playing (auto mode)
  unsubscribers.push(
    api.subscribe(EventType.QUEUE_UPDATED, async (evt: EventMessage) => {
      if (screenPlayer) return;
      if (evt.object_id !== store.activePlayerQueue?.queue_id) {
        const updatedQueue = api.queues[evt.object_id as string];
        if (updatedQueue?.state === PlaybackState.PLAYING) {
          await refreshPartyPlayer();
          if (!unmounted) fetchQueueItems(true);
        }
      }
    }),
  );

  // Request wake lock to keep screen on
  await requestWakeLock();

  // Set active player from party config (needed when opened in a new tab
  // where the Default layout's player selection logic doesn't run)
  await refreshPartyPlayer();

  // Fetch party configuration via shared composable
  const config = await fetchConfig();

  // Leaving the view while the awaits above are still in flight runs the
  // unmount hook first, so there is nothing left to set up.
  if (unmounted) return;

  if (config) {
    if (config.karaoke_mode !== undefined) {
      karaokeMode.value = config.karaoke_mode;
    }
    if (config.highlight_ahead !== undefined) {
      highlightAhead.value = config.highlight_ahead;
    }
    requestBadgeColor.value = config.request_badge_color ?? "#2196F3";
    boostBadgeColor.value = config.boost_badge_color ?? "#FF5722";
    antiBurnIn.value = config.anti_burn_in ?? false;
  } else {
    requestBadgeColor.value = "#2196F3";
    boostBadgeColor.value = "#FF5722";
  }

  // Initial fetch
  fetchQueueItems();
});

// Cleanup when leaving the party view
onBeforeUnmount(() => {
  unmounted = true;
  unsubscribers.forEach((unsubscribe) => unsubscribe());
  // Release wake lock
  if (wakeLock) {
    wakeLock.release();
    wakeLock = null;
  }
  document.removeEventListener("visibilitychange", handleVisibilityChange);
});

// React to party config changes (e.g., admin toggles player controls)
watch(partyConfig, (newConfig) => {
  if (newConfig) {
    karaokeMode.value = newConfig.karaoke_mode ?? false;
    highlightAhead.value = newConfig.highlight_ahead ?? true;
    requestBadgeColor.value = newConfig.request_badge_color ?? "#2196F3";
    boostBadgeColor.value = newConfig.boost_badge_color ?? "#FF5722";
    antiBurnIn.value = newConfig.anti_burn_in ?? false;
  } else {
    karaokeMode.value = false;
    highlightAhead.value = true;
    requestBadgeColor.value = "#2196F3";
    boostBadgeColor.value = "#FF5722";
    antiBurnIn.value = false;
  }
});

// Watch for active player queue changes
watch(
  () => store.activePlayerQueue?.queue_id,
  () => {
    // what is there belongs to the other queue
    fetchQueueItems(true);
  },
);

// Fetch lyrics when track changes, and pre-fetch next track lyrics
watch(
  () => store.curQueueItem?.media_item?.item_id,
  async () => {
    await fetchLyrics();
    // Pre-fetch next track lyrics so they're cached when it starts playing
    const nextItem = store.activePlayerQueue?.next_item;
    if (nextItem?.media_item?.media_type === MediaType.TRACK) {
      api.getTrackLyrics(nextItem.media_item as Track).catch(() => {});
    }
  },
  { immediate: true },
);
</script>

<style scoped>
.party-view {
  /* the gap between the overlays and the edges of the screen */
  --party-edge: 4px;
  --party-leaderboard-width: clamp(11rem, 19vw, 24rem);
  --party-top-bar: 3.5rem;
  /* in karaoke mode, with one on either side of the track stack */
  --party-code-size: min(25.6vh, 14.4vw);
  width: 100%;
  height: 100vh;
  overflow: hidden;
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
}

/* Keep the vh fallback in a separate rule: the minifier collapses duplicate
   declarations, which would drop it and leave Android TV without a height. */
@supports (height: 100dvh) {
  .party-view {
    height: 100dvh;
  }
}

/* Everything but the blurred background wanders a little, see useAntiBurnIn */
.party-view--shifted {
  --party-edge: calc(4px + 0.7vh);
}

.party-view--shifted > *:not(.background-image) {
  transform: translate(var(--shift-x), var(--shift-y));
}

.background-image {
  position: absolute;
  top: -5%;
  left: -5%;
  width: 110%;
  height: 110%;
  background-size: cover;
  background-position: center;
  background-repeat: no-repeat;
  filter: blur(2vw) brightness(0.5);
  z-index: 0;
  transition: background-image 0.8s ease-in-out;
}

.party-view--tips {
  --party-tip-bar: clamp(2.25rem, 5vh, 4.5rem);
  --party-bottom-reserve: calc(var(--party-edge) + var(--party-tip-bar) + 1vh);
}

.party-view--tips .party-content {
  padding-bottom: var(--party-bottom-reserve);
}

.party-view--tips .karaoke-track-stack {
  padding-bottom: 0;
}

.party-content--album-art,
.party-content--album-art *,
.party-content--light-text,
.party-content--light-text * {
  color: white !important;
}

.party-content {
  position: relative;
  z-index: 1;
  width: 100%;
  height: 100%;
  display: flex;
  padding: 2vw;
  gap: 2vw;
  overflow: hidden;
  box-sizing: border-box;
}

.qr-section {
  flex: 0 0 28vw;
  /* or a single code grows into the center, where the reactions float */
  min-width: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  box-sizing: border-box;
  /* the party name is above the codes */
  padding-top: max(0px, var(--party-top-bar) - 2vw);
}

.qr-wrapper {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 1.5vh;
}

.qr-section--with-lyrics {
  flex-direction: column;
  height: 100%;
  align-self: stretch;
}

.qr-section--with-lyrics .qr-wrapper {
  flex: 0 0 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  max-height: 50%;
}

.lyrics-section {
  flex: 0 0 50%;
  overflow: hidden;
  max-height: 50%;
}

.lyrics-section--full {
  flex: 1 1 100%;
  max-height: 100%;
}

.qr-section--lyrics-only {
  flex: 1 1 100%;
}

.lyrics-section :deep(.synced-content) {
  padding: 15vh 0;
}

.track-stack {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  min-width: 0;
}

/* The leaderboard has a column of its own, opposite the QR codes */
.party-content--leaderboard .track-stack {
  margin-right: calc(var(--party-leaderboard-width) + var(--party-edge));
}

.party-content--leaderboard.party-content--swapped .track-stack {
  margin-right: 0;
  margin-left: calc(var(--party-leaderboard-width) + var(--party-edge));
}

.track-list {
  position: relative;
  width: 100%;
  height: 80%;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
}

/* Empty State - same dimensions as .track-list for consistent layout */
.empty-state {
  position: relative;
  width: 100%;
  height: 80%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 3rem;
  box-sizing: border-box;
  overflow: hidden;
  animation: fadeIn 0.6s ease-in-out;
}

.empty-icon {
  opacity: 0.5;
  margin-bottom: 1.5rem;
}

.empty-title {
  font-size: 2rem;
  font-weight: 600;
  margin-bottom: 1rem;
  color: rgba(var(--rgb-on-surface), 0.9);
}

.empty-message {
  font-size: 1.25rem;
  color: rgba(var(--rgb-on-surface), 0.7);
  max-width: 500px;
}

@keyframes fadeIn {
  from {
    opacity: 0;
    transform: translateY(20px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

/* ==================== Karaoke Mode Layout ==================== */
.party-content--karaoke {
  flex-direction: column;
  align-items: center;
  justify-content: center;
  position: relative;
}

.karaoke-qr {
  position: absolute;
  /* level with the party code in the other corner, inside its tile */
  bottom: calc(var(--party-edge) + var(--party-tip-bar, 0px) + 1.2vh);
  left: calc(var(--party-edge) + 1.6vh);
  z-index: 6;
}

.party-content--swapped .karaoke-qr {
  left: auto;
  right: calc(var(--party-edge) + 1.6vh);
}

.karaoke-lyrics {
  flex: 1;
  width: 100%;
  max-width: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  min-height: 0;
  position: relative;
  z-index: 2;
  box-sizing: border-box;
  padding: 0 var(--karaoke-pad, clamp(1rem, 2vw, 2rem));
}

/* the reactions rise along both edges */
.karaoke-lyrics--reactions {
  --karaoke-pad: 13vw;
}

.karaoke-lyrics :deep(.synced-content) {
  padding: 20vh 0;
}

.karaoke-lyrics :deep(.lyrics-line) {
  font-size: clamp(2rem, 4vw, 4rem);
}

.karaoke-track-stack {
  flex: 0 0 auto;
  width: 100%;
  /* leaves room for a QR code on either side */
  max-width: 54vw;
  /* as high as what stands in the corners, so the lyrics end above it */
  min-height: max(
    var(--party-code-size) + 5vh,
    var(--party-leaderboard-space, 0px) - var(--party-bottom-reserve, 2vw)
  );
  display: flex;
  justify-content: center;
  align-items: flex-end;
  padding-bottom: calc(1rem + var(--party-edge));
}

.karaoke-track-stack :deep(.track-artwork) {
  width: 10vh;
  height: 10vh;
}

.track-list--karaoke {
  flex-direction: column;
  gap: 0;
  height: auto;
  width: 100%;
  justify-content: center;
  align-items: center;
}

.empty-state--karaoke {
  height: auto;
  padding: 1rem;
}

/* Transition animations */
.track-slide-move {
  transition: transform 0.8s cubic-bezier(0.4, 0, 0.2, 1);
}

.track-slide-enter-active,
.track-slide-leave-active {
  transition: opacity 0.8s cubic-bezier(0.4, 0, 0.2, 1);
}

.track-slide-leave-active {
  position: absolute;
  width: 95%;
}

.track-slide-enter-from,
.track-slide-leave-to {
  opacity: 0;
}

/* Access error state */
.access-error-content {
  justify-content: center;
}

.access-error {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 1rem;
  padding: 2rem;
}

.access-error-title {
  font-size: 1.5rem;
  font-weight: 600;
  color: rgba(var(--rgb-on-surface), 0.9);
}

.access-error-message {
  font-size: 1rem;
  color: rgba(var(--rgb-on-surface), 0.7);
  max-width: 400px;
}

/* Phones and upright tablets. Not a TV, which can be as small as 960x540. */
@media (max-width: 768px), (max-width: 1024px) and (orientation: portrait) {
  .party-view {
    --party-leaderboard-width: clamp(14rem, 40vw, 20rem);
  }

  .karaoke-lyrics {
    max-width: 100%;
  }

  .karaoke-track-stack {
    max-width: 80vw;
  }

  /* General layout */
  .party-content {
    flex-direction: column;
    justify-content: center;
    padding: 1rem;
    gap: 1rem;
  }

  .party-view .party-content--leaderboard {
    padding-bottom: var(--party-leaderboard-space);
  }

  .party-content--leaderboard .track-stack,
  .party-content--leaderboard.party-content--swapped .track-stack {
    margin: 0;
  }

  .qr-section {
    flex: 1 1 0;
    width: 100%;
    min-height: 0;
    padding-top: calc(var(--party-top-bar) - 1rem);
  }

  /* too low for two codes above each other */
  .qr-section :deep(.qr-codes) {
    flex-direction: row;
    align-items: flex-start;
  }

  .qr-section--with-lyrics {
    flex-direction: row;
    flex: 1 1 0;
    min-height: 0;
    gap: 1rem;
  }

  .qr-section--with-lyrics .qr-wrapper {
    flex: 1 1 50%;
    min-height: 0;
  }

  .qr-section--with-lyrics .lyrics-section {
    flex: 1 1 50%;
    min-height: 0;
    overflow: hidden;
  }

  .track-stack {
    flex: 0 0 auto;
    min-height: 0;
    overflow: hidden;
  }

  .track-list {
    height: 100%;
  }

  .empty-state {
    height: 100%;
  }

  .qr-box {
    width: 12vh;
    height: 12vh;
  }

  .qr-icon {
    font-size: 40px !important;
  }

  .qr-subtext {
    font-size: 0.75rem;
  }

  .empty-icon {
    font-size: 80px !important;
  }

  .empty-title {
    font-size: 1.5rem;
  }

  .empty-message {
    font-size: 1rem;
  }
}

/* too narrow for a code beside the track stack, so they go below it */
@media (min-width: 769px) and (max-width: 1024px) and (orientation: portrait) {
  .party-view {
    --party-code-size: 24vw;
  }

  .party-view .party-content--karaoke {
    padding-bottom: max(
      var(--party-leaderboard-space),
      var(--party-bottom-reserve, 1rem) + var(--party-code-size) + 4vh
    );
  }

  .karaoke-track-stack {
    min-height: 0;
  }
}

@media (max-width: 768px) {
  .karaoke-qr {
    display: none;
  }

  .karaoke-lyrics {
    max-width: 100%;
    padding: 0;
  }

  .karaoke-track-stack {
    min-height: 0;
  }

  .karaoke-lyrics :deep(.synced-content) {
    padding: 10vh 0;
  }

  .karaoke-track-stack {
    max-width: 100%;
  }

  .party-content {
    justify-content: stretch;
    padding: 0.5rem;
    gap: 0.25rem;
  }

  .qr-section {
    flex: 1 0 40vh;
    padding-top: 0;
  }

  .qr-section--with-lyrics {
    flex-direction: column;
    height: auto;
    align-self: auto;
  }

  .qr-section--with-lyrics .qr-wrapper {
    flex: 1 1 auto;
    max-height: none;
  }

  .lyrics-section {
    display: none;
  }

  .track-stack {
    flex: 0 0 auto;
  }

  .empty-state {
    padding: 1rem;
  }

  .empty-icon {
    font-size: 60px !important;
    width: 60px;
    height: 60px;
  }

  .empty-title {
    font-size: 1.25rem;
  }

  .empty-message {
    font-size: 0.875rem;
  }
}
</style>
