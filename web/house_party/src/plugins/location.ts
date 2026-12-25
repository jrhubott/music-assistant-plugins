/**
 * Where this page was opened, and where that puts the server.
 *
 * The server may sit below a path of a reverse proxy or of Home Assistant, so
 * every address is worked out from the page's own.
 */

import { readScreenOptions } from "@/helpers/screen_options";

const ROUTE = "/house_party/";

const { origin, pathname } = window.location;
const routeStart = pathname.lastIndexOf(ROUTE);

/** The address of the server, without a slash at the end. */
export const serverUrl =
  origin + (routeStart > 0 ? pathname.slice(0, routeStart) : "");

/** The same address for a WebSocket. */
export const serverSocketUrl = serverUrl.replace(/^http/, "ws");

export const page: "guest" | "screen" = pathname.endsWith("/screen")
  ? "screen"
  : "guest";

/** What the link sets for this screen alone. */
export const screenOptions = readScreenOptions(
  page === "screen" ? window.location.search : "",
);
