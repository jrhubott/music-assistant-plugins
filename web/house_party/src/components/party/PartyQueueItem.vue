<template>
  <div
    class="queue-item"
    :class="{
      'queue-item-current': absoluteIndex === currentQueueIndex,
      'queue-item-played': absoluteIndex < currentQueueIndex,
      'queue-item--expanded': isExpanded,
      'queue-item--clickable': canExpand,
      'ring-2 ring-primary': isDropTarget,
    }"
    :data-party-queue-index="absoluteIndex"
    @click="onItemClick"
  >
    <div class="queue-item-info">
      <div class="queue-position">
        <NowPlayingBadge
          v-if="absoluteIndex === currentQueueIndex && isPlaying"
          :show-badge="false"
        />
        <span v-else class="queue-number">{{ absoluteIndex + 1 }}</span>
      </div>
      <Avatar class="queue-avatar size-12 rounded-md">
        <AvatarImage :src="imageUrl" :alt="item.name" />
        <AvatarFallback class="avatar-placeholder rounded-md">
          <Music :size="20" />
        </AvatarFallback>
      </Avatar>
      <div class="queue-info">
        <MarqueeText class="queue-name">
          {{ title }}
          <span v-if="version" class="opacity-60">({{ version }})</span>
        </MarqueeText>
        <MarqueeText class="queue-artist">
          {{ subtitle }}
        </MarqueeText>
      </div>
      <button
        v-if="isHost && isUpcoming"
        type="button"
        class="shrink-0 cursor-grab touch-none p-2 opacity-70"
        :aria-label="$t('party.guest_page.host_drag')"
        :title="$t('party.guest_page.host_drag')"
        @click.stop
        @pointerdown.stop="drag.onPointerDown"
        @pointermove="drag.onPointerMove"
        @pointerup="drag.onPointerUp"
        @pointercancel="drag.onPointerCancel"
      >
        <GripVertical :size="18" />
      </button>

      <!-- Guest request badge -->
      <span
        v-if="item.extra_attributes?.party_guest === true"
        class="guest-request-badge"
        :style="badgeStyle"
      >
        <component :is="badgeIconComponent" :size="10" />
        <span>{{ badgeLabel }}</span>
      </span>
    </div>

    <!-- Boost action (shown when expanded on upcoming items) -->
    <template v-if="isExpanded && canBoost">
      <div class="queue-item-actions">
        <Button
          size="sm"
          :disabled="boostDisabled || boosting"
          class="boost-btn"
          :style="{ '--btn-bg': boostBadgeColor }"
          @click.stop="$emit('boost', item)"
        >
          <Spinner v-if="boosting" class="size-4" />
          <Rocket v-else :size="16" />
          {{ $t("party.boost") }}
        </Button>
      </div>
    </template>

    <!-- Host tools, enforced by the server -->
    <PartyHostItemActions
      v-if="isExpanded && isHost"
      :item="item"
      :is-upcoming="isUpcoming"
      :can-move-up="absoluteIndex > currentQueueIndex + 1"
    />
  </div>
</template>

<script setup lang="ts">
import MarqueeText from "@/components/MarqueeText.vue";
import NowPlayingBadge from "@/components/NowPlayingBadge.vue";
import PartyHostItemActions from "@/components/party/PartyHostItemActions.vue";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import Spinner from "@/components/ui/spinner/Spinner.vue";
import { usePartyHost } from "@/composables/party/usePartyHost";
import { usePartyQueueDrag } from "@/composables/party/usePartyQueueDrag";
import { getMediaItemImageUrl } from "@/helpers/utils";
import type { QueueItem } from "@/plugins/api/interfaces";
import { $t } from "@/plugins/i18n";
import { GripVertical, Music, Rocket, UserRound } from "@lucide/vue";
import Color from "color";
import { computed } from "vue";

const props = defineProps<{
  item: QueueItem;
  index: number;
  queueFetchOffset: number;
  currentQueueIndex: number;
  isPlaying: boolean;
  boostBadgeColor: string;
  requestBadgeColor: string;
  boostEnabled: boolean;
  rateLimitingEnabled: boolean;
  boostTokens: number;
  boosting: boolean;
  isExpanded: boolean;
}>();

const emit = defineEmits<{
  boost: [item: QueueItem];
  toggleExpand: [queueItemId: string];
}>();

const canBoost = computed(
  () => props.boostEnabled && absoluteIndex.value > props.currentQueueIndex,
);

const boostDisabled = computed(
  () => props.rateLimitingEnabled && props.boostTokens <= 0,
);

const { isHost, moveItem } = usePartyHost();

const drag = usePartyQueueDrag(
  () => absoluteIndex.value,
  () => props.currentQueueIndex + 1,
  (posShift) => moveItem(props.item.queue_item_id, posShift),
);
const isDropTarget = computed(
  () => drag.dropIndex.value === absoluteIndex.value,
);

const isUpcoming = computed(
  () => absoluteIndex.value > props.currentQueueIndex,
);
// a host can also act on the song that is playing and on played songs
const canExpand = computed(() => isUpcoming.value || isHost.value);

const onItemClick = () => {
  if (canExpand.value) {
    emit("toggleExpand", props.item.queue_item_id);
  }
};

const absoluteIndex = computed(() => props.queueFetchOffset + props.index);

const imageUrl = computed(() => {
  if (!props.item.image) return "";
  return getMediaItemImageUrl(props.item.image);
});

const title = computed(() => {
  return props.item.media_item?.name || props.item.name;
});

const version = computed(() => props.item.media_item?.version);

const subtitle = computed(() => {
  const mediaItem = props.item.media_item;
  const parts: string[] = [];

  if (mediaItem && "artists" in mediaItem && mediaItem.artists.length > 0) {
    parts.push(mediaItem.artists.map((a) => a.name).join(", "));
  }

  if (mediaItem && "album" in mediaItem && mediaItem.album?.name) {
    parts.push(mediaItem.album.name);
  }

  return parts.length > 0
    ? parts.join(" • ")
    : $t("party.guest_page.unknown_artist");
});

const isBoosted = computed(
  () => props.item.extra_attributes?.party_boosted === true,
);

const badgeColor = computed(() => {
  const color = isBoosted.value
    ? props.boostBadgeColor
    : props.requestBadgeColor;
  if (!color) return isBoosted.value ? "#FF5722" : "#2196F3";
  return color;
});

// Older Cast and Android TV runtimes need precomputed alpha colors.
const badgeStyle = computed(() => {
  const color = Color(badgeColor.value);
  return {
    "--badge-color": badgeColor.value,
    "--badge-background": color.alpha(0.2).string(),
    "--badge-border": color.alpha(0.4).string(),
  };
});

const badgeIconComponent = computed(() =>
  isBoosted.value ? Rocket : UserRound,
);

const badgeLabel = computed(() =>
  isBoosted.value ? $t("party.boost") : $t("party.request"),
);
</script>

<style scoped>
.queue-item {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.75rem;
  background: rgba(var(--rgb-surface-variant), 0.05);
  border-radius: 12px;
  min-height: 72px;
  transition: background 0.2s ease;
}

.queue-item--clickable {
  cursor: pointer;
}

.queue-item--clickable:hover {
  background: rgba(var(--rgb-surface-variant), 0.12);
}

.queue-item--expanded {
  background: rgba(var(--rgb-primary), 0.1);
}

.queue-item-info {
  display: flex;
  align-items: center;
  gap: 1rem;
  flex: 1;
  min-width: 0;
}

.queue-item-actions {
  display: flex;
  justify-content: center;
  flex-shrink: 0;
  margin-left: auto;
}

.queue-item-actions .boost-btn {
  font-weight: 600;
  text-transform: none;
  letter-spacing: 0.5px;
  background-color: var(--btn-bg) !important;
  color: rgb(var(--rgb-on-primary)) !important;
}

.queue-item-current {
  background: rgba(var(--rgb-primary), 0.15);
  border-left: 6px solid rgb(var(--rgb-primary));
  padding-left: calc(0.75rem - 3px);
}

.queue-item-played {
  background: rgba(var(--rgb-on-surface), 0.08);
  opacity: 0.5;
}

.queue-position {
  width: 20px;
  margin-right: -5px;
  text-align: center;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
}

.queue-position :deep(.now-playing-icon) {
  margin: 0;
}

.queue-number {
  font-size: 0.875rem;
  opacity: 0.6;
}

.queue-avatar {
  flex-shrink: 0;
}

.avatar-placeholder {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(var(--rgb-primary), 0.1);
}

.queue-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

.queue-name {
  font-size: 1rem;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.queue-artist {
  font-size: 0.875rem;
  font-weight: 400;
  opacity: 0.6;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.guest-request-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0.2rem 0.3rem;
  background: var(--badge-background);
  border: 1px solid var(--badge-border);
  border-radius: 999px;
  font-size: 0.55rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.3px;
  color: var(--badge-color);
  flex-shrink: 0;
  margin-left: auto;
  max-width: 6rem;
  overflow: hidden;
  white-space: nowrap;
}

@media (max-width: 768px) {
  .queue-item--expanded {
    flex-direction: column;
    align-items: stretch;
    gap: 0.5rem;
    min-height: auto;
  }

  .queue-item-actions {
    border-top: 1px solid rgba(var(--rgb-on-surface), 0.1);
    width: 100%;
    margin-left: 0;
  }

  .queue-item-actions .boost-btn {
    flex: 1;
  }
}
</style>
