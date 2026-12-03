import { randomBytes } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";

import { compile, SCIM_TOKEN_CONTEXT } from "../compile.ts";
import { CliError, type Context, requireConfirm } from "../context.ts";
import { type IntegrationSpec, loadSpec, validateSpec } from "../spec.ts";

import type { BlueprintImportResult, OAuth2Provider, SAMLProvider } from "@goauthentik/api";

interface StoredPlan {
    id: string;
    created: string;
    spec_path: string;
    spec: IntegrationSpec;
    blueprint: string;
    removal: string;
    objects: ReturnType<typeof compile>["objects"];
}

function blob(yaml: string): Blob {
    return new Blob([yaml], { type: "application/yaml" });
}

function logLines(result: BlueprintImportResult): string[] {
    return result.logs
        .filter((l) => ["error", "warning", "critical"].includes(String(l.logLevel)))
        .map(
            (l) =>
                `${l.logLevel}: ${l.event}${l.attributes ? ` ${JSON.stringify(l.attributes)}` : ""}`,
        );
}

function readScimToken(spec: IntegrationSpec): string | undefined {
    if (!spec.scim) return undefined;
    if (!existsSync(spec.scim.token_file)) {
        throw new CliError(
            `SCIM token file ${spec.scim.token_file} does not exist. Ask the user to save the ` +
                "vendor's SCIM token to that file; do not ask them to paste it into the chat.",
        );
    }
    return readFileSync(spec.scim.token_file, "utf8").trim();
}

export async function plan(ctx: Context, specPath: string): Promise<void> {
    if (!specPath) throw new CliError("Usage: ak-agent integration plan <spec.yaml>");
    const spec = loadSpec(specPath);
    const { warnings } = validateSpec(spec);
    const compiled = compile(spec);

    const conflicts: string[] = [];
    const existingApp = await ctx.core.coreApplicationsList({ slug: spec.app.slug });
    if (existingApp.results.length) {
        conflicts.push(
            `An application with slug "${spec.app.slug}" already exists. Pick another slug or inspect it with \`ak-agent integration details ${spec.app.slug}\`.`,
        );
    }
    const providers = await ctx.providers.providersAllList({ search: spec.app.name });
    if (providers.results.some((p) => p.name === spec.app.name)) {
        conflicts.push(
            `A provider named "${spec.app.name}" already exists. Change app.name or remove the old provider.`,
        );
    }

    const context = spec.scim
        ? JSON.stringify({ [SCIM_TOKEN_CONTEXT]: "validation-placeholder" })
        : undefined;
    const validation = await ctx.managed.managedBlueprintsValidateCreate({
        file: blob(compiled.yaml),
        context,
    });
    const problems = logLines(validation);

    const id = `${spec.app.slug}-${randomBytes(3).toString("hex")}`;
    const stored: StoredPlan = {
        id,
        created: new Date().toISOString(),
        spec_path: specPath,
        spec,
        blueprint: compiled.yaml,
        removal: compiled.removalYaml,
        objects: compiled.objects,
    };
    const ready = validation.success && conflicts.length === 0;
    if (ready) writeFileSync(ctx.path("plans", `${id}.json`), JSON.stringify(stored, null, 2));

    ctx.record.data = { plan_id: ready ? id : null, spec, objects: compiled.objects, valid: ready };

    ctx.out(
        `## Plan for ${spec.app.name} (${spec.protocol.toUpperCase()}${spec.scim ? " + SCIM" : ""})`,
    );
    ctx.out();
    ctx.out(
        ready
            ? `Plan ID: \`${id}\`. Validated against authentik: nothing has been changed yet.`
            : "**This plan cannot be applied.**",
    );
    ctx.out();
    ctx.table(
        ["Action", "Object", "Name"],
        compiled.objects.map((o) => [
            o.state === "create" ? "Create" : "Create or update",
            o.model,
            o.name,
        ]),
    );
    ctx.out("### Key settings");
    ctx.out();
    if (spec.saml) {
        ctx.out(`- ACS URL: \`${spec.saml.acs_url}\``);
        ctx.out(`- Audience (SP entity ID): \`${spec.saml.audience ?? ""}\``);
        ctx.out(
            `- Binding: ${spec.saml.sp_binding ?? "post"}; sign assertion: ${spec.saml.sign_assertion ?? true}; sign response: ${spec.saml.sign_response ?? false}`,
        );
        ctx.out(`- NameID: ${spec.saml.name_id ?? "persistent (hashed user ID)"}`);
        for (const a of spec.saml.attributes ?? [])
            ctx.out(`- Attribute \`${a.name}\` = ${a.value}`);
    }
    if (spec.oidc) {
        ctx.out(`- Client type: ${spec.oidc.client_type ?? "confidential"}`);
        for (const r of spec.oidc.redirect_uris)
            ctx.out(`- Redirect URI (${r.matching_mode ?? "strict"}): \`${r.url}\``);
        ctx.out(`- Scopes: ${(spec.oidc.scopes ?? ["openid", "email", "profile"]).join(", ")}`);
        ctx.out(`- Subject mode: ${spec.oidc.sub_mode ?? "hashed_user_id"}`);
    }
    if (spec.scim) ctx.out(`- SCIM URL: \`${spec.scim.url}\` (token read from file at apply time)`);
    ctx.out();
    const notes = [...conflicts.map((c) => `Conflict: ${c}`), ...problems, ...warnings];
    if (notes.length) {
        ctx.out("### Problems and warnings");
        ctx.out();
        for (const n of notes) ctx.out(`- ${n}`);
        ctx.out();
    }
    ctx.out(
        ready
            ? `Next: show this plan to the user. After they approve, run \`ak-agent integration apply ${id} --confirm\`.`
            : "Next: fix the spec and run plan again.",
    );
    ctx.finish({
        plan_id: ready ? id : null,
        valid: ready,
        objects: compiled.objects,
        conflicts,
        problems,
        warnings,
    });
    if (!ready) process.exitCode = 1;
}

export async function apply(ctx: Context, planId: string): Promise<void> {
    if (!planId) throw new CliError("Usage: ak-agent integration apply <plan-id> --confirm");
    const planPath = ctx.path("plans", `${planId}.json`);
    if (!existsSync(planPath))
        throw new CliError(`No plan ${planId}. Run \`ak-agent integration plan\` first.`);
    const stored = JSON.parse(readFileSync(planPath, "utf8")) as StoredPlan;
    ctx.record.data = { plan_id: planId, spec: stored.spec };
    requireConfirm(ctx, "create objects in authentik");

    const token = readScimToken(stored.spec);
    const context = token ? JSON.stringify({ [SCIM_TOKEN_CONTEXT]: token }) : undefined;
    if (ctx.options["dry-run"]) {
        const result = await ctx.managed.managedBlueprintsValidateCreate({
            file: blob(stored.blueprint),
            context,
        });
        ctx.out(
            result.success
                ? "Dry run: the plan still validates. Nothing was changed."
                : `Dry run failed:\n${logLines(result).join("\n")}`,
        );
        ctx.finish({ applied: false, valid: result.success });
        return;
    }
    const result = await ctx.managed.managedBlueprintsImportCreate({
        file: blob(stored.blueprint),
        context,
    });
    if (!result.success || !result.imported) {
        throw new CliError(
            `authentik rejected the plan; nothing was changed:\n${logLines(result).join("\n")}`,
        );
    }
    writeFileSync(
        ctx.path("applied", `${stored.spec.app.slug}.json`),
        JSON.stringify(
            { plan_id: planId, applied: new Date().toISOString(), removal: stored.removal },
            null,
            2,
        ),
    );
    ctx.out(
        `Applied plan \`${planId}\`: created ${stored.objects.length} object(s) for ${stored.spec.app.name}.`,
    );
    ctx.out();
    await details(ctx, stored.spec.app.slug, true);
}

/**
 * authentik builds these URLs from the address it was reached at, which is AUTHENTIK_URL.
 * When users and the vendor reach it elsewhere, --public-url swaps that prefix.
 */
function publicUrls(ctx: Context): { rewrite: (url: string) => string; base: string } {
    const raw = ctx.options["public-url"];
    if (typeof raw !== "string") return { rewrite: (u) => u, base: ctx.baseUrl };
    let parsed: URL;
    try {
        parsed = new URL(raw);
    } catch {
        throw new CliError(
            "--public-url must be an absolute URL, such as https://auth.example.com",
        );
    }
    if (!["http:", "https:"].includes(parsed.protocol))
        throw new CliError("--public-url must start with http:// or https://");
    const base = raw.replace(/\/+$/, "");
    return {
        base,
        rewrite: (u) => (u.startsWith(ctx.baseUrl) ? base + u.slice(ctx.baseUrl.length) : u),
    };
}

export async function details(ctx: Context, slug: string, nested = false): Promise<void> {
    if (!slug)
        throw new CliError(
            "Usage: ak-agent integration details <app-slug> [--public-url URL] [--cert-file PATH] [--secret-file PATH]",
        );
    const { rewrite: pub, base: publicBase } = publicUrls(ctx);
    const app = await ctx.core.coreApplicationsRetrieve({ slug });
    const data: Record<string, unknown> = { slug, name: app.name, launch_url: app.launchUrl };
    ctx.out(`## ${app.name}: values for the vendor's SSO settings`);
    ctx.out();
    if (!app.providerObj) {
        ctx.out("This application has no provider.");
        if (!nested) ctx.finish(data);
        return;
    }
    const model = app.providerObj.metaModelName;
    const rows: [string, string][] = [];
    if (model === "authentik_providers_saml.samlprovider") {
        const p: SAMLProvider = await ctx.providers.providersSamlRetrieve({
            id: app.providerObj.pk,
        });
        rows.push(
            ["SSO URL (any binding; use for a single SSO URL field)", pub(p.urlUnified)],
            ["SSO URL (HTTP-Redirect only)", pub(p.urlSsoRedirect)],
            ["SSO URL (HTTP-POST only)", pub(p.urlSsoPost)],
            ["IdP entity ID / issuer", pub(p.urlIssuer)],
            ["Metadata URL", pub(p.urlDownloadMetadata)],
            ["SLO URL (HTTP-Redirect)", pub(p.urlSloRedirect)],
            ["ACS URL configured", p.acsUrl],
            ["Audience configured", p.audience ?? ""],
        );
        Object.assign(data, {
            protocol: "saml",
            sso_url: pub(p.urlUnified),
            sso_redirect: pub(p.urlSsoRedirect),
            sso_post: pub(p.urlSsoPost),
            issuer: pub(p.urlIssuer),
            metadata_url: pub(p.urlDownloadMetadata),
        });
        if (p.signingKp) {
            const kp = await ctx.crypto.cryptoCertificatekeypairsRetrieve({ kpUuid: p.signingKp });
            rows.push([
                "Signing certificate",
                `${kp.name} (expires ${kp.certExpiry?.toISOString().slice(0, 10) ?? "unknown"})`,
            ]);
            data.signing_certificate = kp.name;
            const certFile = ctx.options["cert-file"];
            if (typeof certFile === "string") {
                const pem = await ctx.crypto.cryptoCertificatekeypairsViewCertificateRetrieve({
                    kpUuid: p.signingKp,
                });
                writeFileSync(certFile, pem.data);
                rows.push(["Certificate PEM written to", certFile]);
                data.cert_file = certFile;
            }
        }
    } else if (model === "authentik_providers_oauth2.oauth2provider") {
        const p: OAuth2Provider = await ctx.providers.providersOauth2Retrieve({
            id: app.providerObj.pk,
        });
        const urls = await ctx.providers.providersOauth2SetupUrlsRetrieve({
            id: app.providerObj.pk,
        });
        rows.push(
            ["Client ID", p.clientId ?? ""],
            [
                "Client secret",
                p.clientType === "public"
                    ? "none (public client)"
                    : "hidden (use --secret-file PATH)",
            ],
            ["Issuer", pub(urls.issuer)],
            ["Discovery URL", pub(urls.providerInfo)],
            ["Authorize URL", pub(urls.authorize)],
            ["Token URL", pub(urls.token)],
            ["Userinfo URL", pub(urls.userInfo)],
            ["JWKS URL", pub(urls.jwks)],
            ["End-session URL", pub(urls.logout)],
            ["Redirect URIs configured", (p.redirectUris ?? []).map((r) => r.url).join(", ")],
        );
        Object.assign(data, {
            protocol: "oidc",
            client_id: p.clientId,
            issuer: pub(urls.issuer),
            discovery_url: pub(urls.providerInfo),
            authorize_url: pub(urls.authorize),
            token_url: pub(urls.token),
            userinfo_url: pub(urls.userInfo),
            jwks_url: pub(urls.jwks),
        });
        const secretFile = ctx.options["secret-file"];
        if (typeof secretFile === "string" && p.clientSecret) {
            writeFileSync(secretFile, `${p.clientSecret}\n`, { mode: 0o600 });
            rows.push(["Client secret written to", `${secretFile} (mode 600)`]);
            data.secret_file = secretFile;
        }
    } else {
        rows.push(["Provider", `${app.providerObj.name} (${app.providerObj.verboseName})`]);
    }
    for (const bc of app.backchannelProvidersObj)
        rows.push(["Backchannel provider", `${bc.name} (${bc.verboseName})`]);
    rows.push(["Launch URL", app.launchUrl ?? ""]);
    ctx.table(["Setting", "Value"], rows);
    data.public_base_url = publicBase;
    if (publicBase === ctx.baseUrl)
        ctx.out(
            `authentik's URLs above start with ${ctx.baseUrl}, the address this CLI uses. If users and the app reach authentik at another address, re-run with --public-url <that address>.`,
        );
    ctx.out(
        "Secrets are never printed. Tell the user where to find them (the file path above, or the provider page in the authentik Admin interface).",
    );
    ctx.finish(data);
}

interface Check {
    name: string;
    ok: boolean;
    detail: string;
}

export async function verify(ctx: Context, slug: string): Promise<void> {
    if (!slug)
        throw new CliError("Usage: ak-agent integration verify <app-slug> [--user USERNAME]");
    const checks: Check[] = [];
    const app = await ctx.core.coreApplicationsRetrieve({ slug });
    checks.push({
        name: "Application has a provider",
        ok: Boolean(app.providerObj),
        detail: app.providerObj?.name ?? "none",
    });
    const model = app.providerObj?.metaModelName;

    if (model === "authentik_providers_saml.samlprovider" && app.providerObj) {
        const p = await ctx.providers.providersSamlRetrieve({ id: app.providerObj.pk });
        checks.push({
            name: "Signing certificate set",
            ok: Boolean(p.signingKp),
            detail: p.signingKp ? "yes" : "unsigned assertions are rejected by most SPs",
        });
        if (p.signingKp) {
            const kp = await ctx.crypto.cryptoCertificatekeypairsRetrieve({ kpUuid: p.signingKp });
            const valid = kp.certExpiry ? kp.certExpiry.getTime() > Date.now() : false;
            checks.push({
                name: "Signing certificate valid",
                ok: valid,
                detail: kp.certExpiry?.toISOString().slice(0, 10) ?? "unknown",
            });
        }
        checks.push({
            name: "Audience set",
            ok: Boolean(p.audience),
            detail: p.audience || "empty",
        });
        try {
            const res = await ctx.publicGet(p.urlDownloadMetadata);
            const body = await res.text();
            checks.push({
                name: "Metadata reachable",
                ok: res.ok && body.includes("EntityDescriptor"),
                detail: `${res.status} ${p.urlDownloadMetadata}`,
            });
        } catch (e) {
            checks.push({ name: "Metadata reachable", ok: false, detail: (e as Error).message });
        }
    } else if (model === "authentik_providers_oauth2.oauth2provider" && app.providerObj) {
        const p = await ctx.providers.providersOauth2Retrieve({ id: app.providerObj.pk });
        const urls = await ctx.providers.providersOauth2SetupUrlsRetrieve({
            id: app.providerObj.pk,
        });
        checks.push({
            name: "Redirect URIs configured",
            ok: (p.redirectUris ?? []).length > 0,
            detail: (p.redirectUris ?? []).map((r) => r.url).join(", ") || "none",
        });
        // Providers created through the API or a blueprint default to no grant types,
        // which makes every authorization request fail with invalid_request.
        const grants = (p.grantTypes ?? []).map(String);
        checks.push({
            name: "Authorization code grant enabled",
            ok: grants.includes("authorization_code"),
            detail: grants.join(", ") || "no grant types: every login fails",
        });
        try {
            const res = await ctx.publicGet(urls.providerInfo);
            const doc = res.ok ? ((await res.json()) as { issuer?: string }) : {};
            checks.push({
                name: "Discovery document reachable",
                ok: res.ok,
                detail: `${res.status} ${urls.providerInfo}`,
            });
            checks.push({
                name: "Issuer matches",
                ok: doc.issuer === urls.issuer,
                detail: String(doc.issuer),
            });
        } catch (e) {
            checks.push({
                name: "Discovery document reachable",
                ok: false,
                detail: (e as Error).message,
            });
        }
    }
    for (const bc of app.backchannelProvidersObj) {
        checks.push({ name: `Backchannel provider ${bc.name}`, ok: true, detail: bc.verboseName });
    }
    const username = ctx.options.user;
    if (typeof username === "string") {
        const users = await ctx.core.coreUsersList({ username });
        const u = users.results[0];
        if (!u)
            checks.push({
                name: `User ${username} can access`,
                ok: false,
                detail: "user not found",
            });
        else {
            const access = await ctx.core.coreApplicationsCheckAccessRetrieve({
                slug,
                forUser: u.pk,
            });
            checks.push({
                name: `User ${username} can access`,
                ok: access.passing,
                detail: access.messages?.join("; ") || (access.passing ? "allowed" : "denied"),
            });
        }
    }

    const ok = checks.every((c) => c.ok);
    ctx.out(`## Verification for ${app.name}: ${ok ? "all checks passed" : "some checks failed"}`);
    ctx.out();
    ctx.table(
        ["Check", "Result", "Detail"],
        checks.map((c) => [c.name, c.ok ? "pass" : "FAIL", c.detail]),
    );
    ctx.out(
        `Final check, which only the user can do: open ${app.launchUrl ?? "the application"} and sign in through authentik.`,
    );
    ctx.finish({ ok, checks, launch_url: app.launchUrl });
    if (!ok) process.exitCode = 1;
}

export async function remove(ctx: Context, slug: string): Promise<void> {
    if (!slug) throw new CliError("Usage: ak-agent integration remove <app-slug> --confirm");
    const appliedPath = ctx.path("applied", `${slug}.json`);
    if (!existsSync(appliedPath)) {
        throw new CliError(
            `ak-agent has no record of creating "${slug}", so it will not remove it. Remove it in the Admin interface instead.`,
        );
    }
    const applied = JSON.parse(readFileSync(appliedPath, "utf8")) as { removal: string };
    requireConfirm(ctx, `delete the "${slug}" application and the objects created with it`);
    if (ctx.options["dry-run"]) {
        ctx.out(`Dry run: would remove the objects created for "${slug}".`);
        ctx.finish({ removed: false });
        return;
    }
    const result = await ctx.managed.managedBlueprintsImportCreate({ file: blob(applied.removal) });
    if (!result.success) throw new CliError(`Removal failed:\n${logLines(result).join("\n")}`);
    ctx.out(`Removed "${slug}" and the objects created with it.`);
    ctx.finish({ removed: true });
}
