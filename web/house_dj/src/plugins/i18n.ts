/** The texts of the screens, in the language of the device. */

import { computed, shallowRef } from "vue";
import english from "@/translations/en.json";

type Messages = Record<string, string>;
type Values = readonly unknown[] | Record<string, unknown>;

const loaders = import.meta.glob<{ default: Messages }>([
  "../translations/*.json",
  "!../translations/en.json",
]);
const locales = Object.keys(loaders).map(
  (path) => path.match(/([^/]+)\.json$/)![1],
);

const messages = shallowRef<Messages>({});

/** The locale the server is asked to answer in. */
export let locale = "en";

/**
 * Find the best shipped locale: "zh-Hans-CN" tries "zh-hans-cn", "zh-hans" and
 * "zh", then any other variant of the language.
 */
export function resolveLocale(
  requested: string,
  available: readonly string[],
): string {
  const comparable = (name: string) => name.toLowerCase().replaceAll("_", "-");
  const subtags = comparable(requested).split("-");
  for (let length = subtags.length; length > 0; length--) {
    const candidate = subtags.slice(0, length).join("-");
    const match = available.find((name) => comparable(name) === candidate);
    if (match) return match;
  }
  if (subtags[0] === "en") return "en";
  return (
    available.find((name) => comparable(name).split("-")[0] === subtags[0]) ??
    "en"
  );
}

/** Load the texts for the language of the device. */
export async function loadLocale(requested = navigator.language) {
  const name = resolveLocale(requested, locales);
  if (name === "en") return;
  try {
    messages.value = (await loaders[`../translations/${name}.json`]()).default;
    locale = name;
    document.documentElement.lang = name.replaceAll("_", "-");
  } catch (error) {
    console.warn(`Could not load the texts for ${name}:`, error);
  }
}

/** Return a text, with its {placeholders} filled in. */
export function $t(key: string, values?: Values): string {
  const text = messages.value[key] ?? (english as Messages)[key];
  if (text === undefined) {
    console.warn(`There is no text for ${key}`);
    return key;
  }
  if (!values) return text;
  return text.replace(/\{\s*(\w+)\s*\}/g, (placeholder, name: string) => {
    const value = (values as Record<string, unknown>)[name];
    return value === undefined ? placeholder : String(value);
  });
}

/** Write a locale as browsers and voices do: "pt_BR" becomes "pt-BR". */
export function canonicalizeLocale(name: string): string {
  const tag = name.replaceAll("_", "-");
  try {
    return Intl.getCanonicalLocales(tag)[0] ?? tag;
  } catch {
    return tag;
  }
}

/** The languages a host can speak: those that Music Assistant is translated into. */
export const languageOptions = computed(() => {
  const names = new Intl.DisplayNames([canonicalizeLocale(locale), "en"], {
    type: "language",
  });
  return ["en", ...locales]
    .map((name) => canonicalizeLocale(name))
    .map((value) => ({ value, label: names.of(value) ?? value }))
    .sort((a, b) => a.label.localeCompare(b.label));
});
