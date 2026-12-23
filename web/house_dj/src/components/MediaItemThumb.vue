<template>
  <img
    v-if="item.image && !failed"
    class="h-full w-full object-cover"
    :src="item.image"
    alt=""
    loading="lazy"
    @error="failed = true"
  />
  <div v-else class="flex h-full w-full items-center justify-center bg-muted">
    <Music class="size-1/2 text-muted-foreground" />
  </div>
</template>

<script setup lang="ts">
import type { Playlist } from "@/types";
import { Music } from "@lucide/vue";
import { ref, watch } from "vue";

const props = defineProps<{ item: Playlist }>();

const failed = ref(false);
watch(
  () => props.item.image,
  () => {
    failed.value = false;
  },
);
</script>
