/**
 * The connection to the server: commands, events, and the players, queues and
 * providers these screens show.
 */

import { reactive, ref } from "vue";
import { toast } from "vue-sonner";
import {
  serverNow,
  startServerTimeSync,
  stopServerTimeSync,
} from "@/composables/useServerTime";
import { locale } from "@/plugins/i18n";
import { serverSocketUrl, serverUrl } from "@/plugins/location";
import {
  EventType,
  type EventMessage,
  type MediaType,
  type Player,
  type PlayerQueue,
  type ProviderIconVariant,
  type ProviderInstance,
  type ProviderManifest,
  type QueueItem,
  type SearchResults,
  type ServerInfoMessage,
  type Track,
} from "./interfaces";

export enum ConnectionState {
  CONNECTING = "connecting",
  /** The server answers, but this page is not signed in yet. */
  CONNECTED = "connected",
  /** Signed in, with the state of the server loaded. */
  READY = "ready",
}

export interface CommandOptions {
  /** Leave showing an error to the caller. */
  suppressGlobalError?: boolean;
}

/** Rejection of a command that the connection dropped before the answer. */
export class ConnectionLostError extends Error {
  constructor() {
    super("Connection lost");
    this.name = "ConnectionLostError";
  }
}

/** Rejection of a command the server refused, with its own explanation. */
export class ApiCommandError extends Error {
  constructor(
    message: string,
    readonly errorCode: number,
  ) {
    super(message);
    this.name = "ApiCommandError";
  }
}

interface ResultMessage {
  message_id: string;
  result?: unknown;
  partial?: boolean;
  error_code?: number;
  details?: string;
}

interface PendingCommand {
  resolve: (result: unknown) => void;
  reject: (error: Error) => void;
  partial: unknown[];
  suppressGlobalError: boolean;
}

type EventCallback = (event: EventMessage) => void;

const FIRST_RECONNECT_DELAY_MS = 1000;
const MAX_RECONNECT_DELAY_MS = 30_000;
// A missing or refused sign-in, which the sign-in shows itself
const SIGN_IN_ERROR_CODES = [20, 21];

export class Api {
  readonly baseUrl = serverUrl;
  readonly state = ref(ConnectionState.CONNECTING);
  readonly serverInfo = ref<ServerInfoMessage>();
  readonly players = reactive<Record<string, Player>>({});
  readonly queues = reactive<Record<string, PlayerQueue>>({});
  readonly queueElapsedTime = reactive<
    Record<string, { elapsed_time: number; elapsed_time_last_updated: number }>
  >({});
  readonly providers = reactive<Record<string, ProviderInstance>>({});
  readonly providerManifests = reactive<Record<string, ProviderManifest>>({});
  readonly providerIcons = reactive<Record<string, string | null>>({});

  private socket?: WebSocket;
  private reconnectDelay = FIRST_RECONNECT_DELAY_MS;
  private lastCommandId = 0;
  private readonly commands = new Map<string, PendingCommand>();
  private readonly listeners = new Set<{
    event: EventType;
    objectId?: string;
    callback: EventCallback;
  }>();

  /** Connect, and stay connected for the life of the page. */
  connect(): void {
    const socket = new WebSocket(`${serverSocketUrl}/ws`);
    this.socket = socket;
    socket.onmessage = (message) => this.handleMessage(message.data);
    socket.onclose = () => this.handleClose();
  }

  /** Close the connection; a new one is made right away. */
  reconnect(): void {
    this.reconnectDelay = 0;
    this.socket?.close();
  }

  sendCommand<Result = unknown>(
    command: string,
    args?: Record<string, unknown>,
    options?: CommandOptions,
  ): Promise<Result> {
    return new Promise((resolve, reject) => {
      if (this.socket?.readyState !== WebSocket.OPEN) {
        reject(new ConnectionLostError());
        return;
      }
      const messageId = String(++this.lastCommandId);
      this.commands.set(messageId, {
        resolve: resolve as (result: unknown) => void,
        reject,
        partial: [],
        suppressGlobalError: options?.suppressGlobalError ?? false,
      });
      this.socket.send(
        JSON.stringify({ command, message_id: messageId, args }),
      );
    });
  }

  /**
   * Call back on an event, for one object or for all of them.
   *
   * Returns a function that stops it.
   */
  subscribe(
    event: EventType,
    callback: EventCallback,
    objectId?: string,
  ): () => void {
    const listener = { event, callback, objectId };
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  }

  subscribe_multi(events: EventType[], callback: EventCallback): () => void {
    const unsubscribers = events.map((event) =>
      this.subscribe(event, callback),
    );
    return () => unsubscribers.forEach((unsubscribe) => unsubscribe());
  }

  /** Load the state of the server, once signed in. */
  async fetchState(): Promise<void> {
    const [players, queues, manifests, providers] = await Promise.all([
      this.sendCommand<Player[]>("players/all"),
      this.sendCommand<PlayerQueue[]>("player_queues/all"),
      this.sendCommand<ProviderManifest[]>("providers/manifests"),
      this.sendCommand<ProviderInstance[]>("providers"),
    ]);
    replaceAll(this.players, players, (player) => player.player_id);
    replaceAll(this.queues, queues, (queue) => queue.queue_id);
    replaceAll(this.providerManifests, manifests, (prov) => prov.domain);
    replaceAll(this.providers, providers, (prov) => prov.instance_id);
    queues.forEach((queue) => this.setElapsedTime(queue));
    this.state.value = ConnectionState.READY;
    // What the screens fetched before the connection dropped may be out of
    // date. They all start over when the providers change.
    this.signal({ event: EventType.PROVIDERS_UPDATED, data: providers });
  }

  getPlayerQueueItems(
    queue_id: string,
    limit: number,
    offset: number,
  ): Promise<QueueItem[]> {
    return this.sendCommand("player_queues/items", { queue_id, limit, offset });
  }

  /** Get the plain and the synced lyrics of a track. */
  getTrackLyrics(track: Track): Promise<[string | null, string | null]> {
    return this.sendCommand(
      "metadata/get_track_lyrics",
      { track },
      { suppressGlobalError: true },
    );
  }

  search(
    search_query: string,
    media_types?: MediaType[],
    limit?: number,
    providers?: string[],
  ): Promise<SearchResults> {
    return this.sendCommand("music/search", {
      search_query,
      media_types,
      limit,
      providers,
    });
  }

  /** Get every track of an artist, as far as the source lists them. */
  getArtistTracks(
    item_id: string,
    provider_instance_id_or_domain: string,
  ): Promise<Track[]> {
    return this.sendCommand("music/artists/artist_tracks", {
      item_id,
      provider_instance_id_or_domain,
      limit: 0,
    });
  }

  getArtistTopTracks(
    item_id: string,
    provider_instance_id_or_domain: string,
  ): Promise<Track[]> {
    return this.sendCommand("music/artists/top_tracks", {
      item_id,
      provider_instance_id_or_domain,
    });
  }

  /** Load the icon of a provider into `providerIcons`. */
  async loadProviderIcon(
    provider: string,
    variant: ProviderIconVariant,
  ): Promise<void> {
    const key = `${provider}:${variant}`;
    if (key in this.providerIcons) return;
    this.providerIcons[key] = null;
    try {
      this.providerIcons[key] = await this.sendCommand<string | null>(
        "providers/icon",
        { provider, variant },
        { suppressGlobalError: true },
      );
    } catch (error) {
      delete this.providerIcons[key];
      console.debug(`Could not load the icon of ${provider}:`, error);
    }
  }

  private handleClose(): void {
    this.state.value = ConnectionState.CONNECTING;
    stopServerTimeSync();
    const pending = [...this.commands.values()];
    this.commands.clear();
    pending.forEach((command) => command.reject(new ConnectionLostError()));
    this.signal({ event: EventType.DISCONNECTED });
    setTimeout(() => this.connect(), this.reconnectDelay);
    this.reconnectDelay = Math.min(
      Math.max(this.reconnectDelay * 1.5, FIRST_RECONNECT_DELAY_MS),
      MAX_RECONNECT_DELAY_MS,
    );
  }

  private handleMessage(data: string): void {
    const message = JSON.parse(data);
    if ("event" in message) this.handleEvent(message);
    else if ("message_id" in message) this.handleResult(message);
    else if ("server_version" in message) this.handleServerInfo(message);
  }

  private handleServerInfo(info: ServerInfoMessage): void {
    this.reconnectDelay = FIRST_RECONNECT_DELAY_MS;
    this.serverInfo.value = info;
    this.state.value = ConnectionState.CONNECTED;
    const quiet = { suppressGlobalError: true };
    this.sendCommand("translations/set_locale", { locale }, quiet).catch(
      (error) => console.debug("Could not set the language:", error),
    );
    startServerTimeSync(() => this.sendCommand("time", undefined, quiet));
    this.signal({ event: EventType.CONNECTED });
  }

  private handleResult(message: ResultMessage): void {
    const command = this.commands.get(message.message_id);
    if (!command) return;
    if (message.error_code !== undefined) {
      const text = message.details || String(message.error_code);
      this.commands.delete(message.message_id);
      if (
        !command.suppressGlobalError &&
        !SIGN_IN_ERROR_CODES.includes(message.error_code)
      ) {
        toast.error(text);
      }
      command.reject(new ApiCommandError(text, message.error_code));
      return;
    }
    // long lists come in parts
    if (Array.isArray(message.result)) command.partial.push(...message.result);
    if (message.partial) return;
    this.commands.delete(message.message_id);
    command.resolve(
      Array.isArray(message.result) ? command.partial : message.result,
    );
  }

  private handleEvent(message: EventMessage): void {
    const { event, object_id: objectId, data } = message;
    switch (event) {
      case EventType.QUEUE_ADDED:
      case EventType.QUEUE_UPDATED: {
        const queue = data as PlayerQueue;
        this.queues[queue.queue_id] = queue;
        this.setElapsedTime(queue);
        break;
      }
      case EventType.QUEUE_TIME_UPDATED:
        // comes without a timestamp, so it counts from its arrival
        if (objectId && objectId in this.queues) {
          this.queueElapsedTime[objectId] = {
            elapsed_time: data as unknown as number,
            elapsed_time_last_updated: serverNow(),
          };
        }
        break;
      case EventType.PLAYER_ADDED:
      case EventType.PLAYER_UPDATED: {
        const player = data as Player;
        // a player that gets disabled leaves with this last update
        if (player.enabled) this.players[player.player_id] = player;
        else this.dropPlayer(player.player_id);
        break;
      }
      case EventType.PLAYER_REMOVED:
        if (objectId) this.dropPlayer(objectId);
        break;
      case EventType.CORE_STATE_UPDATED:
        this.serverInfo.value = data as unknown as ServerInfoMessage;
        break;
      case EventType.PROVIDERS_UPDATED:
        replaceAll(
          this.providers,
          data as ProviderInstance[],
          (provider) => provider.instance_id,
        );
        break;
    }
    this.signal(message);
  }

  private signal(event: EventMessage): void {
    for (const listener of [...this.listeners]) {
      if (listener.event !== event.event) continue;
      if (listener.objectId && listener.objectId !== event.object_id) continue;
      listener.callback(event);
    }
  }

  private setElapsedTime(queue: PlayerQueue): void {
    this.queueElapsedTime[queue.queue_id] = {
      elapsed_time: queue.elapsed_time,
      elapsed_time_last_updated: queue.elapsed_time_last_updated,
    };
  }

  /** Forget a player that left the server, and its queue. */
  private dropPlayer(playerId: string): void {
    delete this.players[playerId];
    delete this.queues[playerId];
    delete this.queueElapsedTime[playerId];
  }
}

function replaceAll<T>(
  target: Record<string, T>,
  items: T[],
  id: (item: T) => string,
): void {
  const fresh = Object.fromEntries(items.map((item) => [id(item), item]));
  for (const key of Object.keys(target)) {
    if (!(key in fresh)) delete target[key];
  }
  Object.assign(target, fresh);
}

export const api = new Api();
export default api;
