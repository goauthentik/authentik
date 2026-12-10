/**
 * @file TypeScript SDK version checks.
 */

export const MINIMUM_VERSION = [7, 1] as const;

/**
 * Whether a version string like `7.1.1-rc` is at least {@linkcode MINIMUM_VERSION}.
 * Non-numeric versions such as `local` or `unknown` are unsupported.
 */
export function isSupportedVersion(version: string): boolean {
    const match = /^(\d+)\.(\d+)/.exec(version);

    if (!match) return false;

    const major = Number(match[1]);
    const minor = Number(match[2]);

    return (
        major > MINIMUM_VERSION[0] || (major === MINIMUM_VERSION[0] && minor >= MINIMUM_VERSION[1])
    );
}
