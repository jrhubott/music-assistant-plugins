<template>
  <div class="flex items-center gap-2">
    <Label for="house-dj-player">{{ $t("player.label") }}</Label>
    <Select v-model="activePlayerId" :disabled="players.length === 0">
      <SelectTrigger id="house-dj-player" class="w-56">
        <SelectValue :placeholder="$t('player.none')" />
      </SelectTrigger>
      <SelectContent>
        <SelectItem
          v-for="player in players"
          :key="player.player_id"
          :value="player.player_id"
        >
          {{ player.name }}
        </SelectItem>
      </SelectContent>
    </Select>
  </div>
</template>

<script setup lang="ts">
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { $t } from "@/plugins/i18n";
import { activePlayerId, players } from "@/plugins/session";
</script>
