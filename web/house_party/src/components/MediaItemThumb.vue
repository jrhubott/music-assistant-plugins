<template>
  <div class="media-item-thumb" :style="{ width: cssSize, height: cssSize }">
    <img
      v-if="imageUrl && failedUrl !== imageUrl"
      :src="imageUrl"
      alt=""
      loading="lazy"
      @error="failedUrl = imageUrl"
    />
    <component
      :is="mediaType === MediaType.ARTIST ? UserRound : Music2"
      v-else
      class="size-[45%]"
      aria-hidden="true"
    />
  </div>
</template>

<script setup lang="ts">
import { getImageThumbForItem } from "@/helpers/utils";
import {
  ImageType,
  MediaType,
  type ItemMapping,
  type MediaItemType,
  type QueueItem,
} from "@/plugins/api/interfaces";
import { Music2, UserRound } from "@lucide/vue";
import { computed, ref } from "vue";

const props = defineProps<{
  item?: MediaItemType | ItemMapping | QueueItem;
  /** The width and height in pixels; fills its container when left out. */
  size?: number;
}>();

const DEFAULT_IMAGE_SIZE = 256;

const mediaType = computed(
  () => (props.item as { media_type?: MediaType } | undefined)?.media_type,
);
const cssSize = computed(() => (props.size ? `${props.size}px` : "100%"));
const imageUrl = computed(() =>
  getImageThumbForItem(
    props.item,
    ImageType.THUMB,
    props.size ?? DEFAULT_IMAGE_SIZE,
  ),
);
const failedUrl = ref<string>();
</script>

<style scoped>
.media-item-thumb {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  border-radius: 4px;
  background: var(--muted);
  color: var(--muted-foreground);
}

.media-item-thumb img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
</style>
