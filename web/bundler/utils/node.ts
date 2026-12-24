/**
 * @file Bundler utilities.
 */

import { NodeEnvironment, serializeEnvironmentVars } from "@goauthentik/core/environment/node";
import {
    AuthentikVersion,
    CurrentReleaseDocsURL,
    PreReleaseDocsURL,
    ReleaseNotesURL,
} from "@goauthentik/core/version/node";

/**
 * Packages that `@goauthentik/elements` imports, which must always resolve from web's
 * `node_modules`.
 *
 * - `packages/elements` has no `node_modules` during the Docker build. If most of the build succeeds
 *   but a Docker build fails, check this list.
 * - Everywhere else, `packages/elements` has its own `node_modules`, so its imports would bundle a
 *   second copy. `@lit/localize` has to be a singleton: its state is in a module, so an
 *   unconfigured copy won't change when the locale changes.
 *
 * Each entry must also be a dependency in `web/package.json`.
 */
export const DedupedPackages = [
    "lit",
    "lit-html",
    "lit-element",
    "@lit/reactive-element",
    "@lit/localize",
    "@open-wc/lit-helpers",
    "yaml",
    "ts-pattern",
] as const;

/**
 * Creates a mapping of environment variables to their respective runtime constants.
 */
export function createBundleDefinitions() {
    const SerializedNodeEnvironment = JSON.stringify(NodeEnvironment) as
        | `"development"`
        | `"production"`;

    const envRecord = {
        AK_VERSION: AuthentikVersion,
        AK_DOCS_URL: CurrentReleaseDocsURL.href,
        AK_DOCS_RELEASE_NOTES_URL: ReleaseNotesURL.href,
        AK_DOCS_PRE_RELEASE_URL: PreReleaseDocsURL.href,
        AK_API_BASE_PATH: process.env.AK_API_BASE_PATH ?? "",
        AK_BUNDLER: JSON.stringify(process.env.AK_BUNDLER ?? "authentik"),
    } satisfies Record<ESBuildImportEnvKey, string>;

    return {
        ...serializeEnvironmentVars(envRecord),
        // We need to explicitly set this for NPM packages that use `process`
        // to determine their environment.
        "process.env.NODE_ENV": SerializedNodeEnvironment,
    };
}
