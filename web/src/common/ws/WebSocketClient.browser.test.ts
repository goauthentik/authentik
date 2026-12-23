import type { WebsocketClient as Client } from "#common/ws/WebSocketClient";

import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from "vitest";

// Keep transport lifecycle tests independent of a running authentik server.
vi.mock("#elements/messages/MessageContainer", () => ({ showMessage: vi.fn() }));
vi.mock("#common/urls", () => ({ websocketURL: () => "ws://localhost/ws/client/" }));

const constructed = vi.fn();

class TestWebSocket extends EventTarget {
    static readonly CONNECTING = 0;
    static readonly OPEN = 1;
    static readonly CLOSED = 3;
    readyState = TestWebSocket.CONNECTING;

    constructor(public url: string | URL) {
        super();
        constructed();
    }

    close() {
        this.readyState = TestWebSocket.CLOSED;
        this.dispatchEvent(new Event("close"));
    }
}

let WebsocketClient: typeof Client;

beforeAll(async () => {
    vi.stubGlobal("WebSocket", TestWebSocket);
    ({ WebsocketClient } = await import("#common/ws/WebSocketClient"));
});

beforeEach(() => {
    vi.useFakeTimers();
    vi.spyOn(navigator, "webdriver", "get").mockReturnValue(false);
    constructed.mockClear();
});

afterEach(() => {
    WebsocketClient.close();
    vi.useRealTimers();
    vi.restoreAllMocks();
});

afterAll(() => vi.unstubAllGlobals());

function disconnect(client: Client) {
    Object.defineProperty(client, "readyState", { value: WebSocket.CLOSED, writable: true });
    client.dispatchEvent(new Event("close"));
}

test("reuses a pending connection when the session refreshes", () => {
    const first = WebsocketClient.connect();

    expect(WebsocketClient.connect()).toBe(first);
    expect(constructed).toHaveBeenCalledTimes(1);
});

test("does not reconnect when explicitly closed during the handshake", () => {
    WebsocketClient.connect();
    WebsocketClient.close();
    vi.advanceTimersByTime(1000);

    expect(WebsocketClient.connection).toBeNull();
    expect(constructed).toHaveBeenCalledTimes(1);
});

test("cancels a pending reconnect when the session ends", () => {
    const client = WebsocketClient.connect()!;
    disconnect(client);

    WebsocketClient.close();
    vi.advanceTimersByTime(1000);

    expect(WebsocketClient.connection).toBeNull();
    expect(constructed).toHaveBeenCalledTimes(1);
});

test("reconnects after an unexpected disconnect", () => {
    const client = WebsocketClient.connect()!;
    disconnect(client);
    vi.advanceTimersByTime(200);

    expect(constructed).toHaveBeenCalledTimes(2);
    expect(WebsocketClient.connection).not.toBe(client);
});

test("ignores a late close event from a replaced connection", () => {
    const first = WebsocketClient.connect()!;
    disconnect(first);
    vi.advanceTimersByTime(200);
    const replacement = WebsocketClient.connection;

    first.dispatchEvent(new Event("close"));
    vi.advanceTimersByTime(1000);

    expect(WebsocketClient.connection).toBe(replacement);
    expect(constructed).toHaveBeenCalledTimes(2);
});
