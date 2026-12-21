/**
 * @file Vendored detect-package-manager This exists because some packages such as
 *   `postman-code-generators` rely on `detect-package-manager` to determine how to run postinstall
 *   scripts. Unfortunately, the original `detect-package-manager` uses naive heuristics that result
 *   in a false positives in certain environments, such as Netlify. This vendored version aims to
 *   work around the detection all together since we use pnpm exclusively.
 */

import { exec } from "node:child_process";
import { promisify } from "node:util";

const execPromise = promisify(exec);

/**
 * @typedef {"npm" | "yarn" | "pnpm" | "bun"} PM
 */

/**
 * @param {PM} [pm="pnpm"] The package manager to get the version for. Default is `"pnpm"`
 *
 * @returns {Promise<string>} The detected package manager version.
 */
export async function getNpmVersion(pm = "pnpm") {
    try {
        const { stdout } = await execPromise(`${pm} --version`);
        return stdout.trim();
    } catch (error) {
        throw new Error(`Failed to get ${pm} version`, { cause: error });
    }
}

/**
 * @returns {string} The detected package manager.
 */
export function detect() {
    return Promise.resolve("pnpm");
}
