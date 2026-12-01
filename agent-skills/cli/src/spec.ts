/**
 * The integration requirements spec: the single structured artifact the
 * integrate-app skill produces from its research. Everything downstream
 * (plan, apply, eval grading) works from this, so it is app-agnostic.
 *
 * Keep this file in sync with
 * agent-skills/skills/authentik-integrate-app/references/spec.md.
 */
import { readFileSync } from "node:fs";

import { CliError } from "./context.ts";

import { parse } from "yaml";

export const ATTRIBUTE_VALUES = [
    "email",
    "username",
    "name",
    "first_name",
    "last_name",
    "uid",
    "upn",
    "groups",
    "expression",
] as const;
export type AttributeValue = (typeof ATTRIBUTE_VALUES)[number];

export const NAME_ID_VALUES = ["persistent", "email", "username", "uid", "upn"] as const;
export type NameIdValue = (typeof NAME_ID_VALUES)[number];

export const SUB_MODES = [
    "hashed_user_id",
    "user_id",
    "user_uuid",
    "user_username",
    "user_email",
    "user_upn",
] as const;

export const GRANT_TYPES = [
    "authorization_code",
    "refresh_token",
    "implicit",
    "hybrid",
    "client_credentials",
    "password",
    "urn:ietf:params:oauth:grant-type:device_code",
] as const;

export const SCIM_COMPAT = [
    "default",
    "aws",
    "slack",
    "sfdc",
    "gitlab",
    "webex",
    "vcenter",
] as const;

export interface SamlAttribute {
    name: string;
    value: AttributeValue;
    /** Python expression body; only when value is "expression". */
    expression?: string;
    friendly_name?: string;
}

export interface SamlSpec {
    acs_url: string;
    audience?: string;
    sp_binding?: "post" | "redirect";
    sign_assertion?: boolean;
    sign_response?: boolean;
    name_id?: NameIdValue;
    attributes?: SamlAttribute[];
    sls_url?: string;
    default_relay_state?: string;
    issuer_override?: string;
}

export interface RedirectUri {
    url: string;
    matching_mode?: "strict" | "regex";
}

export interface CustomScope {
    name: string;
    description?: string;
    /** Python expression body returning a dict of claims. */
    expression: string;
}

export interface OidcSpec {
    client_type?: "confidential" | "public";
    /** Defaults to authorization_code + refresh_token. */
    grant_types?: (typeof GRANT_TYPES)[number][];
    redirect_uris: RedirectUri[];
    scopes?: string[];
    custom_scopes?: CustomScope[];
    sub_mode?: (typeof SUB_MODES)[number];
    include_claims_in_id_token?: boolean;
    logout_uri?: string;
    logout_method?: "backchannel" | "frontchannel";
    signing?: "rs256" | "hs256";
}

export interface ScimSpec {
    url: string;
    /** Path to a file holding the vendor's SCIM token. Never inline the token. */
    token_file: string;
    compatibility_mode?: (typeof SCIM_COMPAT)[number];
}

export interface Provenance {
    source: string;
    confidence: "high" | "medium" | "low";
    note?: string;
}

export interface IntegrationSpec {
    version: 1;
    app: {
        name: string;
        slug: string;
        launch_url?: string;
        group?: string;
        description?: string;
    };
    protocol: "saml" | "oidc";
    saml?: SamlSpec;
    oidc?: OidcSpec;
    scim?: ScimSpec;
    /** Overrides; defaults are the authentik built-ins. */
    authentik?: {
        authorization_flow?: string;
        invalidation_flow?: string;
        signing_certificate?: string;
    };
    /** Keyed by dotted field path, e.g. "saml.acs_url". */
    sources?: Record<string, Provenance>;
}

const SLUG = /^[a-z0-9-_]+$/;

function isUrl(value: unknown): boolean {
    if (typeof value !== "string") return false;
    try {
        const url = new URL(value);
        return url.protocol === "https:" || url.protocol === "http:";
    } catch {
        return false;
    }
}

export function validateSpec(raw: unknown): {
    spec: IntegrationSpec;
    errors: string[];
    warnings: string[];
} {
    const errors: string[] = [];
    const warnings: string[] = [];
    const spec = raw as IntegrationSpec;
    const err = (msg: string) => errors.push(msg);

    if (!spec || typeof spec !== "object") {
        return { spec, errors: ["spec must be a YAML or JSON object"], warnings };
    }
    if (spec.version !== 1) err("version must be 1");
    if (!spec.app?.name) err("app.name is required");
    if (!spec.app?.slug || !SLUG.test(spec.app.slug))
        err("app.slug is required and may contain only lowercase letters, digits, - and _");
    if (spec.app?.launch_url && !isUrl(spec.app.launch_url)) err("app.launch_url must be a URL");

    if (spec.protocol === "saml") {
        const s = spec.saml;
        if (!s) err("saml section is required when protocol is saml");
        else {
            if (!isUrl(s.acs_url)) err("saml.acs_url must be a URL");
            if (s.sls_url && !isUrl(s.sls_url)) err("saml.sls_url must be a URL");
            if (s.sp_binding && !["post", "redirect"].includes(s.sp_binding))
                err("saml.sp_binding must be post or redirect");
            if (s.name_id && !NAME_ID_VALUES.includes(s.name_id))
                err(`saml.name_id must be one of ${NAME_ID_VALUES.join(", ")}`);
            if (!s.audience)
                warnings.push("saml.audience is empty; most service providers require one");
            const seen = new Set<string>();
            for (const [i, a] of (s.attributes ?? []).entries()) {
                if (!a.name) err(`saml.attributes[${i}].name is required`);
                if (seen.has(a.name)) err(`saml.attributes[${i}].name "${a.name}" is duplicated`);
                seen.add(a.name);
                if (!ATTRIBUTE_VALUES.includes(a.value))
                    err(
                        `saml.attributes[${i}].value must be one of ${ATTRIBUTE_VALUES.join(", ")}`,
                    );
                if (a.value === "expression" && !a.expression)
                    err(`saml.attributes[${i}].expression is required when value is expression`);
            }
        }
        if (spec.oidc) err("oidc section must be omitted when protocol is saml");
    } else if (spec.protocol === "oidc") {
        const o = spec.oidc;
        if (!o) err("oidc section is required when protocol is oidc");
        else {
            if (!Array.isArray(o.redirect_uris) || o.redirect_uris.length === 0)
                err("oidc.redirect_uris needs at least one entry");
            for (const [i, r] of (o.redirect_uris ?? []).entries()) {
                const mode = r.matching_mode ?? "strict";
                if (mode === "strict" && !isUrl(r.url))
                    err(`oidc.redirect_uris[${i}].url must be a URL`);
                if (mode === "regex") {
                    try {
                        new RegExp(r.url);
                    } catch {
                        err(`oidc.redirect_uris[${i}].url is not a valid regex`);
                    }
                }
            }
            for (const g of o.grant_types ?? []) {
                if (!GRANT_TYPES.includes(g))
                    err(`oidc.grant_types: "${g}" must be one of ${GRANT_TYPES.join(", ")}`);
            }
            if (o.client_type && !["confidential", "public"].includes(o.client_type))
                err("oidc.client_type must be confidential or public");
            if (o.sub_mode && !SUB_MODES.includes(o.sub_mode))
                err(`oidc.sub_mode must be one of ${SUB_MODES.join(", ")}`);
            if (o.scopes && !o.scopes.includes("openid"))
                warnings.push("oidc.scopes does not include openid; most clients need it");
            if (o.logout_uri && !isUrl(o.logout_uri)) err("oidc.logout_uri must be a URL");
            for (const [i, c] of (o.custom_scopes ?? []).entries()) {
                if (!c.name || !c.expression)
                    err(`oidc.custom_scopes[${i}] needs name and expression`);
            }
        }
        if (spec.saml) err("saml section must be omitted when protocol is oidc");
    } else {
        err("protocol must be saml or oidc");
    }

    if (spec.scim) {
        if (!isUrl(spec.scim.url)) err("scim.url must be a URL");
        if (!spec.scim.token_file)
            err("scim.token_file is required (a path; never inline the token)");
        if (spec.scim.compatibility_mode && !SCIM_COMPAT.includes(spec.scim.compatibility_mode))
            err(`scim.compatibility_mode must be one of ${SCIM_COMPAT.join(", ")}`);
        if ((spec.scim as unknown as Record<string, unknown>).token)
            err(
                "scim.token must not appear in the spec; write it to a file and set scim.token_file",
            );
    }

    for (const [field, p] of Object.entries(spec.sources ?? {})) {
        if (p.confidence === "low")
            warnings.push(`${field} is low confidence (${p.source}): confirm it`);
    }
    return { spec, errors, warnings };
}

export function loadSpec(path: string): IntegrationSpec {
    let raw: unknown;
    try {
        raw = parse(readFileSync(path, "utf8"));
    } catch (e) {
        throw new CliError(`Could not read spec ${path}: ${(e as Error).message}`);
    }
    const { spec, errors } = validateSpec(raw);
    if (errors.length) {
        throw new CliError(`Spec ${path} is invalid:\n${errors.map((e) => `- ${e}`).join("\n")}`);
    }
    return spec;
}
