import { describe, expect, it } from "vitest";
import {
  applyScreenOptions,
  readScreenOptions,
} from "@/helpers/screen_options";
import type { PartyConfig } from "@/plugins/api/interfaces";

const config = {
  karaoke_mode: true,
  lyrics_delay: 200,
  anti_burn_in: true,
  just_us: false,
  enable_guest_names: true,
  enable_shout_outs: true,
  enable_reactions: true,
  enable_skip_song: true,
  show_leaderboard: true,
  show_request_animations: true,
} as PartyConfig;

const apply = (query: string, settings = config) =>
  applyScreenOptions(settings, readScreenOptions(query));

describe("readScreenOptions", () => {
  it("reads every option", () => {
    expect(
      readScreenOptions(
        "?tv=X&player=Family%20Room&title=Den+TV&karaoke=on&lyrics_delay=-300&burn_in=OFF&codes=off&guests=0",
      ),
    ).toEqual({
      player: "Family Room",
      title: "Den TV",
      karaoke: true,
      lyricsDelay: -300,
      antiBurnIn: false,
      hideCodes: true,
      hideGuests: true,
    });
  });

  it("keeps the delay in the range of the setting", () => {
    expect(readScreenOptions("lyrics_delay=9000").lyricsDelay).toBe(5000);
    expect(readScreenOptions("lyrics_delay=-9000").lyricsDelay).toBe(-5000);
    expect(readScreenOptions("lyrics_delay=0").lyricsDelay).toBe(0);
  });
});

describe("applyScreenOptions", () => {
  it.each(["", "karaoke=maybe&lyrics_delay=soon&burn_in=&codes=x&guests=x"])(
    "follows the settings with %j",
    (query) => {
      expect(apply(query)).toEqual(config);
    },
  );

  it("goes before the settings", () => {
    expect(apply("karaoke=off&lyrics_delay=0&burn_in=off")).toEqual({
      ...config,
      karaoke_mode: false,
      lyrics_delay: 0,
      anti_burn_in: false,
    });
  });

  it("leaves out everything of guests", () => {
    expect(apply("guests=off")).toMatchObject({
      just_us: true,
      enable_guest_names: false,
      enable_shout_outs: false,
      enable_reactions: false,
      enable_skip_song: false,
      show_leaderboard: false,
      show_request_animations: false,
    });
  });

  it("does not end Just Us Mode", () => {
    const justUs = { ...config, just_us: true };
    expect(apply("codes=on&guests=on", justUs)).toEqual(justUs);
  });
});
