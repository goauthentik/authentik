import { WebsocketClient } from "#common/ws/WebSocketClient";

import { SessionContextController } from "#elements/controllers/SessionContextController";

import { CoreApi, SessionUser } from "@goauthentik/api";

import { afterEach, expect, test, vi } from "vitest";

import { LitElement } from "lit";

// Observe connection decisions without opening a network connection.
vi.mock("#common/ws/WebSocketClient", () => ({
    WebsocketClient: { connect: vi.fn(), close: vi.fn() },
}));

class SessionHost extends LitElement {
    readonly controller = new SessionContextController(this);

    constructor() {
        super();
        this.addController(this.controller);
    }
}

customElements.define("ak-test-session-websocket-host", SessionHost);

function session(pk: number): SessionUser {
    return {
        user: {
            pk,
            username: "test",
            name: "Test",
            uid: "test",
            avatar: "",
            isSuperuser: false,
            isActive: true,
            isCurrent: true,
            groups: [],
            roles: [],
            settings: {},
            systemPermissions: [],
        },
        users: [],
    };
}

let host: SessionHost;

afterEach(() => {
    host?.remove();
    vi.restoreAllMocks();
    vi.clearAllMocks();
});

test("waits for an authenticated session before connecting", async () => {
    const pending = Promise.withResolvers<SessionUser>();
    vi.spyOn(CoreApi.prototype, "coreUsersMeRetrieve").mockReturnValue(pending.promise);
    host = new SessionHost();
    document.body.append(host);

    expect(WebsocketClient.connect).not.toHaveBeenCalled();
    pending.resolve(session(1));
    await expect.poll(() => vi.mocked(WebsocketClient.connect).mock.calls.length).toBe(1);
});

test("does not connect for a guest session", async () => {
    vi.spyOn(CoreApi.prototype, "coreUsersMeRetrieve").mockResolvedValue(session(-1));
    host = new SessionHost();
    document.body.append(host);

    await expect.poll(() => vi.mocked(WebsocketClient.close).mock.calls.length).toBe(1);
    expect(WebsocketClient.connect).not.toHaveBeenCalled();
});

test("closes the connection when the refreshed session becomes anonymous", async () => {
    const retrieve = vi
        .spyOn(CoreApi.prototype, "coreUsersMeRetrieve")
        .mockResolvedValue(session(1));

    host = new SessionHost();
    document.body.append(host);
    await expect.poll(() => vi.mocked(WebsocketClient.connect).mock.calls.length).toBe(1);

    retrieve.mockResolvedValue(session(-1));
    await host.controller.refresh();

    expect(WebsocketClient.close).toHaveBeenCalledOnce();
});

test("does not connect when a session response arrives after removal", async () => {
    const pending = Promise.withResolvers<SessionUser>();
    vi.spyOn(CoreApi.prototype, "coreUsersMeRetrieve").mockReturnValue(pending.promise);
    host = new SessionHost();
    document.body.append(host);
    host.remove();
    pending.resolve(session(1));
    await pending.promise;
    await expect.poll(() => vi.mocked(WebsocketClient.close).mock.calls.length).toBe(2);

    expect(WebsocketClient.connect).not.toHaveBeenCalled();
});
