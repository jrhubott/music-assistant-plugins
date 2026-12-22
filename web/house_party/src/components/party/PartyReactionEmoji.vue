<template>
  <img v-if="image" :src="image" alt="" class="size-[1em]" draggable="false" />
  <!-- A reaction this version has no image for -->
  <template v-else>{{ emoji }}</template>
</template>

<script setup lang="ts">
import { REACTION_IMAGES } from "@/helpers/party_reactions";
import { computed } from "vue";

const props = defineProps<{ emoji: string }>();

const image = computed(() => REACTION_IMAGES[props.emoji]);
</script>
