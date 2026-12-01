import { CliError } from "./context.ts";
import type { AttributeValue, IntegrationSpec, NameIdValue } from "./spec.ts";

/**
 * Compiles an IntegrationSpec into an authentik blueprint. Applying a blueprint
 * through /managed/blueprints/import/ is atomic, and /managed/blueprints/validate/
 * gives a dry run, so no app-specific code or backend change is needed.
 */
import { Document, Scalar, YAMLSeq } from "yaml";

const DEFAULT_AUTHZ_FLOW = "default-provider-authorization-implicit-consent";
const DEFAULT_INVALIDATION_FLOW = "default-provider-invalidation-flow";
const DEFAULT_CERT = "authentik Self-signed Certificate";

/** Context key for the SCIM token; the value is passed at import time, never stored. */
export const SCIM_TOKEN_CONTEXT = "ak_agent_scim_token";

const MANAGED_SCOPES: Record<string, string> = {
    openid: "goauthentik.io/providers/oauth2/scope-openid",
    email: "goauthentik.io/providers/oauth2/scope-email",
    profile: "goauthentik.io/providers/oauth2/scope-profile",
    offline_access: "goauthentik.io/providers/oauth2/scope-offline_access",
    entitlements: "goauthentik.io/providers/oauth2/scope-entitlements",
};

const EXPRESSIONS: Record<Exclude<AttributeValue, "expression">, string> = {
    email: "return request.user.email",
    username: "return request.user.username",
    name: "return request.user.name",
    first_name: 'name = request.user.name.strip()\nreturn name.split(" ", 1)[0] if name else ""',
    last_name:
        'name = request.user.name.strip()\nreturn name.rsplit(" ", 1)[1] if " " in name else ""',
    uid: "return request.user.uid",
    upn: 'return request.user.attributes.get("upn", request.user.email)',
    groups: "return [group.name for group in request.user.all_groups()]",
};

const NAME_ID_EXPRESSIONS: Record<Exclude<NameIdValue, "persistent">, string> = {
    email: EXPRESSIONS.email,
    username: EXPRESSIONS.username,
    uid: EXPRESSIONS.uid,
    upn: EXPRESSIONS.upn,
};

function find(model: string, field: string, value: string): YAMLSeq {
    const node = new YAMLSeq();
    node.tag = "!Find";
    node.flow = true;
    const pair = new YAMLSeq();
    pair.flow = true;
    pair.items = [field, value];
    node.items = [model, pair];
    return node;
}

function keyOf(id: string): Scalar {
    const node = new Scalar(id);
    node.tag = "!KeyOf";
    return node;
}

function context(key: string): Scalar {
    const node = new Scalar(key);
    node.tag = "!Context";
    return node;
}

export interface PlannedObject {
    model: string;
    name: string;
    state: "create" | "create-or-update";
}

export interface CompiledBlueprint {
    yaml: string;
    objects: PlannedObject[];
    /** Same blueprint with every entry set to state: absent, for rollback. */
    removalYaml: string;
}

type Entry = Record<string, unknown>;

export function compile(spec: IntegrationSpec): CompiledBlueprint {
    const entries: Entry[] = [];
    const objects: PlannedObject[] = [];
    const appName = spec.app.name;
    const authzFlow = spec.authentik?.authorization_flow ?? DEFAULT_AUTHZ_FLOW;
    const invalidationFlow = spec.authentik?.invalidation_flow ?? DEFAULT_INVALIDATION_FLOW;
    const cert = spec.authentik?.signing_certificate ?? DEFAULT_CERT;

    const add = (entry: Entry, model: string, name: string, mustCreate: boolean) => {
        if (mustCreate) entry.state = "must_created";
        entries.push(entry);
        objects.push({ model, name, state: mustCreate ? "create" : "create-or-update" });
    };

    let providerModel: string;
    const providerAttrs: Entry = {
        authorization_flow: find("authentik_flows.flow", "slug", authzFlow),
        invalidation_flow: find("authentik_flows.flow", "slug", invalidationFlow),
    };

    if (spec.protocol === "saml" && spec.saml) {
        const s = spec.saml;
        providerModel = "authentik_providers_saml.samlprovider";
        const mappingIds: Scalar[] = [];
        for (const [i, attr] of (s.attributes ?? []).entries()) {
            const id = `attribute-${i}`;
            const name = `${appName} SAML: ${attr.name}`;
            add(
                {
                    model: "authentik_providers_saml.samlpropertymapping",
                    id,
                    identifiers: { name },
                    attrs: {
                        saml_name: attr.name,
                        ...(attr.friendly_name ? { friendly_name: attr.friendly_name } : {}),
                        expression:
                            attr.value === "expression" ? attr.expression : EXPRESSIONS[attr.value],
                    },
                },
                "SAML property mapping",
                name,
                false,
            );
            mappingIds.push(keyOf(id));
        }
        if (s.name_id && s.name_id !== "persistent") {
            const name = `${appName} SAML: NameID (${s.name_id})`;
            add(
                {
                    model: "authentik_providers_saml.samlpropertymapping",
                    id: "name-id",
                    identifiers: { name },
                    attrs: { saml_name: "NameID", expression: NAME_ID_EXPRESSIONS[s.name_id] },
                },
                "SAML property mapping",
                name,
                false,
            );
            providerAttrs.name_id_mapping = keyOf("name-id");
        }
        Object.assign(providerAttrs, {
            acs_url: s.acs_url,
            audience: s.audience ?? "",
            sp_binding: s.sp_binding ?? "post",
            sign_assertion: s.sign_assertion ?? true,
            sign_response: s.sign_response ?? false,
            signing_kp: find("authentik_crypto.certificatekeypair", "name", cert),
            property_mappings: mappingIds,
            ...(s.sls_url ? { sls_url: s.sls_url } : {}),
            ...(s.default_relay_state ? { default_relay_state: s.default_relay_state } : {}),
            ...(s.issuer_override ? { issuer_override: s.issuer_override } : {}),
        });
    } else if (spec.protocol === "oidc" && spec.oidc) {
        const o = spec.oidc;
        providerModel = "authentik_providers_oauth2.oauth2provider";
        const scopes = o.scopes ?? ["openid", "email", "profile"];
        const mappings: (YAMLSeq | Scalar)[] = [];
        const custom = new Map((o.custom_scopes ?? []).map((c) => [c.name, c]));
        for (const scope of scopes) {
            if (MANAGED_SCOPES[scope]) {
                mappings.push(
                    find(
                        "authentik_providers_oauth2.scopemapping",
                        "managed",
                        MANAGED_SCOPES[scope],
                    ),
                );
            } else if (!custom.has(scope)) {
                throw new CliError(
                    `Scope "${scope}" is not built in (${Object.keys(MANAGED_SCOPES).join(", ")}). ` +
                        "Define it under oidc.custom_scopes with an expression returning its claims.",
                );
            }
        }
        for (const [i, c] of [...custom.values()].entries()) {
            const id = `scope-${i}`;
            const name = `${appName} OIDC: scope ${c.name}`;
            add(
                {
                    model: "authentik_providers_oauth2.scopemapping",
                    id,
                    identifiers: { name },
                    attrs: {
                        scope_name: c.name,
                        description: c.description ?? "",
                        expression: c.expression,
                    },
                },
                "OAuth2 scope mapping",
                name,
                false,
            );
            mappings.push(keyOf(id));
        }
        Object.assign(providerAttrs, {
            client_type: o.client_type ?? "confidential",
            // The API and blueprints default to no grant types, which refuses every flow.
            grant_types: o.grant_types ?? ["authorization_code", "refresh_token"],
            redirect_uris: o.redirect_uris.map((r) => ({
                matching_mode: r.matching_mode ?? "strict",
                url: r.url,
                redirect_uri_type: "authorization",
            })),
            property_mappings: mappings,
            sub_mode: o.sub_mode ?? "hashed_user_id",
            include_claims_in_id_token: o.include_claims_in_id_token ?? true,
            ...((o.signing ?? "rs256") === "rs256"
                ? { signing_key: find("authentik_crypto.certificatekeypair", "name", cert) }
                : {}),
            ...(o.logout_uri
                ? { logout_uri: o.logout_uri, logout_method: o.logout_method ?? "backchannel" }
                : {}),
        });
    } else {
        throw new CliError("Spec has no section for its protocol");
    }

    add(
        {
            model: providerModel,
            id: "provider",
            identifiers: { name: appName },
            attrs: providerAttrs,
        },
        spec.protocol === "saml" ? "SAML provider" : "OAuth2/OIDC provider",
        appName,
        true,
    );

    const backchannel: Scalar[] = [];
    if (spec.scim) {
        const name = `${appName} SCIM`;
        add(
            {
                model: "authentik_providers_scim.scimprovider",
                id: "scim",
                identifiers: { name },
                attrs: {
                    url: spec.scim.url,
                    token: context(SCIM_TOKEN_CONTEXT),
                    compatibility_mode: spec.scim.compatibility_mode ?? "default",
                    property_mappings: [
                        find(
                            "authentik_providers_scim.scimmapping",
                            "managed",
                            "goauthentik.io/providers/scim/user",
                        ),
                    ],
                    property_mappings_group: [
                        find(
                            "authentik_providers_scim.scimmapping",
                            "managed",
                            "goauthentik.io/providers/scim/group",
                        ),
                    ],
                },
            },
            "SCIM provider",
            name,
            true,
        );
        backchannel.push(keyOf("scim"));
    }

    add(
        {
            model: "authentik_core.application",
            id: "app",
            identifiers: { slug: spec.app.slug },
            attrs: {
                name: appName,
                provider: keyOf("provider"),
                ...(backchannel.length ? { backchannel_providers: backchannel } : {}),
                ...(spec.app.launch_url ? { meta_launch_url: spec.app.launch_url } : {}),
                ...(spec.app.group ? { group: spec.app.group } : {}),
                ...(spec.app.description ? { meta_description: spec.app.description } : {}),
            },
        },
        "Application",
        `${appName} (${spec.app.slug})`,
        true,
    );

    const blueprint = (items: Entry[]) =>
        new Document({
            version: 1,
            metadata: { name: `ak-agent: ${spec.app.slug}` },
            entries: items,
        }).toString({ lineWidth: 0 });

    // Removal: application first so nothing still references the provider.
    const removal = [...entries]
        .reverse()
        .map((e) => ({ model: e.model, id: e.id, identifiers: e.identifiers, state: "absent" }));

    return { yaml: blueprint(entries), objects, removalYaml: blueprint(removal) };
}
