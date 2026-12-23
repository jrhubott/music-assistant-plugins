import { errorMessage } from "@/helpers/house_dj";
import { reloadOn, sendCommand } from "@/plugins/api";
import { $t } from "@/plugins/i18n";
import type { Playlist, QueueDJStatus, Section, Station } from "@/types";
import { reactive, ref } from "vue";
import { toast } from "vue-sonner";

const NO_AI_PROVIDER_MARKER = /no ai (provider|engine)/i;

const shows = ref<Station[]>([]);
const sections = ref<Section[]>([]);
const playlists = ref<Playlist[]>([]);
// player id -> DJ state; a show is on air on the player whose station_id is its id
const djStatus = ref<QueueDJStatus>({});

const loadingShows = ref(false);
const loadingPlaylists = ref(false);
const savingShow = ref(false);
// the show being deleted, so that only its card shows it
const deletingShowId = ref("");
// shows on different players can be started or stopped at once
const startingShowIds = reactive(new Set<string>());
const stoppingShowIds = reactive(new Set<string>());
let djStatusRequest = 0;

// set when a show cannot start because nothing writes its texts
const noAiProviderAlert = ref(false);

const sortByName = <T extends { name: string }>(items: T[]): T[] =>
  [...items].sort((a, b) => a.name.localeCompare(b.name));

async function loadShows(): Promise<void> {
  loadingShows.value = true;
  try {
    shows.value = sortByName(await sendCommand<Station[]>("stations/list"));
  } finally {
    loadingShows.value = false;
  }
}

async function loadSections(): Promise<void> {
  sections.value = sortByName(await sendCommand<Section[]>("sections/list"));
}

async function loadPlaylists(): Promise<void> {
  loadingPlaylists.value = true;
  try {
    playlists.value = sortByName(await sendCommand<Playlist[]>("playlists"));
  } finally {
    loadingPlaylists.value = false;
  }
}

async function loadDjStatus(): Promise<void> {
  const request = ++djStatusRequest;
  const status = await sendCommand<QueueDJStatus>("queue_dj/status");
  // an older answer that arrives late must not replace a newer one
  if (request === djStatusRequest) djStatus.value = status;
}

reloadOn("stations_updated", loadShows);
reloadOn("sections_updated", loadSections);
reloadOn("queue_dj_updated", loadDjStatus);

/** Give a player a host, or take it away with null. */
async function setDj(playerId: string, hostId: string | null): Promise<void> {
  try {
    const status = await sendCommand<QueueDJStatus>("queue_dj/set", {
      queue_id: playerId,
      host_id: hostId,
    });
    djStatusRequest++;
    djStatus.value = status;
  } catch (error) {
    toast.error(errorMessage(error));
  }
}

/** Find a playlist of the library, for its artwork and name. */
function playlistFor(provider: string, itemId: string): Playlist | undefined {
  return playlists.value.find(
    (playlist) => playlist.provider === provider && playlist.item_id === itemId,
  );
}

function getShow(stationId: string): Promise<Station> {
  return sendCommand<Station>("stations/get", { station_id: stationId });
}

async function saveShow(
  station: Station,
  successMessage = $t("toast.station_saved"),
): Promise<Station> {
  savingShow.value = true;
  try {
    const saved = await sendCommand<Station>("stations/save", { station });
    toast.success(successMessage);
    await loadShows();
    return saved;
  } finally {
    savingShow.value = false;
  }
}

async function deleteShow(stationId: string): Promise<void> {
  deletingShowId.value = stationId;
  try {
    await sendCommand("stations/delete", { station_id: stationId });
    toast.success($t("toast.station_deleted"));
    await loadShows();
  } finally {
    deletingShowId.value = "";
  }
}

/** A player that the show is on air on, if any. */
function onAirQueueId(showId: string): string | undefined {
  return Object.keys(djStatus.value).find(
    (playerId) => djStatus.value[playerId].station_id === showId,
  );
}

async function startShow(showId: string, playerId: string): Promise<void> {
  startingShowIds.add(showId);
  dismissNoAiProviderAlert();
  try {
    await sendCommand("show/play", { station_id: showId, player_id: playerId });
    toast.success($t("toast.live_starting"));
    // the server also reports the change, so this may fail
    await loadDjStatus().catch(() => undefined);
  } finally {
    startingShowIds.delete(showId);
  }
}

/** Take a show off the air by clearing the queues that play it. */
async function stopShow(showId: string): Promise<void> {
  stoppingShowIds.add(showId);
  try {
    await sendCommand("show/stop", { station_id: showId });
    toast.success($t("toast.show_stopped"));
    await loadDjStatus().catch(() => undefined);
  } finally {
    stoppingShowIds.delete(showId);
  }
}

function reportStartError(message: string): void {
  if (NO_AI_PROVIDER_MARKER.test(message)) noAiProviderAlert.value = true;
}

function dismissNoAiProviderAlert(): void {
  noAiProviderAlert.value = false;
}

export function useShows() {
  return {
    shows,
    sections,
    playlists,
    djStatus,
    loadingShows,
    loadingPlaylists,
    savingShow,
    deletingShowId,
    noAiProviderAlert,
    loadShows,
    loadSections,
    loadPlaylists,
    loadDjStatus,
    setDj,
    playlistFor,
    getShow,
    saveShow,
    deleteShow,
    onAirQueueId,
    isStarting: (showId: string) => startingShowIds.has(showId),
    isStopping: (showId: string) => stoppingShowIds.has(showId),
    startShow,
    stopShow,
    reportStartError,
    dismissNoAiProviderAlert,
  };
}
