import { existsSync } from "node:fs";
import { mkdtemp, readFile, rm, unlink, utimes, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

import {
    acquireLock,
    BuildLockError,
    isProcessAlive,
    type LockInfo,
} from "../../scripts/build-lock.ts";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const silentLogger = {
    debug: vi.fn(),
    info: vi.fn(),
    warn: vi.fn(),
    error: vi.fn(),
} as unknown as Parameters<typeof acquireLock>[1]["logger"];

function writeLock(lockPath: string, info: LockInfo): Promise<void> {
    return writeFile(lockPath, JSON.stringify(info), "utf8");
}

describe("build-lock", () => {
    let tempDir: string;
    let lockPath: string;

    beforeEach(async () => {
        tempDir = await mkdtemp(join(tmpdir(), "ak-build-lock-"));
        lockPath = join(tempDir, ".build.pid.lock");
    });

    afterEach(async () => {
        await rm(tempDir, { recursive: true, force: true });
    });

    describe("acquireLock", () => {
        it("creates a lockfile with process metadata and removes it on release", async () => {
            const release = await acquireLock(lockPath, {
                mode: "build",
                logger: silentLogger,
            });

            const raw = await readFile(lockPath, "utf8");
            const parsed = JSON.parse(raw) as LockInfo;

            expect(parsed.pid).toBe(process.pid);
            expect(parsed.mode).toBe("build");
            expect(Number.isNaN(Date.parse(parsed.startedAt))).toBe(false);

            await release();

            expect(existsSync(lockPath)).toBe(false);
        });

        it("supports re-entrant acquisition within the same process", async () => {
            const releaseOuter = await acquireLock(lockPath, {
                mode: "build",
                logger: silentLogger,
            });

            const releaseInner = await acquireLock(lockPath, {
                mode: "assets",
                logger: silentLogger,
            });

            await releaseInner();
            // Double-releasing the inner handle must not decrement the outer lock.
            await releaseInner();

            expect(existsSync(lockPath)).toBe(true);

            await releaseOuter();

            expect(existsSync(lockPath)).toBe(false);
        });

        it("throws BuildLockError immediately when wait is false and a live holder owns the lock", async () => {
            const holder: LockInfo = {
                pid: 999999,
                mode: "watch",
                startedAt: new Date().toISOString(),
            };

            await writeLock(lockPath, holder);

            await expect(
                acquireLock(lockPath, {
                    mode: "watch",
                    wait: false,
                    logger: silentLogger,
                    isAlive: (pid) => pid === holder.pid,
                }),
            ).rejects.toMatchObject({
                name: "BuildLockError",
                holder,
            });

            expect(existsSync(lockPath)).toBe(true);
        });

        it("waits until an active lock is released when wait is true", async () => {
            const holder: LockInfo = {
                pid: 999999,
                mode: "build",
                startedAt: new Date().toISOString(),
            };

            await writeLock(lockPath, holder);

            const timer = setTimeout(() => {
                void unlink(lockPath);
            }, 30);

            try {
                const release = await acquireLock(lockPath, {
                    mode: "assets",
                    wait: true,
                    pollIntervalMs: 10,
                    timeoutMs: 1000,
                    logger: silentLogger,
                    isAlive: (pid) => pid === holder.pid,
                });

                const parsed = JSON.parse(await readFile(lockPath, "utf8")) as LockInfo;
                expect(parsed.pid).toBe(process.pid);
                expect(parsed.mode).toBe("assets");

                await release();
            } finally {
                clearTimeout(timer);
            }
        });

        it("throws BuildLockError when waiting exceeds timeoutMs", async () => {
            const holder: LockInfo = {
                pid: 999999,
                mode: "build",
                startedAt: new Date().toISOString(),
            };

            await writeLock(lockPath, holder);

            await expect(
                acquireLock(lockPath, {
                    mode: "build",
                    wait: true,
                    pollIntervalMs: 10,
                    timeoutMs: 35,
                    logger: silentLogger,
                    isAlive: (pid) => pid === holder.pid,
                }),
            ).rejects.toThrow(BuildLockError);
        });

        it("reclaims a stale lock whose PID is no longer alive", async () => {
            await writeLock(lockPath, {
                pid: 888888,
                mode: "watch",
                startedAt: new Date().toISOString(),
            });

            const release = await acquireLock(lockPath, {
                mode: "watch",
                wait: false,
                logger: silentLogger,
                isAlive: () => false,
            });

            const parsed = JSON.parse(await readFile(lockPath, "utf8")) as LockInfo;
            expect(parsed.pid).toBe(process.pid);

            await release();
        });

        it("reclaims a corrupt lockfile once past the write grace period", async () => {
            await writeFile(lockPath, "{truncated", "utf8");
            const past = new Date(Date.now() - 10_000);
            await utimes(lockPath, past, past);

            const release = await acquireLock(lockPath, {
                mode: "build",
                wait: false,
                logger: silentLogger,
            });

            const parsed = JSON.parse(await readFile(lockPath, "utf8")) as LockInfo;
            expect(parsed.pid).toBe(process.pid);

            await release();
        });

        it("does not unlink a lockfile if another process now owns it", async () => {
            const release = await acquireLock(lockPath, {
                mode: "build",
                logger: silentLogger,
            });

            await writeLock(lockPath, {
                pid: 777777,
                mode: "build",
                startedAt: new Date().toISOString(),
            });

            await release();

            expect(existsSync(lockPath)).toBe(true);
        });
    });

    describe("isProcessAlive", () => {
        it("returns true for the current process PID", () => {
            expect(isProcessAlive(process.pid)).toBe(true);
        });

        it("returns false for non-positive or non-integer PIDs", () => {
            expect(isProcessAlive(0)).toBe(false);
            expect(isProcessAlive(-1)).toBe(false);
            expect(isProcessAlive(Number.NaN)).toBe(false);
        });
    });
});
