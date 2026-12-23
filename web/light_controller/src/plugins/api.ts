/**
 * Talks to the plugin, over addresses below the page's own.
 *
 * The server opens the page at a short-lived address and runs it as the user
 * who opened it, so there is no login.
 */

import { ref } from "vue";

export type ConnectionProblem = "offline" | "expired" | "forbidden" | null;

/** Why the page cannot reach the plugin, or null while it can. */
export const connectionProblem = ref<ConnectionProblem>(null);

/** A command that failed; the texts have a reason for each code. */
export class CommandError extends Error {
  constructor(readonly code: string) {
    super(code);
  }
}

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
  } catch {
    if (connectionProblem.value === null) connectionProblem.value = "offline";
    throw new CommandError("offline");
  }
  if (response.ok) {
    if (connectionProblem.value === "offline") connectionProblem.value = null;
    return (await response.json()) as T;
  }
  // the address ends when the zone starts again, and after a while without use
  if (response.status === 410) connectionProblem.value = "expired";
  if (response.status === 403) connectionProblem.value = "forbidden";
  let code = connectionProblem.value ?? "failed";
  try {
    code = ((await response.json()) as { code?: string }).code ?? code;
  } catch {
    // the server itself answers in plain text
  }
  throw new CommandError(code);
}

const RETRY_MS = 5000;

/**
 * Listen for changes. The open request also keeps the address of the page alive.
 *
 * `onChange` gets who made a change: empty for the server, and also after the
 * connection was away.
 */
export function listen(onChange: (source: string) => void): void {
  const source = new EventSource("events");
  let wasOpen = false;
  source.onopen = () => {
    if (connectionProblem.value === "offline") connectionProblem.value = null;
    // changes made while the connection was away were missed
    if (wasOpen) onChange("");
    wasOpen = true;
  };
  source.onmessage = (message: MessageEvent<string>) =>
    onChange(JSON.parse(message.data) as string);
  source.onerror = () => {
    // a browser gives up by itself when the server answers with an error
    if (source.readyState !== EventSource.CLOSED) return;
    source.close();
    // says whether the address has expired, which an event stream does not
    onChange("");
    setTimeout(() => {
      const problem = connectionProblem.value;
      if (problem === null || problem === "offline") listen(onChange);
    }, RETRY_MS);
  };
}
