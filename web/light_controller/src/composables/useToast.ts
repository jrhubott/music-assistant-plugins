/** A short message at the bottom of the page. */

import { ref } from "vue";

const SHOWN_MS = 4000;

export const toast = ref("");
let timer: ReturnType<typeof setTimeout> | undefined;

export function showToast(text: string): void {
  toast.value = text;
  clearTimeout(timer);
  timer = setTimeout(() => (toast.value = ""), SHOWN_MS);
}
