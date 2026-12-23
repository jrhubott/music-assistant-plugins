/**
 * Talks to House DJ, over addresses below the page's own.
 *
 * The server opens the page at a short-lived address and runs it as the user
 * who opened it, so there is no login.
 */

import { ref } from "vue";

export type ConnectionProblem = "offline" | "expired" | null;

/** Why the page cannot reach the server, or null while it can. */
export const connectionProblem = ref<ConnectionProblem>(null);

/** Run a command, and return its answer. */
export async function sendCommand<T>(
  command: string,
  args: Record<string, unknown> = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`api/${command}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(args),
    });
  } catch (error) {
    if (connectionProblem.value === null) connectionProblem.value = "offline";
    throw error;
  }
  if (response.status === 410) connectionProblem.value = "expired";
  if (response.ok) {
    if (connectionProblem.value === "offline") connectionProblem.value = null;
    return (await response.json()) as T;
  }
  const text = await response.text();
  let message = text;
  try {
    message = (JSON.parse(text) as { message: string }).message;
  } catch {
    // the server itself answers in plain text
  }
  throw new Error(message || response.statusText);
}

type Loader = () => Promise<unknown>;
const loaders = new Map<string, Loader>();

/** Load something again each time the server says that it changed. */
export function reloadOn(event: string, loader: Loader): void {
  loaders.set(event, loader);
}

const RETRY_MS = 5000;

/** Listen for changes. The open request also keeps the address of the page alive. */
export function listen(): void {
  const source = new EventSource("events");
  let wasOpen = false;
  source.onopen = () => {
    if (connectionProblem.value === "offline") connectionProblem.value = null;
    // changes made while the connection was away were missed
    if (wasOpen) {
      for (const loader of loaders.values()) loader().catch(() => undefined);
    }
    wasOpen = true;
  };
  source.onmessage = (message: MessageEvent<string>) => {
    loaders
      .get(message.data)?.()
      .catch(() => undefined);
  };
  source.onerror = () => {
    // a browser gives up by itself when the server answers with an error
    if (source.readyState !== EventSource.CLOSED) return;
    source.close();
    setTimeout(() => void reconnect(), RETRY_MS);
  };
}

async function reconnect(): Promise<void> {
  // says whether the address has expired, which an event stream does not
  await sendCommand("context").catch(() => undefined);
  if (connectionProblem.value === "expired") return;
  for (const loader of loaders.values()) loader().catch(() => undefined);
  listen();
}
