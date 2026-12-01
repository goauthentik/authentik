export enum BroadcastMessageType {
    Discover = "discover",
    Continue = "continue",
    Exit = "exit",
    DiscoverReply = "discoverReply",
    SignInStarted = "signInStarted",
}

export interface BroadcastMessageDiscover {
    type: BroadcastMessageType.Discover;
    /**
     * The tab ID of the sender. This is used to prevent responding to your own messages.
     */
    sender: string;
}

export interface BroadcastMessageDiscoverReply {
    type: BroadcastMessageType.DiscoverReply;
    /**
     * The tab ID of the sender. This is used to prevent responding to your own messages.
     */
    sender: string;
    /**
     * When the source sign-in the sender is waiting on started, in milliseconds since the epoch.
     */
    signInStartedAt?: number | null;
}

export interface BroadcastMessageSignInStarted {
    type: BroadcastMessageType.SignInStarted;
    /**
     * The tab ID of the sender. This is used to prevent responding to your own messages.
     */
    sender: string;
    /**
     * When the sender left for the source, in milliseconds since the epoch.
     */
    startedAt: number;
}

export interface BroadcastMessageExit {
    type: BroadcastMessageType.Exit;
    /**
     * The tab ID of the sender. This is used to prevent responding to your own messages.
     */
    sender: string;
    /**
     * The resume ID of the tab. This is used to continue the tab's operation.
     */
    resumeID: string | null;
}

export interface BroadcastMessageContinue {
    type: BroadcastMessageType.Continue;
    /**
     * The tab ID of the sender. This is used to prevent responding to your own messages.
     */
    sender: string;
    /**
     * The tab ID of the target tab. This is used to direct the message to a specific tab.
     */
    target: string;
    /**
     * The resume ID of the tab. This is used to continue the tab's operation.
     */
    resumeID: string | null;
}

export type BroadcastMessage =
    | BroadcastMessageDiscover
    | BroadcastMessageDiscoverReply
    | BroadcastMessageExit
    | BroadcastMessageContinue
    | BroadcastMessageSignInStarted;
