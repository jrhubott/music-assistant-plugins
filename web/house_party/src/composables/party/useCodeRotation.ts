/** Takes turns between the party code and the Top DJs in the tile they share. */

import { computed, onScopeDispose, ref, watch, type Ref } from "vue";

// Longer than the list, so the code stays while someone aims their phone at it
const CODE_MS = 20_000;
const LIST_MS = 10_000;

export function useCodeRotation(hasCode: Ref<boolean>, hasList: Ref<boolean>) {
  const codeTurn = ref(true);
  let timer: ReturnType<typeof setTimeout> | undefined;

  const next = () => {
    timer = setTimeout(
      () => {
        codeTurn.value = !codeTurn.value;
        next();
      },
      codeTurn.value ? CODE_MS : LIST_MS,
    );
  };

  watch(
    [hasCode, hasList],
    ([code, list]) => {
      clearTimeout(timer);
      codeTurn.value = true;
      if (code && list) next();
    },
    { immediate: true },
  );

  onScopeDispose(() => clearTimeout(timer));

  return computed(() => hasCode.value && (!hasList.value || codeTurn.value));
}
