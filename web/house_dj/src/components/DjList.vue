<template>
  <div class="space-y-3">
    <div>
      <h2 class="text-lg font-semibold tracking-tight">
        {{ $t("djs.title") }}
      </h2>
      <p class="text-sm text-muted-foreground">{{ $t("djs.description") }}</p>
    </div>
    <p v-if="players.length === 0" class="text-sm text-muted-foreground">
      {{ $t("player.none") }}
    </p>
    <ul v-else class="grid gap-2 md:grid-cols-2">
      <li
        v-for="player in players"
        :key="player.player_id"
        class="flex items-center gap-3 rounded-md border bg-card px-3 py-2"
      >
        <div class="min-w-0 flex-1">
          <div class="truncate text-sm font-medium">{{ player.name }}</div>
          <div
            v-if="showOn(player.player_id)"
            class="truncate text-xs text-muted-foreground"
          >
            {{ $t("djs.on_show", [showOn(player.player_id)]) }}
          </div>
        </div>
        <Select
          :model-value="
            djStatus[player.player_id]?.host_id || NONE_SELECT_VALUE
          "
          :disabled="changing.has(player.player_id)"
          @update:model-value="(value) => pick(player.player_id, String(value))"
        >
          <SelectTrigger class="w-44 shrink-0" :aria-label="player.name">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem :value="NONE_SELECT_VALUE">
              {{ $t("djs.off") }}
            </SelectItem>
            <SelectItem v-for="host in hosts" :key="host.id" :value="host.id">
              {{ host.name }}
            </SelectItem>
          </SelectContent>
        </Select>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useHosts } from "@/composables/useHosts";
import { useShows } from "@/composables/useShows";
import { NONE_SELECT_VALUE } from "@/helpers/house_dj";
import { $t } from "@/plugins/i18n";
import { players } from "@/plugins/session";
import { reactive } from "vue";

const { hosts } = useHosts();
const { djStatus, shows, setDj } = useShows();
const changing = reactive(new Set<string>());

function showOn(playerId: string): string | undefined {
  const showId = djStatus.value[playerId]?.station_id;
  return shows.value.find((show) => show.id === showId)?.name;
}

async function pick(playerId: string, hostId: string) {
  changing.add(playerId);
  await setDj(playerId, hostId === NONE_SELECT_VALUE ? null : hostId);
  changing.delete(playerId);
}
</script>
