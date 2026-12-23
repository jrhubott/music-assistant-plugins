/** What House DJ stores and answers. */

export type SectionType = "ai_text" | "ai_meta";
export type WebSearchMode = "disabled" | "allow" | "force";

export interface SectionConstraints {
  max_chars?: number;
}

export interface Section {
  id: string;
  name: string;
  type: SectionType;
  prompt: string;
  web_search?: WebSearchMode;
  constraints?: SectionConstraints;
  cover_image?: string;
  /** Whether this segment may carry over the next track's intro. */
  allow_post?: boolean;
}

export interface OptionalGuards {
  min_gap_songs?: number;
  min_gap_minutes?: number;
  require_placeholders_present?: string[];
}

export interface AlternativeChoice {
  section: string;
  weight: number;
}

export interface FlowMust {
  MUST: string;
}

export interface FlowAlternative {
  ALTERNATIVE: {
    choices: AlternativeChoice[];
  };
}

export interface FlowOptional {
  OPTIONAL: {
    section: string;
    chance?: number;
    guards?: OptionalGuards;
  };
}

export type FlowItem = FlowMust | FlowAlternative | FlowOptional;

export type Placement =
  "start_of_playlist" | "between_songs" | "end_of_playlist";

export interface SectionOrderRule {
  when: Placement;
  flow: FlowItem[];
}

export interface Host {
  id: string;
  name: string;
  instructions: string;
  // tts_engine: "" means use the provider default engine
  tts_engine: string;
  // language: "" means follow the server language
  language: string;
  // options: free-form key/value pairs passed straight through to the TTS engine
  options: Record<string, unknown>;
  section_ids: string[];
  section_order: SectionOrderRule[];
  merge_section_id: string;
  // set on an untouched copy of a bundled preset, which the server keeps in sync
  preset_id?: string;
  preset_hash?: string;
}

export interface Station {
  id: string;
  name: string;
  source_playlist_id: string;
  source_playlist_provider: string;
  default_player_id?: string;
  max_duration_minutes?: number;
  shuffle_source_tracks?: boolean;
  host_id: string;
}

/**
 * Per-queue AI DJ state. `station_id` is "" for a manually armed DJ and the
 * show's id when the DJ was auto-armed by playing that show (i.e. it's on air).
 */
export type QueueDJStatus = Record<
  string,
  { host_id: string; station_id: string }
>;

/** Refetch hints the house_dj plugin broadcasts as PROVIDER_EVENT payloads; they carry no state. */
export type EventName =
  | "hosts_updated"
  | "stations_updated"
  | "sections_updated"
  | "queue_dj_updated";

export interface Playlist {
  item_id: string;
  provider: string;
  name: string;
  /** Address of the artwork, relative to the page. */
  image: string | null;
}

export interface Player {
  player_id: string;
  name: string;
  playing: boolean;
}
