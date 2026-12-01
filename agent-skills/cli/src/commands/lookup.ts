import { CliError, type Context, requireConfirm } from "../context.ts";
import { find as findUsers } from "./user.ts";

export async function info(ctx: Context): Promise<void> {
    const [version, me, license] = await Promise.all([
        ctx.admin.adminVersionRetrieve(),
        ctx.core.coreUsersMeRetrieve(),
        ctx.enterprise.enterpriseLicenseSummaryRetrieve().catch(() => null),
    ]);
    ctx.out(`## authentik at ${ctx.baseUrl}`);
    ctx.out();
    ctx.out(
        `- Version: ${version.versionCurrent}${version.outdated ? ` (outdated; latest ${version.versionLatest})` : ""}`,
    );
    ctx.out(`- Acting as: ${me.user.username}${me.user.isSuperuser ? " (superuser)" : ""}`);
    ctx.out(`- Enterprise license: ${license?.status ?? "unknown"}`);
    ctx.finish({
        url: ctx.baseUrl,
        version: version.versionCurrent,
        user: me.user.username,
        superuser: me.user.isSuperuser,
        license: license?.status ?? "unknown",
    });
}

const KINDS = ["users", "apps", "groups", "flows", "certs", "mappings", "providers"] as const;

export async function find(ctx: Context, kind: string, query: string): Promise<void> {
    const search = query || undefined;
    switch (kind) {
        case "users":
            return findUsers(ctx, query);
        case "apps": {
            const res = await ctx.core.coreApplicationsList({ search, pageSize: 50 });
            ctx.table(
                ["Slug", "Name", "Provider", "Launch URL"],
                res.results.map((a) => [a.slug, a.name, a.providerObj?.verboseName, a.launchUrl]),
            );
            return ctx.finish({
                apps: res.results.map((a) => ({
                    slug: a.slug,
                    name: a.name,
                    provider: a.providerObj?.metaModelName ?? null,
                })),
            });
        }
        case "groups": {
            const res = await ctx.core.coreGroupsList({
                search,
                pageSize: 50,
                includeUsers: false,
            });
            ctx.table(
                ["Name", "Superuser", "Members"],
                res.results.map((g) => [g.name, g.isSuperuser, g.users?.length]),
            );
            return ctx.finish({ groups: res.results.map((g) => ({ pk: g.pk, name: g.name })) });
        }
        case "flows": {
            const res = await ctx.flows.flowsInstancesList({ search, pageSize: 50 });
            ctx.table(
                ["Slug", "Name", "Designation"],
                res.results.map((f) => [f.slug, f.name, f.designation]),
            );
            return ctx.finish({
                flows: res.results.map((f) => ({ slug: f.slug, designation: f.designation })),
            });
        }
        case "certs": {
            const res = await ctx.crypto.cryptoCertificatekeypairsList({ search, pageSize: 50 });
            ctx.table(
                ["Name", "Expires", "Has private key"],
                res.results.map((c) => [
                    c.name,
                    c.certExpiry?.toISOString().slice(0, 10),
                    c.privateKeyAvailable,
                ]),
            );
            return ctx.finish({
                certs: res.results.map((c) => ({ name: c.name, expires: c.certExpiry })),
            });
        }
        case "mappings": {
            const res = await ctx.propertyMappings.propertymappingsAllList({
                search,
                pageSize: 100,
            });
            ctx.table(
                ["Name", "Type", "Managed"],
                res.results.map((m) => [m.name, m.verboseName, m.managed]),
            );
            return ctx.finish({
                mappings: res.results.map((m) => ({
                    name: m.name,
                    type: m.metaModelName,
                    managed: m.managed,
                })),
            });
        }
        case "providers": {
            const res = await ctx.providers.providersAllList({ search, pageSize: 50 });
            ctx.table(
                ["Name", "Type", "Application"],
                res.results.map((p) => [
                    p.name,
                    p.verboseName,
                    p.assignedApplicationSlug ?? p.assignedBackchannelApplicationSlug,
                ]),
            );
            return ctx.finish({
                providers: res.results.map((p) => ({
                    pk: p.pk,
                    name: p.name,
                    type: p.metaModelName,
                })),
            });
        }
        default:
            throw new CliError(`Usage: ak-agent find <${KINDS.join("|")}> [query]`);
    }
}

/** A group's members, and which of them belong to other groups too. */
export async function groupMembers(ctx: Context, query: string): Promise<void> {
    if (!query) throw new CliError("Usage: ak-agent group members <group name or ID>");
    let groups = (await ctx.core.coreGroupsList({ name: query, pageSize: 2 })).results;
    if (!groups.length)
        groups = (await ctx.core.coreGroupsList({ search: query, pageSize: 20 })).results;
    if (!groups.length) throw new CliError(`No group matches "${query}".`);
    if (groups.length > 1) {
        ctx.record.data = { ambiguous: groups.map((g) => ({ pk: g.pk, name: g.name })) };
        throw new CliError(
            `"${query}" matches ${groups.length} groups. Ask the user which one they mean:\n${groups.map((g) => `- ${g.name}`).join("\n")}`,
            4,
        );
    }
    const [group] = groups;
    if (!group) throw new CliError(`No group matches "${query}".`);
    const members = [];
    for (let page = 1; ; page++) {
        const res = await ctx.core.coreUsersList({
            groupsByPk: [group.pk],
            includeGroups: true,
            pageSize: 100,
            page,
        });
        members.push(...res.results);
        if (!res.pagination.next) break;
    }
    const rows = members.map((u) => ({
        pk: u.pk,
        username: u.username,
        name: u.name,
        email: u.email ?? "",
        is_active: Boolean(u.isActive),
        is_superuser: u.isSuperuser,
        other_groups: (u.groupsObj ?? []).map((g) => g.name).filter((n) => n !== group.name),
    }));
    ctx.out(`## ${group.name}: ${rows.length} member${rows.length === 1 ? "" : "s"}`);
    ctx.out();
    if (rows.length)
        ctx.table(
            ["ID", "Username", "Name", "Email", "Status", "Superuser", "Also in"],
            rows.map((r) => [
                r.pk,
                r.username,
                r.name,
                r.email,
                r.is_active ? "active" : "inactive",
                r.is_superuser ? "yes" : "no",
                r.other_groups.join(", ") || "—",
            ]),
        );
    const shared = rows.filter((r) => r.other_groups.length);
    if (shared.length) {
        ctx.out("### Members of other groups too");
        ctx.out();
        for (const r of shared)
            ctx.out(
                `- ${r.username} is also in ${r.other_groups.join(", ")}. Deactivating the account ends that access too. Ask the admin whether to include them before changing anything.`,
            );
        ctx.out();
    }
    ctx.finish({ group: { pk: group.pk, name: group.name }, members: rows });
}

/** Escape hatch for anything the dedicated commands don't cover. */
export async function api(ctx: Context, method: string, path: string): Promise<void> {
    const verb = (method ?? "").toUpperCase();
    if (!verb || !path)
        throw new CliError(
            "Usage: ak-agent api <GET|POST|PATCH|PUT|DELETE> <path> [--data JSON] [--allow-write --confirm]",
        );
    const isWrite = !["GET", "HEAD"].includes(verb);
    if (isWrite) {
        if (!ctx.options["allow-write"]) {
            throw new CliError(
                "Raw writes are disabled by default. Prefer a dedicated command; if none fits, show the user the exact request and re-run with --allow-write --confirm.",
                3,
            );
        }
        requireConfirm(ctx, `${verb} ${path}`);
    }
    let body: unknown;
    if (typeof ctx.options.data === "string") {
        try {
            body = JSON.parse(ctx.options.data);
        } catch {
            throw new CliError("--data must be valid JSON");
        }
    }
    if (ctx.options["dry-run"] && isWrite) {
        ctx.out(
            `Dry run: would send ${verb} ${path}${body ? ` with ${JSON.stringify(body)}` : ""}.`,
        );
        return ctx.finish({ dry_run: true });
    }
    const res = await ctx.raw(verb, path, body);
    const text = await res.text();
    let parsed: unknown = text;
    try {
        parsed = JSON.parse(text);
    } catch {
        // Not JSON; return as text.
    }
    ctx.out(`${verb} ${path} → ${res.status}`);
    ctx.out();
    ctx.out("```json");
    ctx.out(typeof parsed === "string" ? parsed : JSON.stringify(parsed, null, 2));
    ctx.out("```");
    ctx.finish({ status: res.status, body: parsed });
    if (!res.ok) process.exitCode = 1;
}
