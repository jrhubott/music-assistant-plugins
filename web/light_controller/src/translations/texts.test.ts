import { expect, it } from "vitest";
import texts from "@/translations/en.json";

const sources = import.meta.glob<string>(
  ["../**/*.vue", "../**/*.ts", "!../**/*.test.ts", "!../plugins/i18n.ts"],
  { eager: true, query: "?raw", import: "default" },
);

it("has every text the page uses, and no other", () => {
  const source = Object.values(sources).join("\n");
  const used = [...source.matchAll(/\$[tn]\(\s*["'`]([^"'`]+)["'`]/g)].map(
    ([, key]) =>
      new RegExp(`^${key.replace(/\$\{[^}]+\}/g, ".+")}(\\.one|\\.other)?$`),
  );
  const keys = Object.keys(texts);
  for (const pattern of used)
    expect(
      keys.some((key) => pattern.test(key)),
      String(pattern),
    ).toBe(true);
  for (const key of keys)
    expect(
      used.some((pattern) => pattern.test(key)),
      key,
    ).toBe(true);
});
