import { useShows } from "@/composables/useShows";
import { reloadOn, sendCommand } from "@/plugins/api";
import { $t } from "@/plugins/i18n";
import type { Host, Section } from "@/types";
import { ref } from "vue";
import { toast } from "vue-sonner";

export interface TtsEngine {
  uid: string;
  name: string;
}

/** A host that comes with House DJ, and the segments it uses. */
export interface HostPreset {
  host: Host;
  sections: Section[];
}

/** What the host said in a preview, and in which segment. */
export interface HostPreview {
  section: string;
  text: string;
}

const hosts = ref<Host[]>([]);
const ttsEngines = ref<TtsEngine[]>([]);
const presets = ref<HostPreset[]>([]);
const loadingHosts = ref(false);
const deletingHostId = ref("");

async function loadHosts(): Promise<void> {
  loadingHosts.value = true;
  try {
    const loaded = await sendCommand<Host[]>("hosts/list");
    hosts.value = loaded.sort((a, b) => a.name.localeCompare(b.name));
  } finally {
    loadingHosts.value = false;
  }
}
reloadOn("hosts_updated", loadHosts);

function getHost(hostId: string): Promise<Host> {
  return sendCommand<Host>("hosts/get", { host_id: hostId });
}

/** Save the segments of a host, which has to happen before saving the host. */
async function saveSections(sections: Section[]): Promise<void> {
  for (const section of sections) {
    await sendCommand("sections/save", { section });
  }
  await useShows().loadSections();
}

async function saveHost(host: Host): Promise<void> {
  await sendCommand("hosts/save", { host });
  toast.success($t("toast.host_saved"));
  await loadHosts();
}

/** Let a host that isn't saved speak on a player; returns once it has. */
function previewHost(
  host: Host,
  sections: Section[],
  playerId: string,
  sectionId?: string,
): Promise<HostPreview> {
  return sendCommand<HostPreview>("hosts/preview", {
    host,
    sections,
    player_id: playerId,
    section_id: sectionId ?? null,
  });
}

async function deleteHost(hostId: string): Promise<void> {
  deletingHostId.value = hostId;
  try {
    await sendCommand("hosts/delete", { host_id: hostId });
    toast.success($t("toast.host_deleted"));
    await loadHosts();
  } finally {
    deletingHostId.value = "";
  }
}

async function loadTtsEngines(): Promise<void> {
  ttsEngines.value = await sendCommand<TtsEngine[]>("engines/tts/list");
}

async function loadPresets(): Promise<void> {
  presets.value = await sendCommand<HostPreset[]>("hosts/presets/list");
}

export function useHosts() {
  return {
    hosts,
    ttsEngines,
    presets,
    loadingHosts,
    deletingHostId,
    loadHosts,
    getHost,
    saveSections,
    saveHost,
    previewHost,
    deleteHost,
    loadTtsEngines,
    loadPresets,
  };
}
