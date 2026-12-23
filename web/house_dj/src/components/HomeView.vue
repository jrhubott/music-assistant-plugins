<template>
  <section class="space-y-6">
    <CustomizeShow
      v-if="customizeShowId"
      v-show="!customizeHostOpen"
      :station-id="customizeShowId"
      @back="closeCustomize"
      @saved="closeCustomize"
      @open-hosts="openCustomizeHost()"
    />
    <CustomizeHost
      v-if="customizeHostOpen"
      :host-id="customizeHostId || undefined"
      :preset-draft="presetDraft || undefined"
      @back="closeCustomizeHost"
      @saved="closeCustomizeHost"
    />
    <template v-if="!customizeShowId && !customizeHostOpen">
      <header
        class="flex flex-col gap-3 md:flex-row md:items-center md:justify-between"
      >
        <div>
          <h1
            class="inline-flex items-center text-2xl font-semibold tracking-tight"
          >
            <Sparkles class="mr-2 h-5 w-5" />
            House DJ
          </h1>
          <p class="text-sm text-muted-foreground">
            {{ $t("header.subtitle") }}
          </p>
        </div>
        <PlayerPicker />
      </header>

      <div v-if="canEdit" class="space-y-3">
        <div class="flex items-center justify-between gap-3">
          <h2 class="text-lg font-semibold tracking-tight">
            {{ $t("hosts.title") }}
          </h2>
          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button>
                <Plus class="mr-1 h-4 w-4" />
                {{ $t("hosts.add_host") }}
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem @click="openCustomizeHost()">
                {{ $t("hosts.blank_host") }}
              </DropdownMenuItem>
              <template v-if="presets.length">
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  v-for="preset in presets"
                  :key="preset.host.id"
                  @click="openCustomizeHostFromPreset(preset)"
                >
                  {{ preset.host.name }}
                </DropdownMenuItem>
              </template>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
        <div
          class="grid gap-2 [grid-template-columns:repeat(auto-fill,minmax(170px,1fr))]"
        >
          <HostCard
            v-for="host in hosts"
            :key="host.id"
            :host="host"
            @edit="openCustomizeHost"
          />
        </div>
      </div>

      <Alert v-if="noAiProviderAlert" variant="warning" class="relative pr-10">
        <TriangleAlert class="h-4 w-4" />
        <AlertTitle>{{ $t("prereq.title") }}</AlertTitle>
        <AlertDescription>
          <p>{{ $t("prereq.description") }}</p>
        </AlertDescription>
        <Button
          variant="ghost-icon"
          size="icon-xs"
          class="absolute right-2 top-2"
          :aria-label="$t('close')"
          @click="dismissNoAiProviderAlert"
        >
          <X class="h-3.5 w-3.5" />
        </Button>
      </Alert>

      <div class="space-y-3">
        <div class="flex items-center justify-between gap-3">
          <h2 class="text-lg font-semibold tracking-tight">
            {{ $t("gallery.title") }}
          </h2>
          <Button v-if="canEdit" @click="createDialogOpen = true">
            <Plus class="mr-1 h-4 w-4" />
            {{ $t("gallery.add_show") }}
          </Button>
        </div>

        <div
          v-if="showEmptyState"
          class="flex flex-col items-center gap-3 rounded-xl border border-dashed py-16 text-center"
        >
          <Sparkles class="h-10 w-10 text-muted-foreground" />
          <div>
            <h2 class="text-lg font-semibold">
              {{
                $t(
                  canEdit
                    ? "gallery.empty_title"
                    : "gallery.empty_title_listener",
                )
              }}
            </h2>
            <p class="mt-1 max-w-md text-sm text-muted-foreground">
              {{
                $t(
                  canEdit
                    ? "gallery.empty_description"
                    : "gallery.empty_description_listener",
                )
              }}
            </p>
          </div>
          <Button v-if="canEdit" @click="createDialogOpen = true">
            <Plus class="mr-1 h-4 w-4" />
            {{ $t("gallery.create_cta") }}
          </Button>
        </div>

        <div
          v-else
          class="grid gap-2 [grid-template-columns:repeat(auto-fill,minmax(170px,1fr))]"
        >
          <ShowCard
            v-for="show in shows"
            :key="show.id"
            :show="show"
            @customize="onCustomize"
          />
        </div>
      </div>

      <DjList v-if="canPickDj" />

      <CreateShowDialog
        v-model:open="createDialogOpen"
        @open-hosts="openHostsFromCreateDialog"
      />
    </template>
  </section>
</template>

<script setup lang="ts">
import CreateShowDialog from "@/components/CreateShowDialog.vue";
import CustomizeHost from "@/components/CustomizeHost.vue";
import CustomizeShow from "@/components/CustomizeShow.vue";
import DjList from "@/components/DjList.vue";
import HostCard from "@/components/HostCard.vue";
import PlayerPicker from "@/components/PlayerPicker.vue";
import ShowCard from "@/components/ShowCard.vue";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useHosts, type HostPreset } from "@/composables/useHosts";
import { useShows } from "@/composables/useShows";
import {
  decompileHost,
  errorMessage,
  uniqueHostName,
  type HostDraft,
} from "@/helpers/house_dj";
import { $t } from "@/plugins/i18n";
import { canEdit, canPickDj } from "@/plugins/session";
import { Plus, Sparkles, TriangleAlert, X } from "@lucide/vue";
import { computed, onMounted, ref } from "vue";
import { toast } from "vue-sonner";

const {
  shows,
  loadingShows,
  loadShows,
  loadSections,
  loadDjStatus,
  loadPlaylists,
  noAiProviderAlert,
  dismissNoAiProviderAlert,
} = useShows();
const { hosts, presets, loadHosts, loadPresets } = useHosts();

const createDialogOpen = ref(false);
const customizeShowId = ref("");
// null = closed; "" = creating a new host; otherwise the id being edited.
const customizeHostId = ref<string | null>(null);
const customizeHostOpen = computed(() => customizeHostId.value !== null);
const presetDraft = ref<HostDraft | null>(null);

const showEmptyState = computed(
  () => !loadingShows.value && shows.value.length === 0,
);

function onCustomize(stationId: string) {
  customizeShowId.value = stationId;
}

function closeCustomize() {
  customizeShowId.value = "";
}

function openCustomizeHost(hostId?: string) {
  presetDraft.value = null;
  customizeHostId.value = hostId || "";
}

/** Opens the host editor pre-filled with an unsaved draft cloned from a bundled persona preset. */
function openCustomizeHostFromPreset(preset: HostPreset) {
  const draft = decompileHost(preset.host, preset.sections);
  draft.id = "";
  draft.name = uniqueHostName(
    draft.name,
    hosts.value.map((host) => host.name),
  );
  // compileHost namespaces ids with the new host id, so strip the preset's own prefix.
  const presetPrefix = `${preset.host.id}_`;
  for (const segment of draft.segments) {
    if (segment.id.startsWith(presetPrefix)) {
      segment.id = segment.id.slice(presetPrefix.length);
    }
  }
  presetDraft.value = draft;
  customizeHostId.value = "";
}

/** The create dialog has no draft to return to, so opening the host editor from it just closes it. */
function openHostsFromCreateDialog() {
  createDialogOpen.value = false;
  openCustomizeHost();
}

async function closeCustomizeHost() {
  customizeHostId.value = null;
  if (!customizeShowId.value) return;
  // CustomizeShow stays mounted across the host editor detour, so its own
  // onMounted refresh doesn't run again; refetch so a newly created host
  // shows up in the picker.
  try {
    await loadHosts();
  } catch (error) {
    toast.error(errorMessage(error));
  }
}

onMounted(async () => {
  // Best effort: the "Add host" menu still works with just "Blank host" if this fails.
  if (canEdit.value) void loadPresets().catch(() => {});
  try {
    await Promise.all([
      ...(canEdit.value || canPickDj.value ? [loadHosts()] : []),
      loadShows(),
      loadSections(),
      loadDjStatus(),
      loadPlaylists(),
    ]);
  } catch (error) {
    toast.error(errorMessage(error));
  }
});
</script>
