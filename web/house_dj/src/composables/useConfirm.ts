/** Asks before something is lost; ConfirmDialog shows the question. */

import { ref } from "vue";

export interface Question {
  title: string;
  message: string;
  confirmLabel: string;
  onConfirm: () => unknown;
}

export const question = ref<Question | null>(null);

export function confirm(asked: Question): void {
  question.value = asked;
}
