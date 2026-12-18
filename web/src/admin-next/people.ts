/**
 * People and groups. A faceted directory instead of a user table, a group
 * hierarchy instead of a group table, and profile pages that answer "what can
 * this person reach, from where, with what?".
 */

import { authenticators, base, core, events as eventsApi, explain, kindFor } from "./api.js";
import { startCreate } from "./library.js";
import { confirmDelete, RefPicker, timeline } from "./parts.js";
import {
    ago,
    attempt,
    confirmDialog,
    empty,
    href,
    humanize,
    icon,
    navigate,
    sheet,
    toast,
    View,
} from "./ui.js";

import type {
    Application,
    AuthenticatedSession,
    Device,
    Event as AkEvent,
    Group,
    Token,
    User,
    UserTypeEnum,
} from "@goauthentik/api";

import { html, nothing } from "lit";
import { customElement, property, state } from "lit/decorators.js";

const typeLabel: Record<string, string> = {
    internal: "Staff",
    external: "External",
    service_account: "Service account",
    internal_service_account: "Internal service",
};

//#region Directory

@customElement("ak-next-people")
export class People extends View<{ users: User[]; count: number; next: boolean }> {
    @property() tab: "people" | "groups" = "people";
    @state() private q = "";
    @state() private type?: UserTypeEnum;
    @state() private active?: boolean = true;
    @state() private superuser?: boolean;
    private page = 1;
    protected reloadOn = ["q", "type", "active", "superuser"];

    private query(page: number) {
        return core.coreUsersList({
            search: this.q || undefined,
            type: this.type ? [this.type] : undefined,
            isActive: this.active,
            isSuperuser: this.superuser,
            includeGroups: true,
            ordering: "-last_login",
            pageSize: 48,
            page,
        });
    }

    protected load = async () => {
        this.page = 1;
        const r = await this.query(1);

        return { users: r.results, count: r.pagination.count, next: !!r.pagination.next };
    };

    private async more() {
        const r = await this.query(++this.page);

        this.data = {
            ...this.data!,
            users: [...this.data!.users, ...r.results],
            next: !!r.pagination.next,
        };
    }

    private facet<T>(
        label: string,
        current: T | undefined,
        value: T,
        set: (v: T | undefined) => void,
    ) {
        return html`<button
            class="chip"
            aria-pressed=${current === value}
            @click=${() => set(current === value ? undefined : value)}
        >
            ${label}
        </button>`;
    }

    protected render() {
        return html`<div class="page-head">
                <div>
                    <h1>People</h1>
                    <div class="row" style="margin-top:8px">
                        <button
                            class="chip"
                            aria-pressed=${this.tab === "people"}
                            @click=${() => navigate(href("people"))}
                        >
                            Directory
                        </button>
                        <button
                            class="chip"
                            aria-pressed=${this.tab === "groups"}
                            @click=${() => navigate(href("people/groups"))}
                        >
                            Groups
                        </button>
                    </div>
                </div>
                ${
                    this.tab === "people"
                        ? html`<div class="row">
                              <input
                                  class="search"
                                  type="search"
                                  placeholder="Name, username or email…"
                                  @change=${(e: Event) => (this.q = (e.target as HTMLInputElement).value)}
                              />
                              <button
                                  class="primary"
                                  @click=${() => startCreate(kindFor("core/users")!)}
                              >
                                  Add person
                              </button>
                          </div>`
                        : html`<button
                              class="primary"
                              @click=${() => startCreate(kindFor("core/groups")!)}
                          >
                              New group
                          </button>`
                }
            </div>
            ${this.tab === "groups" ? html`<ak-next-group-tree></ak-next-group-tree>` : super.render()}`;
    }

    protected view({ users, count, next }: { users: User[]; count: number; next: boolean }) {
        return html`<div class="row" style="margin-bottom:16px">
                ${this.facet("Active", this.active, true, (v) => (this.active = v))}
                ${this.facet("Deactivated", this.active, false, (v) => (this.active = v))}
                <span class="muted">·</span>
                ${Object.entries(typeLabel).map(([t, l]) =>
                    this.facet(l, this.type, t as UserTypeEnum, (v) => (this.type = v)),
                )}
                <span class="muted">·</span>
                ${this.facet("Superusers", this.superuser, true, (v) => (this.superuser = v))}
                <span class="muted" style="margin-left:auto">${count.toLocaleString()} people</span>
            </div>
            ${
                users.length
                    ? html`<div class="grid">
                          ${users.map(
                              (u) =>
                                  html`<a
                                      class="card stack"
                                      style="gap:8px"
                                      href=${href(`people/users/${u.pk}`)}
                                  >
                                      <div class="row" style="flex-wrap:nowrap">
                                          <img
                                              class="avatar"
                                              src=${u.avatar}
                                              alt=""
                                              loading="lazy"
                                          />
                                          <div style="min-width:0">
                                              <div
                                                  style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap"
                                              >
                                                  <b>${u.name || u.username}</b>
                                              </div>
                                              <div
                                                  class="muted"
                                                  style="font-size:12.5px;overflow:hidden;text-overflow:ellipsis"
                                              >
                                                  ${u.email || u.username}
                                              </div>
                                          </div>
                                      </div>
                                      <div class="row" style="gap:4px">
                                          ${u.isActive ? nothing : html`<span class="chip">Deactivated</span>`}
                                          ${u.isSuperuser ? html`<span class="chip warn">Superuser</span>` : nothing}
                                          ${u.type !== "internal" ? html`<span class="chip info">${typeLabel[u.type!]}</span>` : nothing}
                                          ${(u.groupsObj ?? []).slice(0, 3).map((g) => html`<span class="chip">${g.name}</span>`)}
                                          ${(u.groupsObj?.length ?? 0) > 3 ? html`<span class="muted">+${u.groupsObj!.length - 3}</span>` : nothing}
                                      </div>
                                      <div class="muted" style="font-size:12px">
                                          Last seen ${ago(u.lastLogin)}
                                      </div>
                                  </a>`,
                          )}
                      </div>`
                    : empty("Nobody matches these filters.")
            }
            ${next ? html`<p><button @click=${this.more}>Load more</button></p>` : nothing}`;
    }
}

@customElement("ak-next-group-tree")
export class GroupTree extends View<Group[]> {
    protected load = async () =>
        // ponytail: whole hierarchy in one request; lazy-load children if group counts reach the thousands.
        (
            await core.coreGroupsList({
                pageSize: 1000,
                includeUsers: false,
                includeChildren: true,
                ordering: "name",
            })
        ).results;

    protected view(groups: Group[]) {
        if (!groups.length) return empty("No groups yet.");
        const byPk = new Map(groups.map((g) => [g.pk, g]));

        const node = (g: Group, seen: Set<string>): unknown =>
            html`<li>
                <a class="row link" href=${href(`people/groups/${g.pk}`)}>
                    <b>${g.name}</b>
                    ${g.isSuperuser ? html`<span class="chip warn">Superuser</span>` : nothing}
                    ${g.rolesObj.map((r) => html`<span class="chip info">${r.name}</span>`)}
                </a>
                ${
                    g.children.length && !seen.has(g.pk)
                        ? html`<ul class="tree">
                              ${g.children
                                  .map((c) => byPk.get(c))
                                  .filter((c): c is Group => !!c)
                                  .map((c) => node(c, new Set([...seen, g.pk])))}
                          </ul>`
                        : nothing
                }
            </li>`;

        return html`<div class="card">
            <ul class="tree root">
                ${groups.filter((g) => !g.parents?.length).map((g) => node(g, new Set()))}
            </ul>
        </div>`;
    }
}

//#endregion

//#region Person

interface PersonData {
    user: User;
    apps: Application[];
    sessions: AuthenticatedSession[];
    devices: Device[];
    tokens: Token[];
    events: AkEvent[];
}

@customElement("ak-next-person")
export class Person extends View<PersonData> {
    @property() userId = "";
    protected reloadOn = ["userId"];

    protected load = async (): Promise<PersonData> => {
        const user = await core.coreUsersRetrieve({ id: Number(this.userId) });
        const settle = <T>(p: Promise<T>, d: T) => p.catch(() => d);

        const [apps, sessions, devices, tokens, evs] = await Promise.all([
            settle(
                core
                    .coreApplicationsAccessibleList({ forUser: user.pk, pageSize: 100 })
                    .then((r) => r.results),
                [],
            ),
            settle(
                core
                    .coreAuthenticatedSessionsList({ userUsername: user.username, pageSize: 50 })
                    .then((r) => r.results),
                [],
            ),
            settle(authenticators.authenticatorsAdminAllList({ user: user.pk }), []),
            settle(
                core
                    .coreTokensList({ userUsername: user.username, pageSize: 50 })
                    .then((r) => r.results),
                [],
            ),
            settle(
                eventsApi
                    .eventsEventsList({
                        username: user.username,
                        ordering: "-created",
                        pageSize: 20,
                    })
                    .then((r) => r.results),
                [],
            ),
        ]);

        return { user, apps, sessions, devices, tokens, events: evs };
    };

    private async recoveryLink(u: User) {
        try {
            const link = await core.coreUsersRecoveryCreate({ id: u.pk });

            sheet(
                "Recovery link",
                html`<p>Share this link with ${u.name || u.username}. It works once.</p>
                    <input
                        readonly
                        .value=${link.link}
                        @focus=${(e: Event) => (e.target as HTMLInputElement).select()}
                    />`,
            );
        } catch (e) {
            toast((await explain(e)).message, "bad");
        }
    }

    private async setPassword(u: User) {
        let password = "";

        const ok = await confirmDialog(
            `Set a password for ${u.username}`,
            html`<input
                type="password"
                autocomplete="new-password"
                @input=${(e: Event) => (password = (e.target as HTMLInputElement).value)}
            />`,
            "Set password",
        );

        if (ok && password)
            await attempt("Password set", () =>
                core.coreUsersSetPasswordCreate({ id: u.pk, userPasswordSetRequest: { password } }),
            );
    }

    private async impersonate(u: User) {
        let reason = "";

        const ok = await confirmDialog(
            `Act as ${u.username}?`,
            html`<p class="muted">
                    You'll browse as this person until you end impersonation. The reason is recorded
                    in the audit log.
                </p>
                <input
                    placeholder="Reason"
                    @input=${(e: Event) => (reason = (e.target as HTMLInputElement).value)}
                />`,
            "Impersonate",
        );

        if (
            ok &&
            (await attempt("Impersonating", () =>
                core.coreUsersImpersonateCreate({ id: u.pk, impersonationRequest: { reason } }),
            ))
        )
            window.location.assign(`${base}if/user/`);
    }

    private async toggleActive(u: User) {
        if (
            u.isActive &&
            !(await confirmDialog(
                `Deactivate ${u.username}?`,
                "They will be signed out everywhere and can't sign in until reactivated.",
                "Deactivate",
            ))
        )
            return;

        await attempt(u.isActive ? "Deactivated" : "Reactivated", () =>
            core.coreUsersPartialUpdate({
                id: u.pk,
                patchedUserRequest: { isActive: !u.isActive },
            }),
        );

        this.reload();
    }

    private async joinGroup(u: User, groupPk: string) {
        await attempt("Added to group", () =>
            core.coreGroupsAddUserCreate({ groupUuid: groupPk, userAccountRequest: { pk: u.pk } }),
        );

        this.reload();
    }

    private async leaveGroup(u: User, g: { pk: string; name: string }) {
        if (
            !(await confirmDialog(
                `Remove ${u.username} from ${g.name}?`,
                "They lose anything the group grants.",
                "Remove",
            ))
        )
            return;

        await attempt("Removed from group", () =>
            core.coreGroupsRemoveUserCreate({ groupUuid: g.pk, userAccountRequest: { pk: u.pk } }),
        );

        this.reload();
    }

    protected view({ user: u, apps, sessions, devices, tokens, events }: PersonData) {
        const userKind = kindFor("core/users")!;

        return html`<div class="page-head">
                <div class="row" style="gap:16px;flex-wrap:nowrap">
                    <img class="avatar lg" src=${u.avatar} alt="" />
                    <div>
                        <a class="eyebrow" href=${href("people")}>People</a>
                        <h1>${u.name || u.username}</h1>
                        <div class="row" style="margin-top:4px">
                            <span class="muted"
                                >${u.username}${u.email ? ` · ${u.email}` : ""}</span
                            >
                            ${u.isActive ? html`<span class="chip good">Active</span>` : html`<span class="chip bad">Deactivated</span>`}
                            ${u.isSuperuser ? html`<span class="chip warn">Superuser</span>` : nothing}
                            <span class="chip info">${typeLabel[u.type!] ?? u.type}</span>
                        </div>
                    </div>
                </div>
                <div class="row">
                    <button @click=${() => this.recoveryLink(u)}>Recovery link</button>
                    <button @click=${() => this.setPassword(u)}>Set password</button>
                    <button @click=${() => this.impersonate(u)}>Impersonate</button>
                    <button @click=${() => this.toggleActive(u)}>
                        ${u.isActive ? "Deactivate" : "Reactivate"}
                    </button>
                    <button
                        class="danger"
                        @click=${async () => (await confirmDelete(userKind, u)) && navigate(href("people"))}
                    >
                        Delete
                    </button>
                </div>
            </div>

            <div class="kpis">
                <div class="card kpi">
                    <div class="eyebrow">Last login</div>
                    <div>${ago(u.lastLogin)}</div>
                </div>
                <div class="card kpi">
                    <div class="eyebrow">Joined</div>
                    <div>${ago(u.dateJoined)}</div>
                </div>
                <div class="card kpi">
                    <div class="eyebrow">Password changed</div>
                    <div>
                        ${ago(u.passwordChangeDate)}${u.passwordLocked ? html` <span class="chip bad">Locked</span>` : nothing}
                    </div>
                </div>
                <div class="card kpi">
                    <div class="eyebrow">Sign-in methods</div>
                    <div>${devices.length} devices</div>
                </div>
            </div>

            <div class="cols section">
                <div class="stack">
                    <section class="card">
                        <h2>Can open</h2>
                        ${
                            apps.length
                                ? html`<div
                                      class="grid"
                                      style="grid-template-columns:repeat(auto-fill,minmax(160px,1fr))"
                                  >
                                      ${apps.map(
                                          (a) =>
                                              html`<a
                                                  class="row"
                                                  style="flex-wrap:nowrap"
                                                  href=${href(`apps/${a.slug}`)}
                                              >
                                                  ${icon(a.name, a.metaIconUrl)}<span
                                                      >${a.name}</span
                                                  >
                                              </a>`,
                                      )}
                                  </div>`
                                : html`<p class="muted">No applications.</p>`
                        }
                    </section>

                    <section class="card">
                        <h2>Belongs to</h2>
                        <div class="row" style="margin-bottom:10px">
                            ${(u.groupsObj ?? []).map(
                                (g) =>
                                    html`<span class="chip"
                                        ><a href=${href(`people/groups/${g.pk}`)}>${g.name}</a>
                                        <button
                                            class="ghost"
                                            style="padding:0"
                                            aria-label="Remove from ${g.name}"
                                            @click=${() => this.leaveGroup(u, g)}
                                        >
                                            ×
                                        </button></span
                                    >`,
                            )}
                            ${(u.rolesObj ?? []).map((r) => html`<span class="chip info">Role: ${r.name}</span>`)}
                            ${!u.groupsObj?.length && !u.rolesObj?.length ? html`<span class="muted">No groups.</span>` : nothing}
                        </div>
                        <ak-next-ref
                            .kind=${kindFor("core/groups")!}
                            @change=${(e: Event) => {
                                const pk = (e.target as RefPicker).value as string;

                                if (pk) this.joinGroup(u, pk);
                            }}
                        ></ak-next-ref>
                    </section>

                    <section class="card">
                        <h2>Profile</h2>
                        <ak-next-properties
                            .kind=${userKind}
                            .object=${u}
                            .only=${["username", "name", "email", "type", "path", "attributes"]}
                            @updated=${() => this.reload()}
                        ></ak-next-properties>
                    </section>

                    <section class="card">
                        <h2>Activity</h2>
                        ${timeline(events)}
                    </section>
                </div>

                <div class="stack">
                    <section class="card">
                        <header>
                            <h2>Signed in on</h2>
                            ${
                                sessions.length
                                    ? html`<button
                                          class="ghost danger"
                                          @click=${async () => {
                                              if (
                                                  !(await confirmDialog(
                                                      "Sign out everywhere?",
                                                      `${sessions.length} sessions will end.`,
                                                      "Sign out",
                                                  ))
                                              )
                                                  return;

                                              await Promise.all(
                                                  sessions.map((s) =>
                                                      core.coreAuthenticatedSessionsDestroy({
                                                          uuid: s.uuid!,
                                                      }),
                                                  ),
                                              );

                                              this.reload();
                                          }}
                                      >
                                          Sign out everywhere
                                      </button>`
                                    : nothing
                            }
                        </header>
                        ${
                            sessions.length
                                ? html`<div class="stack">
                                      ${sessions.map(
                                          (s) =>
                                              html`<div
                                                  class="row"
                                                  style="justify-content:space-between;flex-wrap:nowrap"
                                              >
                                                  <div>
                                                      <div>
                                                          ${s.userAgent.userAgent.family} on
                                                          ${s.userAgent.os.family}
                                                          ${s.current ? html`<span class="chip good">This session</span>` : nothing}
                                                      </div>
                                                      <div class="muted" style="font-size:12.5px">
                                                          ${s.lastIp}${s.geoIp?.city ? ` · ${s.geoIp.city}, ${s.geoIp.country}` : ""}
                                                          · ${ago(s.lastUsed)}
                                                      </div>
                                                  </div>
                                                  <button
                                                      class="ghost"
                                                      @click=${() =>
                                                          attempt("Session ended", () =>
                                                              core.coreAuthenticatedSessionsDestroy(
                                                                  {
                                                                      uuid: s.uuid!,
                                                                  },
                                                              ),
                                                          ).then(() => this.reload())}
                                                  >
                                                      End
                                                  </button>
                                              </div>`,
                                      )}
                                  </div>`
                                : html`<p class="muted">Not signed in anywhere.</p>`
                        }
                    </section>

                    <section class="card">
                        <h2>Sign-in methods</h2>
                        ${
                            devices.length
                                ? html`<div class="stack">
                                      ${devices.map(
                                          (d) =>
                                              html`<div>
                                                  <div>
                                                      ${d.name}
                                                      <span class="chip">${d.verboseName}</span>
                                                  </div>
                                                  <div class="muted" style="font-size:12.5px">
                                                      ${d.confirmed ? "Confirmed" : "Unconfirmed"} ·
                                                      last used ${ago(d.lastUsed)}
                                                  </div>
                                              </div>`,
                                      )}
                                  </div>`
                                : html`<p class="muted">Password only.</p>`
                        }
                    </section>

                    <section class="card">
                        <h2>Tokens</h2>
                        ${
                            tokens.length
                                ? html`<div class="stack">
                                      ${tokens.map(
                                          (t) =>
                                              html`<a
                                                  href=${`${href("object", { kind: "core/tokens", id: t.identifier })}`}
                                              >
                                                  <div class="mono">${t.identifier}</div>
                                                  <div class="muted" style="font-size:12.5px">
                                                      ${humanize(t.intent ?? "")} ·
                                                      ${t.expiring ? `expires ${ago(t.expires)}` : "never expires"}
                                                  </div>
                                              </a>`,
                                      )}
                                  </div>`
                                : html`<p class="muted">None.</p>`
                        }
                    </section>
                </div>
            </div>`;
    }
}

//#endregion

//#region Group

@customElement("ak-next-group")
export class GroupPage extends View<{ group: Group; members: User[]; count: number }> {
    @property() groupId = "";
    protected reloadOn = ["groupId"];

    protected load = async () => {
        const [group, members] = await Promise.all([
            core.coreGroupsRetrieve({
                groupUuid: this.groupId,
                includeChildren: true,
                includeParents: true,
                includeUsers: false,
            }),
            core.coreUsersList({ groupsByPk: [this.groupId], pageSize: 100, ordering: "username" }),
        ]);

        return { group, members: members.results, count: members.pagination.count };
    };

    protected view({ group: g, members, count }: { group: Group; members: User[]; count: number }) {
        const groupKind = kindFor("core/groups")!;

        return html`<div class="page-head">
                <div>
                    <div class="eyebrow">
                        <a href=${href("people/groups")}>Groups</a>
                        ${(g.parentsObj ?? []).map((p) => html` / <a href=${href(`people/groups/${p.pk}`)}>${p.name}</a>`)}
                    </div>
                    <h1>${g.name}</h1>
                    <div class="row" style="margin-top:4px">
                        <span class="muted">${count} members</span>
                        ${g.isSuperuser ? html`<span class="chip warn">Members are superusers</span>` : nothing}
                    </div>
                </div>
                <div class="row">
                    <button @click=${() => startCreate(groupKind, { parents: [g.pk] })}>
                        New subgroup
                    </button>
                    <button
                        class="danger"
                        @click=${async () => (await confirmDelete(groupKind, g)) && navigate(href("people/groups"))}
                    >
                        Delete
                    </button>
                </div>
            </div>
            <div class="cols">
                <div class="stack">
                    <section class="card">
                        <header><h2>Members</h2></header>
                        <ak-next-ref
                            .kind=${kindFor("core/users")!}
                            @change=${async (e: Event) => {
                                const pk = (e.target as RefPicker).value as number;

                                if (!pk) return;

                                await attempt("Member added", () =>
                                    core.coreGroupsAddUserCreate({
                                        groupUuid: g.pk,
                                        userAccountRequest: { pk },
                                    }),
                                );

                                this.reload();
                            }}
                        ></ak-next-ref>
                        ${
                            members.length
                                ? html`<div class="entities" style="margin-top:12px">
                                      ${members.map(
                                          (u) =>
                                              html`<div>
                                                  <img
                                                      class="avatar"
                                                      src=${u.avatar}
                                                      alt=""
                                                      loading="lazy"
                                                  />
                                                  <a
                                                      class="grow"
                                                      href=${href(`people/users/${u.pk}`)}
                                                  >
                                                      <div>${u.name || u.username}</div>
                                                      <div class="sub">
                                                          ${u.username} · last seen
                                                          ${ago(u.lastLogin)}
                                                      </div>
                                                  </a>
                                                  <button
                                                      class="ghost"
                                                      @click=${async () => {
                                                          await attempt("Member removed", () =>
                                                              core.coreGroupsRemoveUserCreate({
                                                                  groupUuid: g.pk,
                                                                  userAccountRequest: { pk: u.pk },
                                                              }),
                                                          );

                                                          this.reload();
                                                      }}
                                                  >
                                                      Remove
                                                  </button>
                                              </div>`,
                                      )}
                                  </div>`
                                : html`<p class="muted">No direct members.</p>`
                        }
                        ${count > members.length ? html`<p class="muted">Showing ${members.length} of ${count}.</p>` : nothing}
                    </section>
                    <section class="card">
                        <h2>Settings</h2>
                        <ak-next-properties
                            .kind=${groupKind}
                            .object=${g}
                            .only=${["name", "parents", "is_superuser", "roles", "attributes"]}
                            @updated=${() => this.reload()}
                        ></ak-next-properties>
                    </section>
                </div>
                <div class="stack">
                    ${
                        g.childrenObj?.length
                            ? html`<section class="card">
                                  <h2>Subgroups</h2>
                                  <div class="row">
                                      ${g.childrenObj.map((c) => html`<a class="chip" href=${href(`people/groups/${c.pk}`)}>${c.name}</a>`)}
                                  </div>
                              </section>`
                            : nothing
                    }
                    <section class="card">
                        <h2>Grants & dependencies</h2>
                        <ak-next-connections .kind=${groupKind} .object=${g}></ak-next-connections>
                    </section>
                    <section class="card">
                        <h2>Activity</h2>
                        <ak-next-activity pk=${g.pk}></ak-next-activity>
                    </section>
                </div>
            </div>`;
    }
}

//#endregion
