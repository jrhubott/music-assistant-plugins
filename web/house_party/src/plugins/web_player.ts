/**
 * Plays the party on this phone, for guests who listen in.
 *
 * The phone becomes a Sendspin player of the server, reached through the
 * server's own address, which the plugin then adds to the player of the party.
 */

import {
  SendspinPlayer,
  loadSendspinClientIdentity,
  type SendspinStorage,
} from "@sendspin/sendspin-js";
import { computed, reactive, ref, watch } from "vue";
import api, { ConnectionState } from "@/plugins/api";
import { PlaybackState } from "@/plugins/api/interfaces";
import { getToken } from "@/plugins/auth";
import { serverSocketUrl } from "@/plugins/location";

/** Whether the guest page wants a player; it follows the party's settings. */
export const partyListenInEnabled = ref(false);

export const webPlayer = reactive({
  /** The id of this player, once it is connected. */
  player_id: null as string | null,
  /** Goes up with every new player, also when the id stays the same. */
  player_generation: 0,
  /**
   * Unlock the audio of this browser. Listening in starts after the server
   * answers, which iOS only allows when a tap unlocked the audio before.
   */
  primeAudio(): boolean {
    if (!player) return false;
    if (isIOS) {
      player.unlock().catch((error) => {
        console.debug("Could not unlock the audio:", error);
      });
    }
    return true;
  },
});

const CONNECT_TIMEOUT_MS = 10_000;
const RETRY_DELAY_MS = 5000;

const isIOS =
  /iphone|ipad|ipod/i.test(navigator.userAgent) ||
  (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const isMobile = isIOS || /android/i.test(navigator.userAgent);

// Apart from the player of the Music Assistant app in the same browser
const storage: SendspinStorage = {
  getItem: (key) => localStorage.getItem(`house_party.${key}`),
  setItem: (key, value) => localStorage.setItem(`house_party.${key}`, value),
};

let player: SendspinPlayer | undefined;
let audioElement: HTMLAudioElement | undefined;
// Goes up whenever the player has to stop, so that one still connecting gives up
let attempt = 0;

// Two tabs share one identity, and the server keeps one player for it. The tab
// that is looked at gets it.
const otherTabs = new BroadcastChannel("house_party.web_player");
const tabInUse = ref(true);
otherTabs.onmessage = () => {
  tabInUse.value = false;
};
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") tabInUse.value = true;
});

const wanted = computed(
  () =>
    partyListenInEnabled.value &&
    tabInUse.value &&
    api.state.value === ConnectionState.READY,
);

watch(wanted, (isWanted) => {
  stop();
  if (isWanted) void start();
});

// Speakers that play together need the tighter correction, which is audible on
// one that plays by itself.
const correctionMode = computed(() => {
  const own = webPlayer.player_id ? api.players[webPlayer.player_id] : null;
  return own && (own.synced_to || own.group_members.length > 0)
    ? "sync"
    : "quality-local";
});
watch(correctionMode, (mode) => player?.setCorrectionMode(mode));

async function start(): Promise<void> {
  const current = ++attempt;
  otherTabs.postMessage("taken");
  try {
    const { clientId } = loadSendspinClientIdentity(storage);
    const socket = await openSocket(clientId);
    if (current !== attempt) {
      socket.close();
      return;
    }
    socket.addEventListener("close", () => {
      if (current === attempt) retry();
    });
    player = new SendspinPlayer({
      webSocket: socket,
      storage,
      audioElement: isMobile ? getAudioElement() : undefined,
      clientName: `House Party (${deviceName()})`,
      manufacturer: navigator.vendor || "Unknown",
      softwareVersion: navigator.userAgent,
      // the server knows its own web player, which it pairs by itself, by this
      productName: "Web Player",
      codecs: ["opus", "flac"],
      requiredLeadTimeMs: 250,
      minBufferMs: 500,
      correctionMode: correctionMode.value,
    });
    await player.connect();
    if (current !== attempt) return;
    webPlayer.player_generation++;
    webPlayer.player_id = clientId;
    await pair(player);
  } catch (error) {
    console.warn("Could not start the player for listening in:", error);
    if (current === attempt) retry();
  }
}

function stop(): void {
  attempt++;
  webPlayer.player_id = null;
  player?.destroy(wanted.value ? "restart" : "user_request");
  player = undefined;
}

function retry(): void {
  stop();
  const current = attempt;
  setTimeout(() => {
    if (wanted.value && current === attempt) void start();
  }, RETRY_DELAY_MS);
}

/** Let the server trust this player, which needs no one to confirm it. */
async function pair(newPlayer: SendspinPlayer): Promise<void> {
  try {
    await api.sendCommand(
      "sendspin/pair_web_player",
      { pairing_token: newPlayer.pairingToken },
      { suppressGlobalError: true },
    );
  } catch (error) {
    console.warn("Could not pair the player for listening in:", error);
  }
}

/** Connect to the players' side of the server, signed in. */
function openSocket(clientId: string): Promise<WebSocket> {
  return new Promise((resolve, reject) => {
    const socket = new WebSocket(`${serverSocketUrl}/sendspin`);
    socket.binaryType = "arraybuffer";
    const timeout = setTimeout(() => {
      socket.close();
      reject(new Error("The server did not answer"));
    }, CONNECT_TIMEOUT_MS);
    socket.onopen = () => {
      const token = getToken();
      socket.send(JSON.stringify({ type: "auth", token, client_id: clientId }));
    };
    // the first answer says that the sign-in worked
    socket.onmessage = () => {
      clearTimeout(timeout);
      socket.onopen = socket.onmessage = socket.onclose = null;
      resolve(socket);
    };
    socket.onclose = (event) => {
      clearTimeout(timeout);
      reject(new Error(`The server closed the connection: ${event.reason}`));
    };
  });
}

/** The element phones play through, so the sound goes on with the screen off. */
function getAudioElement(): HTMLAudioElement {
  if (audioElement) return audioElement;
  const element = document.createElement("audio");
  element.hidden = true;
  document.body.append(element);
  // a call or another app pauses it, and nothing else starts it again
  element.addEventListener("pause", () => {
    const own = webPlayer.player_id ? api.players[webPlayer.player_id] : null;
    if (player?.isPlaying && own?.playback_state === PlaybackState.PLAYING) {
      element.play().catch((error) => {
        console.warn("Could not resume the audio:", error);
      });
    }
  });
  audioElement = element;
  return element;
}

function deviceName(): string {
  const names = ["iPhone", "iPad", "Android", "Windows", "Mac", "Linux"];
  return (
    names.find((name) => navigator.userAgent.includes(name)) ?? "Web browser"
  );
}
