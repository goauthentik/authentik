/**
 * @file Reads whether a language server snapshot response differs from its base.
 */

interface SnapshotResponse {
    projects?: unknown[];
    changes?: {
        changedProjects?: Record<string, unknown> | null;
        removedProjects?: unknown[] | null;
    } | null;
}

/**
 * Whether a raw `getCurrentLanguageServerSnapshot` response, requested with a
 * base snapshot, reports any added, replaced, changed or removed project.
 * Unreadable responses count as changed.
 */
export function snapshotResponseChanged(response: string | undefined): boolean {
    if (!response) return true;

    let data: SnapshotResponse;

    try {
        data = JSON.parse(response) as SnapshotResponse;
    } catch {
        return true;
    }

    return (
        (data.projects?.length ?? 0) > 0 ||
        Object.keys(data.changes?.changedProjects ?? {}).length > 0 ||
        (data.changes?.removedProjects?.length ?? 0) > 0
    );
}
