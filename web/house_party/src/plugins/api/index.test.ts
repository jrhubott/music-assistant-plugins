import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Api, ConnectionLostError, ConnectionState } from "@/plugins/api";
import { EventType } from "@/plugins/api/interfaces";

class FakeSocket {
  static readonly OPEN = 1;
  static last: FakeSocket;
  readyState = 1;
  sent: { command: string; message_id: string }[] = [];
  onmessage?: (message: { data: string }) => void;
  onclose?: () => void;

  constructor(readonly url: string) {
    FakeSocket.last = this;
  }
  send(data: string) {
    this.sent.push(JSON.parse(data));
  }
  receive(message: object) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
  drop() {
    this.readyState = 3;
    this.onclose?.();
  }
}

describe("Api", () => {
  let api: Api;

  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal("WebSocket", FakeSocket);
    api = new Api();
    api.connect();
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("joins the parts of a long answer", async () => {
    const result = api.sendCommand("list");
    const { message_id } = FakeSocket.last.sent[0];
    FakeSocket.last.receive({ message_id, result: [1, 2], partial: true });
    FakeSocket.last.receive({ message_id, result: [3] });
    expect(await result).toEqual([1, 2, 3]);
  });

  it("passes on what the server says about an error", async () => {
    const result = api.sendCommand("x", {}, { suppressGlobalError: true });
    const { message_id } = FakeSocket.last.sent[0];
    FakeSocket.last.receive({ message_id, error_code: 7, details: "No" });
    await expect(result).rejects.toMatchObject({ message: "No", errorCode: 7 });
  });

  it("gives up on commands when the connection drops, and connects again", async () => {
    const first = FakeSocket.last;
    const result = api.sendCommand("x");
    first.drop();
    await expect(result).rejects.toBeInstanceOf(ConnectionLostError);
    expect(api.state.value).toBe(ConnectionState.CONNECTING);
    vi.advanceTimersByTime(1000);
    expect(FakeSocket.last).not.toBe(first);
  });

  it("forgets a player that gets disabled", () => {
    const player = { player_id: "a", enabled: true };
    const event = EventType.PLAYER_UPDATED;
    FakeSocket.last.receive({ event, object_id: "a", data: player });
    expect(api.players.a).toBeDefined();
    const data = { ...player, enabled: false };
    FakeSocket.last.receive({ event, object_id: "a", data });
    expect(api.players.a).toBeUndefined();
  });

  it("calls back only for the object asked for", () => {
    const callback = vi.fn();
    const stop = api.subscribe(EventType.PLAYER_REMOVED, callback, "a");
    const event = EventType.PLAYER_REMOVED;
    FakeSocket.last.receive({ event, object_id: "b" });
    expect(callback).not.toHaveBeenCalled();
    FakeSocket.last.receive({ event, object_id: "a" });
    stop();
    FakeSocket.last.receive({ event, object_id: "a" });
    expect(callback).toHaveBeenCalledOnce();
  });
});
