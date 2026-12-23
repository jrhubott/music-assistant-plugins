import { onUnmounted, type Ref } from "vue";

/** Let the browser ask before the page closes with unsaved changes. */
export function useLeaveWarning(dirty: Readonly<Ref<boolean>>): void {
  const warn = (event: BeforeUnloadEvent) => {
    if (dirty.value) event.preventDefault();
  };
  window.addEventListener("beforeunload", warn);
  onUnmounted(() => window.removeEventListener("beforeunload", warn));
}
