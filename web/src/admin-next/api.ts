/**
 * API access for the next-generation admin.
 *
 * Hand-built views use the typed client directly. Everything else goes through
 * a small engine that reads the OpenAPI schema at runtime and calls the
 * generated client by operationId, so every model the API exposes gets a page
 * without per-model code.
 */

import * as AK from "@goauthentik/api";

const meta = (name: string) =>
    document.querySelector<HTMLMetaElement>(`meta[name="${name}"]`)?.content ?? "/";

export const base = meta("ak-base-url-rel");
export const appRoot = `${base}if/admin-next/`;

const csrf = (): string =>
    document.cookie
        .split("; ")
        .find((c) => c.startsWith("authentik_csrf="))
        ?.split("=")[1] ?? "";

export const config = new AK.Configuration({
    basePath: `${location.origin}${base}api/v3`,
    credentials: "same-origin",
    middleware: [
        {
            pre: async (ctx) => {
                ctx.init.headers = {
                    ...(ctx.init.headers as Record<string, string>),
                    "X-authentik-CSRF": csrf(),
                };

                return ctx;
            },
        },
    ],
});

// Typed clients for the hand-built views.
export const core = new AK.CoreApi(config);
export const flows = new AK.FlowsApi(config);
export const policies = new AK.PoliciesApi(config);
export const events = new AK.EventsApi(config);
export const admin = new AK.AdminApi(config);
export const tasks = new AK.TasksApi(config);
export const outposts = new AK.OutpostsApi(config);
export const crypto = new AK.CryptoApi(config);
export const stages = new AK.StagesApi(config);
export const providers = new AK.ProvidersApi(config);
export const authenticators = new AK.AuthenticatorsApi(config);

export const camel = (s: string) => s.replace(/_([a-z0-9])/g, (_, c: string) => c.toUpperCase());
const lowerFirst = (s: string) => s[0].toLowerCase() + s.slice(1);
const upperFirst = (s: string) => s[0].toUpperCase() + s.slice(1);

/** Turn an API error into a message plus per-field errors (snake_case keys). */
export async function explain(
    err: unknown,
): Promise<{ message: string; fields: Record<string, string> }> {
    if (err instanceof AK.ResponseError) {
        const body = await err.response.json().catch(() => ({}));
        const fields: Record<string, string> = {};

        for (const [k, v] of Object.entries(body as Record<string, unknown>)) {
            fields[k] = Array.isArray(v)
                ? v.join(" ")
                : typeof v === "string"
                  ? v
                  : JSON.stringify(v);
        }

        return {
            message:
                fields.detail ??
                fields.non_field_errors ??
                `${err.response.status} ${err.response.statusText}`,
            fields,
        };
    }

    return { message: String(err), fields: {} };
}

//#region Schema engine

export interface SchemaProp {
    type?: string;
    format?: string;
    enum?: string[];
    $ref?: string;
    allOf?: SchemaProp[];
    oneOf?: SchemaProp[];
    items?: SchemaProp;
    readOnly?: boolean;
    writeOnly?: boolean;
    nullable?: boolean;
    description?: string;
    title?: string;
    default?: unknown;
    maxLength?: number;
    additionalProperties?: unknown;
    properties?: Record<string, SchemaProp>;
    required?: string[];
}

interface Operation {
    operationId: string;
    tags: string[];
    parameters?: { name: string; in: string; schema?: SchemaProp; description?: string }[];
    requestBody?: { content: Record<string, { schema: SchemaProp }> };
    responses: Record<string, { content?: Record<string, { schema: SchemaProp }> }>;
    description?: string;
}

/** One API-exposed model with whatever operations exist for it. */
export interface Kind {
    /** URL-safe identifier, e.g. `stages/identification`. */
    key: string;
    tag: string;
    /** Response component, e.g. `IdentificationStage`. */
    model: string;
    label: string;
    list?: string;
    retrieve?: string;
    create?: string;
    patch?: string;
    destroy?: string;
    usedBy?: string;
    /** Path parameter naming the object, e.g. `stage_uuid`. */
    idParam?: string;
    /** Extra `POST .../{id}/<action>/` endpoints exposed as verbs. */
    actions: { name: string; op: string; body?: string }[];
    /** Abstract base list (stages/all) whose items resolve to concrete kinds. */
    polymorphic: boolean;
}

interface Spec {
    paths: Record<string, Record<string, Operation>>;
    components: { schemas: Record<string, SchemaProp> };
}

let spec: Spec;
const ops = new Map<string, Operation>();
export const kinds = new Map<string, Kind>();

const refName = (p?: SchemaProp): string | undefined => {
    if (!p) return undefined;

    if (p.$ref) return p.$ref.split("/").pop();

    if (p.allOf?.[0]) return refName(p.allOf[0]);

    if (p.type === "array") return refName(p.items);

    if (p.properties?.results) return refName(p.properties.results);

    return undefined;
};

const responseModel = (o?: Operation) =>
    refName(o?.responses["200"]?.content?.["application/json"]?.schema);

const bodyModel = (o?: Operation) => refName(o?.requestBody?.content["application/json"]?.schema);

export async function loadSchema(): Promise<void> {
    spec = (await new AK.SchemaApi(config).schemaRetrieve({ format: "json" })) as Spec;

    for (const [path, methods] of Object.entries(spec.paths)) {
        for (const [method, o] of Object.entries(methods)) {
            ops.set(o.operationId, o);
            const m = /^\/(.+?)\/(?:\{(\w+)\}\/(?:(\w+)\/)?)?$/.exec(path);

            if (!m) continue;
            const [, key, idParam, action] = m;

            if (key === "schema" || key.endsWith("/") || /\{/.test(key)) continue;

            const kind = kinds.get(key) ?? {
                key,
                tag: o.tags[0],
                model: "",
                label: "",
                actions: [],
                polymorphic: key.endsWith("/all"),
            };

            kinds.set(key, kind);

            if (!idParam && method === "get") kind.list = o.operationId;

            if (!idParam && method === "post") kind.create = o.operationId;

            if (idParam && !action) {
                kind.idParam = idParam;

                if (method === "get") kind.retrieve = o.operationId;

                if (method === "patch") kind.patch = o.operationId;

                if (method === "delete") kind.destroy = o.operationId;
            }

            if (action === "used_by") kind.usedBy = o.operationId;
            else if (idParam && action && method === "post") {
                kind.actions.push({
                    name: action.replace(/_/g, " "),
                    op: o.operationId,
                    body: bodyModel(o),
                });
            }
        }
    }

    for (const [key, kind] of kinds) {
        kind.model = responseModel(ops.get(kind.retrieve ?? kind.list ?? "")) ?? "";

        if (!kind.model || !kind.list) {
            kinds.delete(key);

            continue;
        }

        kind.label = kind.model.replace(/([a-z])([A-Z])/g, "$1 $2");
    }
}

export const schemaOf = (model: string) => spec.components.schemas[model];

/** Resolve a property through $ref / allOf wrappers to something with a type or enum. */
export function resolveProp(p: SchemaProp): SchemaProp {
    const name = p.$ref ? refName(p) : p.allOf?.length === 1 ? refName(p.allOf[0]) : undefined;

    return name ? { ...spec.components.schemas[name], ...p, $ref: undefined, allOf: undefined } : p;
}

/** Writable fields for a create/patch body. */
export function bodySchema(kind: Kind, mode: "create" | "patch"): SchemaProp | undefined {
    const name = bodyModel(ops.get((mode === "create" ? kind.create : kind.patch) ?? ""));

    return name ? schemaOf(name) : undefined;
}

/** Request body schema for any operation. */
export function opBody(operationId: string): SchemaProp | undefined {
    const name = bodyModel(ops.get(operationId));

    return name ? schemaOf(name) : undefined;
}

/** Invoke a generated client method by operationId with snake_case params. */
export async function call<T = any>(
    operationId: string,
    params: Record<string, unknown> = {},
    body?: unknown,
): Promise<T> {
    const o = ops.get(operationId);

    if (!o) throw new Error(`Unknown operation ${operationId}`);

    const Api = (AK as unknown as Record<string, new (c: AK.Configuration) => any>)[
        `${upperFirst(o.tags[0])}Api`
    ];

    const req: Record<string, unknown> = {};

    for (const [k, v] of Object.entries(params)) req[camel(k)] = v;
    const bm = bodyModel(o);

    if (bm && body !== undefined) req[lowerFirst(bm)] = body;

    return new Api(config)[camel(operationId)](req);
}

export const kindFor = (key: string) => kinds.get(key);

/** Find the concrete kind for a polymorphic item via its `meta_model_name`. */
export function kindForMeta(metaModelName?: string): Kind | undefined {
    if (!metaModelName) return undefined;
    const model = metaModelName.split(".").pop()!;

    for (const k of kinds.values()) {
        if (!k.polymorphic && k.retrieve && k.model.toLowerCase() === model) return k;
    }

    return undefined;
}

/** Find a kind by its Django label as returned by `used_by` (`app`, `model_name`). */
export function kindForModel(modelName: string): Kind | undefined {
    return kindForMeta(`x.${modelName}`);
}

/** Path params for an object of a kind. */
export const idParams = (kind: Kind, id: string) => ({ [kind.idParam!]: id });

/** Best-effort id/name/description for any object. */
export function identify(o: any): { id: string; name: string } {
    const id = String(o.pk ?? o.slug ?? o.uuid ?? o.id ?? o.messageId ?? "");

    const name = String(
        o.name ?? o.username ?? o.title ?? o.slug ?? o.actorName ?? o.identifier ?? id,
    );

    return { id, name };
}

/** Kinds whose list endpoints should be ignored on the Library page (internal or nested). */
export const libraryKinds = () =>
    [...kinds.values()]
        .filter((k) => k.retrieve || k.polymorphic)
        .sort((a, b) => a.key.localeCompare(b.key));

/**
 * Foreign keys are plain uuids/ints in the schema. Map field names to the kind
 * they point at so object pages can link them.
 * ponytail: name-based heuristic, upgrade to x-ak-target schema extensions if it misses too often.
 */
const refFields: Record<string, string> = {
    authentication_flow: "flows/instances",
    authorization_flow: "flows/instances",
    invalidation_flow: "flows/instances",
    enrollment_flow: "flows/instances",
    recovery_flow: "flows/instances",
    unenrollment_flow: "flows/instances",
    user_settings_flow: "flows/instances",
    device_code_flow: "flows/instances",
    pre_authentication_flow: "flows/instances",
    configure_flow: "flows/instances",
    flow_authentication: "flows/instances",
    flow_invalidation: "flows/instances",
    flow_recovery: "flows/instances",
    flow_unenrollment: "flows/instances",
    flow_user_settings: "flows/instances",
    flow_device_code: "flows/instances",
    signing_kp: "crypto/certificatekeypairs",
    encryption_kp: "crypto/certificatekeypairs",
    verification_kp: "crypto/certificatekeypairs",
    certificate: "crypto/certificatekeypairs",
    web_certificate: "crypto/certificatekeypairs",
    client_certificate: "crypto/certificatekeypairs",
    tls_verification: "crypto/certificatekeypairs",
    tls_authentication: "crypto/certificatekeypairs",
    provider: "providers/all",
    providers: "providers/all",
    backchannel_providers: "providers/all",
    application: "core/applications",
    group: "core/groups",
    groups: "core/groups",
    parents: "core/groups",
    user: "core/users",
    users: "core/users",
    stage: "stages/all",
    stages: "stages/all",
    configuration_stages: "stages/all",
    password_stage: "stages/all",
    captcha_stage: "stages/all",
    policy: "policies/all",
    property_mappings: "propertymappings/all",
    property_mappings_group: "propertymappings/all",
    roles: "rbac/roles",
    default_application: "core/applications",
    service_connection: "outposts/service_connections/all",
    source: "sources/all",
    sources: "sources/all",
    brand: "core/brands",
};

export const refKind = (field: string) =>
    refFields[field] ? kinds.get(refFields[field]) : undefined;

//#endregion
