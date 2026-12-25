/**
 * What the link of a party screen sets for that screen alone.
 *
 * An option that is left out, or that makes no sense, follows the settings of
 * the plugin.
 */

import type { PartyConfig } from "@/plugins/api/interfaces";

export interface ScreenOptions {
  /** The id or name of the player to show, instead of the party's. */
  player?: string;
  /** What to show at the top, instead of the name of the party. */
  title?: string;
  karaoke?: boolean;
  /** Milliseconds */
  lyricsDelay?: number;
  antiBurnIn?: boolean;
  hideCodes: boolean;
  /** Leave out everything from guests and for guests. */
  hideGuests: boolean;
}

// The range of the setting
const MAX_LYRICS_DELAY_MS = 5000;

/** Read the options from the query of an address. */
export function readScreenOptions(query: string): ScreenOptions {
  const params = new URLSearchParams(query);
  return {
    player: readText(params.get("player")),
    title: readText(params.get("title")),
    karaoke: readSwitch(params.get("karaoke")),
    lyricsDelay: readDelay(params.get("lyrics_delay")),
    antiBurnIn: readSwitch(params.get("burn_in")),
    hideCodes: readSwitch(params.get("codes")) === false,
    hideGuests: readSwitch(params.get("guests")) === false,
  };
}

/** Return the settings of the plugin as they apply to this screen. */
export function applyScreenOptions(
  config: PartyConfig,
  options: ScreenOptions,
): PartyConfig {
  return {
    ...config,
    karaoke_mode: options.karaoke ?? config.karaoke_mode,
    lyrics_delay: options.lyricsDelay ?? config.lyrics_delay,
    anti_burn_in: options.antiBurnIn ?? config.anti_burn_in,
    ...(options.hideGuests && {
      just_us: true,
      enable_guest_names: false,
      enable_shout_outs: false,
      enable_reactions: false,
      enable_skip_song: false,
      show_leaderboard: false,
      show_request_animations: false,
    }),
  };
}

function readText(value: string | null): string | undefined {
  return value?.trim() || undefined;
}

function readSwitch(value: string | null): boolean | undefined {
  switch (value?.trim().toLowerCase()) {
    case "on":
    case "true":
    case "1":
      return true;
    case "off":
    case "false":
    case "0":
      return false;
    default:
      return undefined;
  }
}

function readDelay(value: string | null): number | undefined {
  const text = readText(value);
  const delay = Number(text);
  if (text === undefined || !Number.isFinite(delay)) return undefined;
  return Math.max(-MAX_LYRICS_DELAY_MS, Math.min(MAX_LYRICS_DELAY_MS, delay));
}
