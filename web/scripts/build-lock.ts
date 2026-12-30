/**
 * @file Cross-process PID lockfiles for coordinating web builds and asset copies.
 */

import { readFileSync, unlinkSync } from "node:fs";
import { open, readFile, stat, unlink } from "node:fs/promises";
import { resolve } from "node:path";
import { setTimeout as delay } from "node:timers/promises";

import { ConsoleLogger } from "#logger/node";
import { PackageRoot } from "#paths/node";

import type { BaseLogger } from "pino";

export const BuildLockPath = resolve(PackageRoot, ".build.pid.lock");
export const WatchLockPath = resolve(PackageRoot, ".watch.pid.lock");

const DEFAULT_POLL_INTERVAL_MS = 100;
const DEFAULT_TIMEOUT_MS = 5 * 60 * 1000;
const CORRUPT_LOCK_GRACE_MS = 2000;

const defaultLogger = ConsoleLogger.child({ name: "Lock" });

export interface LockInfo {
    pid: number;
    mode: string;
    startedAt: string;
}

export interface AcquireLockOptions {
    mode: string;
    /**
     * Wait until an active holder releases the lock instead of throwing immediately.
     * Defaults to `true`.
     */
    wait?: boolean;
    pollIntervalMs?: number;
    timeoutMs?: number;
    logger?: BaseLogger;
    /**
     * Override process liveness checks (primarily for unit tests).
     */
    isAlive?: (pid: number) => boolean;
}

export class BuildLockError extends Error {
    public readonly holder: LockInfo | null;

    constructor(message: string, holder: LockInfo | null = null) {
        super(message);
        this.name = "BuildLockError";
        this.holder = holder;
    }
}

export function isErrnoException(error: unknown): error is NodeJS.ErrnoException {
    return Error.isError(error) && "code" in error && typeof error.code === "string";
}

export function isProcessAlive(pid: number): boolean {
    if (!Number.isInteger(pid) || pid <= 0) {
        return false;
    }

    try {
        process.kill(pid, 0);

        return true;
    } catch (error) {
        if (isErrnoException(error) && error.code === "EPERM") {
            return true;
        }

        return false;
    }
}

function parseLockInfo(raw: string): LockInfo | null {
    try {
        const parsed: unknown = JSON.parse(raw);

        if (
            typeof parsed === "object" &&
            parsed !== null &&
            "pid" in parsed &&
            typeof parsed.pid === "number" &&
            Number.isInteger(parsed.pid) &&
            parsed.pid > 0 &&
            "mode" in parsed &&
            typeof parsed.mode === "string" &&
            "startedAt" in parsed &&
            typeof parsed.startedAt === "string"
        ) {
            return {
                pid: parsed.pid,
                mode: parsed.mode,
                startedAt: parsed.startedAt,
            };
        }
    } catch {
        // Ignore truncated or malformed lock files; handled by grace period below.
    }

    return null;
}

const heldLocks = new Map<string, number>();
let exitHookRegistered = false;

function removeOwnedLockSync(lockPath: string): void {
    try {
        const info = parseLockInfo(readFileSync(lockPath, "utf8"));

        if (info?.pid === process.pid) {
            unlinkSync(lockPath);
        }
    } catch {
        // Best-effort cleanup on process exit.
    }
}

function ensureExitHook(): void {
    if (exitHookRegistered) {
        return;
    }

    exitHookRegistered = true;

    process.on("exit", () => {
        for (const lockPath of heldLocks.keys()) {
            removeOwnedLockSync(lockPath);
        }

        heldLocks.clear();
    });
}

async function removeOwnedLock(lockPath: string): Promise<void> {
    try {
        const info = parseLockInfo(await readFile(lockPath, "utf8"));

        if (info?.pid !== process.pid) {
            return;
        }

        await unlink(lockPath);
    } catch (error) {
        if (isErrnoException(error) && error.code === "ENOENT") {
            return;
        }

        throw error;
    }
}

async function tryCreateLockFile(lockPath: string, info: LockInfo): Promise<boolean> {
    let handle;

    try {
        handle = await open(lockPath, "wx");
    } catch (error) {
        if (isErrnoException(error) && error.code === "EEXIST") {
            return false;
        }

        throw error;
    }

    try {
        await handle.writeFile(JSON.stringify(info), "utf8");

        return true;
    } catch (error) {
        await handle.close().catch(() => {});
        await unlink(lockPath).catch(() => {});
        throw error;
    } finally {
        await handle.close().catch(() => {});
    }
}

type ExistingLockState =
    | { status: "missing" }
    | { status: "writing" }
    | { status: "stale"; info: LockInfo | null }
    | { status: "active"; info: LockInfo };

async function inspectExistingLock(
    lockPath: string,
    isAlive: (pid: number) => boolean,
): Promise<ExistingLockState> {
    let raw: string;

    try {
        raw = await readFile(lockPath, "utf8");
    } catch (error) {
        if (isErrnoException(error) && error.code === "ENOENT") {
            return { status: "missing" };
        }

        throw error;
    }

    const info = parseLockInfo(raw);

    if (!info) {
        try {
            const lockStat = await stat(lockPath);

            if (Date.now() - lockStat.mtimeMs < CORRUPT_LOCK_GRACE_MS) {
                return { status: "writing" };
            }
        } catch (error) {
            if (isErrnoException(error) && error.code === "ENOENT") {
                return { status: "missing" };
            }
        }

        return { status: "stale", info: null };
    }

    if (!isAlive(info.pid)) {
        return { status: "stale", info };
    }

    return { status: "active", info };
}

function createReleaseHandle(lockPath: string): () => Promise<void> {
    let released = false;

    return async () => {
        if (released) {
            return;
        }

        released = true;

        const depth = heldLocks.get(lockPath) ?? 0;

        if (depth > 1) {
            heldLocks.set(lockPath, depth - 1);

            return;
        }

        heldLocks.delete(lockPath);
        await removeOwnedLock(lockPath);
    };
}

/**
 * Acquire a cross-process PID lockfile at `lockPath`.
 *
 * Re-entrant within the same process: nested acquisitions increment an in-process
 * reference count and only unlink the lockfile when the outermost holder releases.
 */
export async function acquireLock(
    lockPath: string,
    {
        mode,
        wait = true,
        pollIntervalMs = DEFAULT_POLL_INTERVAL_MS,
        timeoutMs = DEFAULT_TIMEOUT_MS,
        logger = defaultLogger,
        isAlive = isProcessAlive,
    }: AcquireLockOptions,
): Promise<() => Promise<void>> {
    const existingDepth = heldLocks.get(lockPath) ?? 0;

    if (existingDepth > 0) {
        heldLocks.set(lockPath, existingDepth + 1);

        return createReleaseHandle(lockPath);
    }

    const deadline = Date.now() + timeoutMs;
    let loggedHolderPid: number | null = null;

    while (true) {
        const created = await tryCreateLockFile(lockPath, {
            pid: process.pid,
            mode,
            startedAt: new Date().toISOString(),
        });

        if (created) {
            ensureExitHook();
            heldLocks.set(lockPath, 1);

            return createReleaseHandle(lockPath);
        }

        const state = await inspectExistingLock(lockPath, isAlive);

        if (state.status === "missing") {
            continue;
        }

        if (state.status === "stale") {
            logger.debug(
                state.info
                    ? `Removing stale ${state.info.mode} lock from exited PID ${state.info.pid}`
                    : `Removing unreadable stale lock at ${lockPath}`,
            );

            await unlink(lockPath).catch((error) => {
                if (!isErrnoException(error) || error.code !== "ENOENT") {
                    throw error;
                }
            });

            continue;
        }

        if (state.status === "active") {
            if (!wait) {
                throw new BuildLockError(
                    `Another web ${state.info.mode} process is already running (PID ${state.info.pid}).`,
                    state.info,
                );
            }

            if (loggedHolderPid !== state.info.pid) {
                loggedHolderPid = state.info.pid;

                logger.info(
                    `⏳ Waiting for web ${state.info.mode} lock held by PID ${state.info.pid}...`,
                );
            }
        }

        if (Date.now() >= deadline) {
            if (state.status === "active") {
                throw new BuildLockError(
                    `Timed out waiting for web ${state.info.mode} lock held by PID ${state.info.pid}.`,
                    state.info,
                );
            }

            throw new BuildLockError(`Timed out waiting for lock at ${lockPath}.`);
        }

        await delay(pollIntervalMs);
    }
}

export async function acquireBuildLock(
    mode: string,
    options: Omit<AcquireLockOptions, "mode"> = {},
): Promise<() => Promise<void>> {
    return acquireLock(BuildLockPath, { ...options, mode });
}

export async function withBuildLock<T>(
    mode: string,
    fn: () => Promise<T>,
    options: Omit<AcquireLockOptions, "mode"> = {},
): Promise<T> {
    const release = await acquireBuildLock(mode, options);

    try {
        return await fn();
    } finally {
        await release();
    }
}
