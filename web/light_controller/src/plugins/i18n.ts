/** The texts of the page. */

import english from "@/translations/en.json";

const texts: Record<string, string> = english;

/** Return a text, with its {placeholders} filled in. */
export function $t(
  key: string,
  values: Record<string, string | number> = {},
): string {
  const text = texts[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (placeholder, name: string) =>
    name in values ? String(values[name]) : placeholder,
  );
}

/** Return the text for one or for several, from `key.one` or `key.other`. */
export function $n(
  key: string,
  count: number,
  values: Record<string, string | number> = {},
): string {
  return $t(`${key}.${count === 1 ? "one" : "other"}`, { count, ...values });
}
