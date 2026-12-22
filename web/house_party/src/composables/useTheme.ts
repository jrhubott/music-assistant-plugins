/** Light or dark: what the device asks for, until someone picks one here. */

import { useColorMode } from "@vueuse/core";
import { computed } from "vue";

const mode = useColorMode({ storageKey: "house_party.theme" });

export const isDark = computed(() => mode.value === "dark");

export function toggleTheme() {
  mode.value = isDark.value ? "light" : "dark";
}
