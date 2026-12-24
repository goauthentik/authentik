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
 * `@goauthentik/elements` has its own `node_modules`, so its imports would include a second
 * instance of the Lit source code. `@lit/localize` has to be a singleton; it's state is in a
 * module, not a context, so if there's an unconfigured instance it won't change when the locale
 * changes. `yaml` and `ts-pattern` are here only to keep a second copy out of the bundle.
 */
export const DedupedPackages = [
    "lit",
    "lit-html",
    "lit-element",
    "@lit/reactive-element",
    "@lit/localize",
    "@openwc/lit-helpers",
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
