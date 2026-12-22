/**
 * Signs this page in with the code in its link.
 *
 * - A guest opens the link in the QR code (`?join=`), which works until the
 *   party ends.
 * - A TV opens its own link (`?tv=`). The code in it lasts, but the token it is
 *   exchanged for does not, so the code is kept and exchanged again.
 * - The menu of Music Assistant opens the screen with a code that works once
 *   (`?code=`).
 */

import { ref } from "vue";
import api, { ApiCommandError } from "@/plugins/api";
import { page } from "@/plugins/location";

interface Session {
  code: string | null;
  token: string | null;
}

interface JoinCodeResult {
  success: boolean;
  access_token?: string;
  error?: string;
}

const STORAGE_KEY = `house_party.${page}.session`;
const ONE_TIME_CODE = "code";
const LASTING_CODES = page === "screen" ? ["tv"] : ["join"];
const DEVICE_NAME =
  page === "screen" ? "House Party Screen" : "House Party Guest";
// How long to wait before trying a refused link again: a TV is not reloaded by
// anyone, and too many failed attempts are refused for a while.
const RETRY_DELAY_MS = 60_000;

/** Why the link did not work, or null while it does. */
export const signInError = ref<string | null>(null);

let isOneTime = false;
const session = openSession();

/** The token this page is signed in with. */
export function getToken(): string | null {
  return session.token;
}

/** Sign the connection in and load the state of the server. */
export async function signIn(): Promise<void> {
  try {
    if (!(await useToken()) && !(await exchangeCode())) {
      setTimeout(() => {
        if (signInError.value !== null) api.reconnect();
      }, RETRY_DELAY_MS);
      return;
    }
    signInError.value = null;
    await api.fetchState();
  } catch (error) {
    // The connection dropped; the next one signs in again.
    console.warn("Could not sign in:", error);
  }
}

async function useToken(): Promise<boolean> {
  if (!session.token) return false;
  try {
    await api.sendCommand(
      "auth",
      { token: session.token, device_name: DEVICE_NAME },
      { suppressGlobalError: true },
    );
    return true;
  } catch (error) {
    if (!(error instanceof ApiCommandError)) throw error;
    session.token = null;
    saveSession();
    return false;
  }
}

async function exchangeCode(): Promise<boolean> {
  if (!session.code) {
    signInError.value = "";
    return false;
  }
  const result = await api.sendCommand<JoinCodeResult>(
    "auth/join_code/exchange",
    { code: session.code },
    { suppressGlobalError: true },
  );
  if (!result.success || !result.access_token) {
    signInError.value = result.error ?? "";
    return false;
  }
  session.token = result.access_token;
  if (isOneTime) session.code = null;
  saveSession();
  return useToken();
}

/** Take the code from the address, or else the session this device had. */
function openSession(): Session {
  const url = new URL(window.location.href);
  const stored = loadSession();
  const lasting = LASTING_CODES.map((name) => url.searchParams.get(name)).find(
    Boolean,
  );
  if (lasting) {
    const code = lasting.toUpperCase();
    return stored?.code === code ? stored : { code, token: null };
  }
  const once = page === "screen" ? url.searchParams.get(ONE_TIME_CODE) : null;
  if (once) {
    // used up after this, so a reload must not try it again
    url.searchParams.delete(ONE_TIME_CODE);
    history.replaceState(null, "", url);
    // a browser that already has the TV link keeps it
    if (stored?.code) return stored;
    isOneTime = true;
    return { code: once.toUpperCase(), token: null };
  }
  return stored ?? { code: null, token: null };
}

function loadSession(): Session | null {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null");
  } catch {
    return null;
  }
}

function saveSession(): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(session));
  } catch (error) {
    // site data is blocked, as in a private window: signed in until it closes
    console.debug("Could not keep the session:", error);
  }
}
