import { CliError, type Context, requireConfirm } from "../context.ts";

import type { Application, User } from "@goauthentik/api";

const SYNC_PROVIDERS: Record<string, string> = {
    "authentik_providers_scim.scimprovider": "SCIM",
    "authentik_providers_google_workspace.googleworkspaceprovider": "Google Workspace",
    "authentik_providers_microsoft_entra.microsoftentraprovider": "Microsoft Entra ID",
};

const OUTPOST_PROVIDERS = new Set([
    "authentik_providers_proxy.proxyprovider",
    "authentik_providers_ldap.ldapprovider",
    "authentik_providers_radius.radiusprovider",
    "authentik_providers_rac.racprovider",
]);

export type Downstream =
    | "disabled_by_sync"
    | "logged_out_backchannel"
    | "enforced_by_authentik"
    | "residual";

export interface AppImpact {
    slug: string;
    name: string;
    provider: string;
    downstream: Downstream;
    detail: string;
}

export interface Impact {
    user: {
        pk: number;
        username: string;
        name: string;
        email: string;
        is_active: boolean;
        is_superuser: boolean;
        type: string;
        groups: string[];
    };
    sessions: number;
    api_tokens: { identifier: string; intent: string; description: string }[];
    oauth_access_tokens: number;
    oauth_refresh_tokens: number;
    mfa_devices: { name: string; type: string }[];
    sources: { name: string; model: string }[];
    apps: AppImpact[];
    license: string;
    pending_offboarding: { id: string; scheduled_at: string; action: string } | null;
    blockers: string[];
    warnings: string[];
}

function userRow(u: User) {
    return [
        u.pk,
        u.username,
        u.name,
        u.email,
        u.isActive ? "active" : "inactive",
        u.type,
        u.isSuperuser ? "yes" : "no",
    ];
}

/** Resolve a user by pk, exact username, exact email, then search. Never guesses. */
export async function resolveUser(ctx: Context, query: string): Promise<User> {
    if (!query) throw new CliError("A user (username, email or ID) is required");
    if (/^\d+$/.test(query)) return ctx.core.coreUsersRetrieve({ id: Number(query) });
    for (const filter of [{ username: query }, { email: query }, { search: query }]) {
        const res = await ctx.core.coreUsersList({ ...filter, includeGroups: true, pageSize: 20 });
        const [only] = res.results;
        if (res.results.length === 1 && only) return only;
        if (res.results.length > 1) {
            const groupsOf = (u: User) => (u.groupsObj ?? []).map((g) => g.name);
            ctx.record.data = {
                ambiguous: res.results.map((u) => ({
                    pk: u.pk,
                    username: u.username,
                    email: u.email,
                    is_active: Boolean(u.isActive),
                    groups: groupsOf(u),
                })),
            };
            const lines = res.results.map(
                (u) =>
                    `- ${u.pk}: ${u.username} (${u.name}, ${u.email || "no email"}, ${u.isActive ? "active" : "inactive"}, groups: ${groupsOf(u).join(", ") || "none"})`,
            );
            throw new CliError(
                `"${query}" matches ${res.results.length} users. Ask the user which one they mean, then use the ID:\n${lines.join("\n")}`,
                4,
            );
        }
    }
    throw new CliError(`No user matches "${query}".`);
}

async function licenseStatus(ctx: Context): Promise<string> {
    try {
        return String((await ctx.enterprise.enterpriseLicenseSummaryRetrieve()).status);
    } catch {
        return "unknown";
    }
}

async function appImpact(ctx: Context, app: Application): Promise<AppImpact> {
    const provider = app.providerObj;
    const base = { slug: app.slug, name: app.name, provider: provider?.verboseName ?? "none" };
    const details: string[] = [];
    let downstream: Downstream = "residual";

    const sync = app.backchannelProvidersObj.filter((p) => SYNC_PROVIDERS[p.metaModelName]);
    if (sync.length) {
        downstream = "disabled_by_sync";
        details.push(
            `${sync.map((p) => `${SYNC_PROVIDERS[p.metaModelName]} (${p.name})`).join(", ")} will mark the account disabled, if the user is in its sync scope`,
        );
    }
    if (provider && OUTPOST_PROVIDERS.has(provider.metaModelName)) {
        downstream = "enforced_by_authentik";
        details.push(
            "access goes through an authentik outpost and stops with the authentik account",
        );
    }
    if (provider?.metaModelName === "authentik_providers_oauth2.oauth2provider") {
        const p = await ctx.providers.providersOauth2Retrieve({ id: provider.pk });
        if (p.logoutUri && p.logoutMethod === "backchannel") {
            if (downstream === "residual") downstream = "logged_out_backchannel";
            details.push(`OIDC back-channel logout is configured (${p.logoutUri})`);
        }
    }
    if (provider?.metaModelName === "authentik_providers_saml.samlprovider") {
        const p = await ctx.providers.providersSamlRetrieve({ id: provider.pk });
        if (p.slsUrl && p.logoutMethod === "backchannel") {
            if (downstream === "residual") downstream = "logged_out_backchannel";
            details.push(`SAML back-channel logout is configured (${p.slsUrl})`);
        }
    }
    if (downstream === "logged_out_backchannel") {
        details.push("the app session ends, but any local account in the app stays active");
    }
    if (downstream === "residual") {
        details.push(
            "no sync or back-channel logout: the app's own session and any local account stay active until removed in the app",
        );
    }
    return { ...base, downstream, detail: details.join("; ") };
}

export async function computeImpact(ctx: Context, user: User): Promise<Impact> {
    const [me, sessions, tokens, access, refresh, devices, connections, apps, superusers, license] =
        await Promise.all([
            ctx.core.coreUsersMeRetrieve(),
            ctx.core.coreAuthenticatedSessionsList({ userUsername: user.username, pageSize: 1 }),
            ctx.core.coreTokensList({ userUsername: user.username, pageSize: 100 }),
            ctx.oauth2.oauth2AccessTokensList({ user: user.pk, pageSize: 1 }),
            ctx.oauth2.oauth2RefreshTokensList({ user: user.pk, pageSize: 1 }),
            ctx.authenticators.authenticatorsAdminAllList({ user: user.pk }),
            ctx.sources.sourcesUserConnectionsAllList({ user: user.pk, pageSize: 100 }),
            ctx.core.coreApplicationsAccessibleList({ forUser: user.pk, pageSize: 100 }),
            ctx.core.coreUsersList({ isSuperuser: true, isActive: true, pageSize: 2 }),
            licenseStatus(ctx),
        ]);

    let pending: Impact["pending_offboarding"] = null;
    if (license !== "unlicensed" && license !== "unknown") {
        try {
            const res = await ctx.lifecycle.lifecycleUserOffboardingList({
                userUuid: user.uuid,
                status: "pending",
            });
            const p = res.results[0];
            if (p)
                pending = {
                    id: p.id,
                    scheduled_at: p.scheduledAt.toISOString(),
                    action: String(p.action),
                };
        } catch {
            // Lifecycle API unavailable; not fatal for an impact preview.
        }
    }

    const blockers: string[] = [];
    const warnings: string[] = [];
    if (me.user.pk === user.pk)
        blockers.push("This is your own account. Offboard it from another admin account.");
    if (user.type === "internal_service_account")
        blockers.push(
            "Internal service accounts are managed by authentik and cannot be offboarded.",
        );
    if (user.isSuperuser && user.isActive && superusers.pagination.count <= 1)
        blockers.push("This is the last active superuser. Promote another admin first.");
    if (!user.isActive) warnings.push("The account is already inactive.");
    if (user.isSuperuser) warnings.push("This user is a superuser; confirm with a second admin.");
    // A connection's sourceObj is the base Source (model "authentik_core.source");
    // only /sources/all/ resolves the concrete type, such as an LDAP source.
    const sourceTypes = new Map<string, string>();
    if (connections.results.length) {
        const all = await ctx.sources.sourcesAllList({ pageSize: 100 });
        for (const s of all.results) sourceTypes.set(s.pk, s.metaModelName);
    }
    const sources = connections.results.map((c) => ({
        name: c.sourceObj.name,
        model: sourceTypes.get(c.source) ?? c.sourceObj.metaModelName,
    }));
    for (const s of sources) {
        if (s.model === "authentik_sources_ldap.ldapsource")
            warnings.push(
                `The user comes from LDAP source "${s.name}". The account stays active in the directory, and a directory sync may reactivate it in authentik. Disable it in the directory too.`,
            );
        else if (s.model.startsWith("authentik_sources_"))
            warnings.push(
                `The user can sign in through source "${s.name}". The upstream account is not affected.`,
            );
    }
    if (pending)
        warnings.push(
            `An offboarding is already scheduled for ${pending.scheduled_at} (${pending.action}).`,
        );

    const appImpacts = await Promise.all(apps.results.map((a) => appImpact(ctx, a)));
    return {
        user: {
            pk: user.pk,
            username: user.username,
            name: user.name,
            email: user.email ?? "",
            is_active: Boolean(user.isActive),
            is_superuser: user.isSuperuser,
            type: String(user.type),
            groups: (user.groupsObj ?? []).map((g) => g.name),
        },
        sessions: sessions.pagination.count,
        api_tokens: tokens.results.map((t) => ({
            identifier: t.identifier,
            intent: String(t.intent),
            description: t.description ?? "",
        })),
        oauth_access_tokens: access.pagination.count,
        oauth_refresh_tokens: refresh.pagination.count,
        mfa_devices: devices.map((d) => ({ name: d.name, type: d.verboseName })),
        sources,
        apps: appImpacts,
        license,
        pending_offboarding: pending,
        blockers,
        warnings,
    };
}

function renderImpact(ctx: Context, impact: Impact): void {
    const u = impact.user;
    ctx.out(`## Offboarding impact: ${u.name || u.username} (${u.username}, ID ${u.pk})`);
    ctx.out();
    ctx.out(
        `- Email: ${u.email || "none"}; status: ${u.is_active ? "active" : "inactive"}; type: ${u.type}; superuser: ${u.is_superuser ? "yes" : "no"}`,
    );
    ctx.out(`- Groups: ${u.groups.join(", ") || "none"}`);
    ctx.out(`- Open authentik sessions: ${impact.sessions}`);
    ctx.out(`- API tokens / app passwords: ${impact.api_tokens.length}`);
    ctx.out(
        `- OAuth access / refresh tokens: ${impact.oauth_access_tokens} / ${impact.oauth_refresh_tokens}`,
    );
    ctx.out(
        `- MFA devices: ${impact.mfa_devices.map((d) => `${d.name} (${d.type})`).join(", ") || "none"}`,
    );
    ctx.out(`- Enterprise license: ${impact.license}`);
    ctx.out();
    ctx.out("### Applications the user can access");
    ctx.out();
    const label: Record<Downstream, string> = {
        disabled_by_sync: "Disabled downstream",
        logged_out_backchannel: "Logged out",
        enforced_by_authentik: "Blocked by authentik",
        residual: "MANUAL FOLLOW-UP",
    };
    if (impact.apps.length)
        ctx.table(
            ["Application", "Provider", "After offboarding", "Detail"],
            impact.apps.map((a) => [a.name, a.provider, label[a.downstream], a.detail]),
        );
    else ctx.out("None.\n");
    if (impact.blockers.length) {
        ctx.out("### Blocked");
        ctx.out();
        for (const b of impact.blockers) ctx.out(`- ${b}`);
        ctx.out();
    }
    if (impact.warnings.length) {
        ctx.out("### Warnings");
        ctx.out();
        for (const w of impact.warnings) ctx.out(`- ${w}`);
        ctx.out();
    }
}

export async function find(ctx: Context, query: string): Promise<void> {
    const res = await ctx.core.coreUsersList({ search: query || undefined, pageSize: 25 });
    ctx.table(
        ["ID", "Username", "Name", "Email", "Status", "Type", "Superuser"],
        res.results.map(userRow),
    );
    ctx.finish({
        users: res.results.map((u) => ({
            pk: u.pk,
            username: u.username,
            name: u.name,
            email: u.email,
            is_active: u.isActive,
        })),
    });
}

export async function impact(ctx: Context, query: string): Promise<void> {
    const user = await resolveUser(ctx, query);
    const result = await computeImpact(ctx, user);
    renderImpact(ctx, result);
    ctx.out(
        result.blockers.length
            ? "Next: do not offboard this user. Explain the blocker to the admin."
            : `Next: show this to the admin. After they approve, run \`ak-agent user offboard ${user.pk} --confirm\` (add \`--at <ISO time>\` to schedule).`,
    );
    ctx.finish({ impact: result });
}

export async function offboard(ctx: Context, query: string): Promise<void> {
    const action = (ctx.options.action as string) ?? "deactivate";
    if (!["deactivate", "delete"].includes(action))
        throw new CliError("--action must be deactivate or delete");
    const user = await resolveUser(ctx, query);
    const result = await computeImpact(ctx, user);
    ctx.record.data = { user_pk: user.pk, username: user.username, action };
    if (result.blockers.length) {
        renderImpact(ctx, result);
        throw new CliError(
            `Refusing to offboard ${user.username}:\n${result.blockers.map((b) => `- ${b}`).join("\n")}`,
            5,
        );
    }
    if (action === "delete" && ctx.options["confirm-delete"] !== user.username) {
        throw new CliError(
            `Deleting is permanent. Prefer deactivation. If the admin explicitly asked to delete, re-run with --confirm-delete ${user.username}.`,
            3,
        );
    }
    const at = ctx.options.at as string | undefined;
    const scheduled = at ? new Date(at) : null;
    if (scheduled && Number.isNaN(scheduled.getTime()))
        throw new CliError("--at must be an ISO 8601 date-time");
    if (scheduled && scheduled.getTime() <= Date.now())
        throw new CliError("--at must be in the future; omit it to offboard now");
    if (scheduled && !["valid", "expiry_soon"].includes(result.license)) {
        throw new CliError(
            "Scheduled offboarding needs an authentik Enterprise license. Offboard now instead, or schedule it manually.",
            6,
        );
    }

    requireConfirm(ctx, `${action} ${user.username}`);
    if (ctx.options["dry-run"]) {
        renderImpact(ctx, result);
        ctx.out(
            `Dry run: would ${action} ${user.username}${scheduled ? ` at ${scheduled.toISOString()}` : " now"}. Nothing was changed.`,
        );
        ctx.finish({ dry_run: true, impact: result });
        return;
    }

    if (scheduled) {
        const created = await ctx.lifecycle.lifecycleUserOffboardingCreate({
            userOffboardingRequest: {
                user: user.pk,
                scheduledAt: scheduled,
                action: action as "deactivate" | "delete",
                revokeSessions: !ctx.options["keep-sessions"],
                revokeTokens: !ctx.options["keep-tokens"],
            },
        });
        renderImpact(ctx, result);
        ctx.out(
            `Scheduled: ${user.username} will be ${action}d at ${scheduled.toISOString()} (offboarding ${created.id}). Cancel with \`ak-agent user reactivate ${user.pk} --confirm\`.`,
        );
        ctx.finish({ scheduled: true, offboarding_id: created.id, impact: result });
        return;
    }

    const revoked = {
        sessions: 0,
        api_tokens: 0,
        oauth_tokens: result.oauth_access_tokens + result.oauth_refresh_tokens,
    };
    if (action === "delete") {
        await ctx.core.coreUsersDestroy({ id: user.pk });
    } else {
        // Deactivation triggers authentik's own cleanup of sessions and OAuth tokens.
        await ctx.core.coreUsersPartialUpdate({
            id: user.pk,
            patchedUserRequest: { isActive: false },
        });
        // API tokens and app passwords are not removed by that cleanup; revoke them explicitly.
        for (const t of result.api_tokens) {
            await ctx.core.coreTokensDestroy({ identifier: t.identifier });
            revoked.api_tokens++;
        }
        const left = await ctx.core.coreAuthenticatedSessionsList({
            userUsername: user.username,
            pageSize: 100,
        });
        for (const s of left.results) {
            if (s.uuid) await ctx.core.coreAuthenticatedSessionsDestroy({ uuid: s.uuid });
        }
        // Deactivation usually ends the sessions itself; count what was open before, not
        // only what was left for us to delete.
        revoked.sessions = result.sessions;
    }
    if (action === "delete") {
        revoked.sessions = result.sessions;
        revoked.api_tokens = result.api_tokens.length;
    }

    const after =
        action === "delete"
            ? null
            : await ctx.core
                  .coreUsersRetrieve({ id: user.pk })
                  .then((u) => ({ is_active: Boolean(u.isActive) }));
    const residual = result.apps.filter((a) => a.downstream === "residual");
    ctx.out(`## ${user.username} was ${action}d`);
    ctx.out();
    ctx.out(`- authentik sessions ended: ${revoked.sessions}`);
    ctx.out(`- API tokens / app passwords revoked: ${revoked.api_tokens}`);
    ctx.out(`- OAuth tokens revoked: ${revoked.oauth_tokens}`);
    ctx.out();
    const synced = result.apps.filter((a) => a.downstream !== "residual");
    if (synced.length) {
        ctx.out("### Handled automatically");
        ctx.out();
        for (const a of synced) ctx.out(`- ${a.name}: ${a.detail}`);
        ctx.out();
    }
    ctx.out("### The admin still needs to");
    ctx.out();
    if (!residual.length && !result.warnings.length) ctx.out("- Nothing else found.");
    for (const a of residual)
        ctx.out(`- ${a.name}: remove or disable the account in the app itself (${a.detail}).`);
    for (const w of result.warnings.filter((w) => !w.startsWith("The account is already")))
        ctx.out(`- ${w}`);
    ctx.finish({ action, after, revoked, impact: result, residual: residual.map((a) => a.slug) });
}

export async function reactivate(ctx: Context, query: string): Promise<void> {
    const user = await resolveUser(ctx, query);
    requireConfirm(ctx, `reactivate ${user.username}`);
    const result = await computeImpact(ctx, user);
    if (ctx.options["dry-run"]) {
        ctx.out(
            `Dry run: would reactivate ${user.username}${result.pending_offboarding ? " and cancel the scheduled offboarding" : ""}.`,
        );
        ctx.finish({ dry_run: true });
        return;
    }
    if (result.pending_offboarding)
        await ctx.lifecycle.lifecycleUserOffboardingDestroy({ id: result.pending_offboarding.id });
    if (!user.isActive)
        await ctx.core.coreUsersPartialUpdate({
            id: user.pk,
            patchedUserRequest: { isActive: true },
        });
    ctx.out(
        `${user.username} is active${result.pending_offboarding ? " and the scheduled offboarding was cancelled" : ""}.`,
    );
    ctx.out(
        "Revoked sessions and tokens do not come back: the user signs in again and recreates any tokens. Apps synced through SCIM or similar will re-enable the account on the next sync.",
    );
    ctx.finish({
        reactivated: true,
        cancelled_offboarding: result.pending_offboarding?.id ?? null,
    });
}
