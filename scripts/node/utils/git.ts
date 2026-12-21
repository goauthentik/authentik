import { $ } from "./commands.ts";

/**
 * Checks whether the given file has uncommitted changes in git.
 */
export async function gitStatus(
    filePath: string,
    cwd = process.cwd(),
): Promise<{ clean: boolean; available: boolean }> {
    return $`git status --porcelain ${filePath}`({ cwd })
        .then((output) => ({ clean: !output, available: true }))
        .catch(() => ({ clean: false, available: false }));
}

/**
 * Finds the root directory of the git repository containing the given directory.
 *
 * @returns The path to the git repository root.
 * @throws {Error} If the command fails (e.g., not a git repository).
 */
export function resolveRepoRoot(cwd = process.cwd()): Promise<string> {
    return $`git rev-parse --show-toplevel`({ cwd });
}

/**
 * Reads the URL of the given git remote.
 *
 * @throws {Error} If the remote isn't configured.
 */
export function resolveRemoteURL(remote = "origin", cwd = process.cwd()): Promise<string> {
    return $`git remote get-url ${remote}`({ cwd });
}

/**
 * Checks whether a branch exists on the given remote.
 *
 * @returns The branch's commit SHA, or `null` when the remote has no such branch.
 */
export function resolveRemoteBranch(
    branch: string,
    remote = "origin",
    cwd = process.cwd(),
): Promise<string | null> {
    return $`git ls-remote --heads ${remote} refs/heads/${branch}`({ cwd })
        .then((output) => output.split(/\s+/)[0] || null)
        .catch(() => null);
}
