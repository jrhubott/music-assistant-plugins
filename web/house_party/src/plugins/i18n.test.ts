import { describe, expect, it } from "vitest";
import { $t, resolveLocale } from "@/plugins/i18n";

describe("resolveLocale", () => {
  const available = ["de", "pt_BR", "pt_PT", "sr", "sr_Latn", "zh_CN"];

  it.each([
    ["de-AT", "de"],
    ["pt-PT", "pt_PT"],
    ["pt", "pt_BR"],
    ["sr-Latn-RS", "sr_Latn"],
    ["zh-Hans-CN", "zh_CN"],
    ["en-US", "en"],
    ["xx", "en"],
  ])("finds the texts for %s", (requested, expected) => {
    expect(resolveLocale(requested, available)).toBe(expected);
  });
});

describe("$t", () => {
  it("fills in the values", () => {
    expect($t("party.skip_votes", [1, 2])).toBe("Skip 1/2");
    expect($t("faceted_filter.search_for", { title: "Sam" })).toContain("Sam");
  });
});
