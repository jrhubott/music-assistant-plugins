import { onScopeDispose } from "vue";
import api from "@/plugins/api";
import { EventType } from "@/plugins/api/interfaces";

/** The address of the page's script, whose name changes with every build. */
export function scriptOf(page: Document): string | null {
  return (
    page
      .querySelector('script[type="module"][src]')
      ?.getAttribute("src")
      ?.split("/")
      .pop() ?? null
  );
}

const loadedScript = scriptOf(document);

/**
 * Reload the page when the plugin has a newer one, for screens that nobody
 * refreshes. An update restarts the server, so it looks after every reconnect.
 */
export function useReloadOnUpdate(): void {
  const check = async () => {
    try {
      const response = await fetch(window.location.pathname, {
        cache: "no-store",
      });
      if (!response.ok) return;
      const latest = scriptOf(
        new DOMParser().parseFromString(await response.text(), "text/html"),
      );
      if (latest && latest !== loadedScript) window.location.reload();
    } catch (error) {
      console.debug("Could not look for a newer page:", error);
    }
  };
  onScopeDispose(api.subscribe(EventType.CONNECTED, () => void check()));
}
