/** Light or dark, as the device asks. The sandbox of the page has no storage for a choice. */

import { usePreferredDark } from "@vueuse/core";
import { watchEffect } from "vue";

export const isDark = usePreferredDark();

watchEffect(() => {
  document.documentElement.classList.toggle("dark", isDark.value);
});
