import { AppEvent } from "./Timeline.component";

let currentId = 0;

const sample = (message: string, created: Date): AppEvent => {
    currentId += 1;

    return {
        id: `${currentId}`,
        created,
        message,
    };
};

// Local times, because the timeline groups by the viewer's day. Newest first.
export const timelineEvents: AppEvent[] = [
    sample("Model updated", new Date(2026, 10, 10, 9, 42)),
    sample("model created", new Date(2026, 10, 10, 9, 40)),
    sample("Sign in: Admin", new Date(2026, 10, 10, 9, 31)),
    sample("Sign in failed: anonymoususer", new Date(2026, 10, 10, 9, 30)),
    sample("System exception", new Date(2026, 10, 9, 17, 5)),
    sample("model deleted: Users:4", new Date(2026, 10, 9, 16, 20)),
    sample("Secret viewed", new Date(2026, 10, 9, 11, 2)),
    sample("Unhandled event", new Date(2026, 10, 9, 0, 1)),
];
