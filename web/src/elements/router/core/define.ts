/**
 * @file Colocated, lazily-loaded route descriptors.
 *   A feature declares its routes in a `*.routes.ts` beside its pages. The
 *   descriptor is eager — a path, a name, a `load()` — while the page module it
 *   names stays behind that dynamic import, so the interface's route table can
 *   import every descriptor without pulling a single page into the entry bundle.
 *   The descriptor is also the only sanctioned way to build a link to the route:
 *   `href()` substitutes the pattern's parameters, typed from the path literal,
 *   so a renamed segment is a type error rather than a runtime 404.
 */

import { formatInterfaceURL, toCurrentInterface } from "#elements/router/core/interfaces";
import {
    recordToSearchParams,
    type RouteParameterRecord,
    type RouterParameterInit,
} from "#elements/router/core/parameters";
import { Route, type RouteLike } from "#elements/router/core/Route";
import { type SlottedTemplateResult } from "#elements/types";

//#region Path parameter types

/**
 * The name at the head of a `:parameter` occurrence, stopping at the first
 * separator, group brace, or modifier: `pk/edit` → `pk`, `id{/*}?` → `id`.
 */
type ParameterHead<S extends string> = S extends `${infer Head}/${string}`
    ? ParameterHead<Head>
    : S extends `${infer Head}{${string}`
      ? ParameterHead<Head>
      : S extends `${infer Head}}${string}`
        ? ParameterHead<Head>
        : S extends `${infer Head}?`
          ? Head
          : S extends `${infer Head}*`
            ? Head
            : S extends `${infer Head}+`
              ? Head
              : S;

/**
 * The union of `:parameter` names in a `URLPattern` pathname.
 */
export type PathParameterNames<S extends string> = S extends `${string}:${infer Tail}`
    ? ParameterHead<Tail> | PathParameterNames<Tail>
    : never;

/**
 * The parameters {@linkcode RouteEntry.href} needs to build a path.
 *
 * @remarks
 *   The conditional wrapper is load-bearing: a bare mapped type here is an
 *   inference site for `S`, and the `string` it infers from `render`'s
 *   parameter beats the literal inferred from `path`. A conditional type is
 *   opaque to inference, so only `path` decides `S`.
 */
export type PathParameters<S extends string> = [PathParameterNames<S>] extends [never]
    ? Record<string, never>
    : { [K in PathParameterNames<S>]: string | number };

/**
 * `href` takes no parameter argument for a path that declares none.
 */
export type HrefParameters<S extends string> = [PathParameterNames<S>] extends [never]
    ? [parameters?: undefined, search?: RouterParameterInit]
    : [parameters: PathParameters<S>, search?: RouterParameterInit];

//#endregion

//#region Path formatting

const OPTIONAL_GROUP = /\{[^{}]*\}\?/g;
const PARAMETER = /:([A-Za-z0-9_]+)/g;
const TRAILING_WILDCARD = /\*+$/;
const DUPLICATE_SLASH = /\/{2,}/g;

/**
 * Substitute path parameters into a `URLPattern` pathname.
 *
 * Optional groups (`{/*}?`) and a trailing wildcard describe sub-navigation the
 * mounted view owns, so they are dropped rather than filled: the href names the
 * mount, and the view takes it from there.
 *
 * @throws {TypeError} When the pattern declares a parameter the caller omitted.
 */
export function formatRoutePath(pattern: string, parameters: RouteParameterRecord = {}): string {
    const path = pattern
        .replace(OPTIONAL_GROUP, "")
        .replace(PARAMETER, (_match, name: string) => {
            const value = parameters[name];

            if (value === null || value === undefined || value === "") {
                throw new TypeError(
                    `Cannot format route path "${pattern}": missing parameter "${name}".`,
                );
            }

            return encodeURIComponent(`${value}`);
        })
        .replace(TRAILING_WILDCARD, "")
        .replace(DUPLICATE_SLASH, "/");

    if (path === "/") return path;

    return path.replace(/\/$/, "");
}

//#endregion

//#region Descriptors

/**
 * A single route, as declared in a feature's `*.routes.ts`.
 *
 * @template S The pathname pattern, preserved as a literal so `href` can type
 *   its parameters.
 */
export interface RouteInit<S extends string> {
    /**
     * The `URLPattern` pathname, relative to the interface and leading-slashed.
     */
    path: S;

    /**
     * Stable identifier used for Sentry span naming. Defaults to the
     * descriptor's key in {@linkcode defineRoutes}.
     */
    name?: string;

    /**
     * Import the page module. Awaited before {@linkcode RouteInit.render}, and
     * the only place a `*.routes.ts` may reach for its pages.
     */
    load?: () => Promise<unknown>;

    /**
     * Render the page for the matched path parameters.
     */
    render: (parameters: PathParameters<S>) => SlottedTemplateResult;
}

/**
 * A declared route: its pattern, a typed href builder, and the {@linkcode Route}
 * the outlet drives.
 */
export interface RouteEntry<S extends string = string> {
    readonly path: S;
    readonly name: string;

    /**
     * Build an interface-absolute URL for this route.
     */
    href(...args: HrefParameters<S>): string;

    /**
     * Whether a pathname, relative to the interface, resolves to this route.
     */
    test(pathname: string): boolean;

    /**
     * The compiled route, for the interface's route table.
     *
     * @see {@linkcode routeTable}
     */
    readonly route: RouteLike;
}

export interface RouteGroupInit {
    /**
     * The interface the group's hrefs point into. Defaults to whichever
     * interface booted the router, which is what a feature wants whenever its
     * pages and its links live in the same bundle.
     */
    interfaceName?: string;
}

/**
 * The shape {@linkcode defineRoutes} reads: each entry carries its own path
 * literal, which {@linkcode defineRoute} has already fixed.
 */
export type RoutePathRecord = Record<string, { path: string }>;

export type RouteGroup<T extends RoutePathRecord> = {
    readonly [K in keyof T]: RouteEntry<T[K]["path"] & string>;
};

function buildSearch(search?: RouterParameterInit): string {
    if (!search) return "";

    const query = recordToSearchParams(search).toString();

    return query ? `?${query}` : "";
}

function createEntry<S extends string>(
    key: string,
    init: RouteInit<S>,
    { interfaceName }: RouteGroupInit,
): RouteEntry<S> {
    const name = init.name ?? key;

    let route: RouteLike | null = null;

    return {
        path: init.path,
        name,

        href(...[parameters, search]: HrefParameters<S>): string {
            const path = formatRoutePath(init.path, parameters as RouteParameterRecord);
            const query = buildSearch(search);

            if (interfaceName) {
                return formatInterfaceURL(interfaceName, path) + query;
            }

            return toCurrentInterface(path) + query;
        },

        test(pathname: string): boolean {
            return this.route.test(pathname);
        },

        get route(): RouteLike {
            route ??= new Route<PathParameters<S>>(
                init.path,
                async (parameters) => {
                    await init.load?.();

                    return init.render(parameters);
                },
                name,
            );

            return route;
        },
    };
}

/**
 * Declare one route.
 *
 * @remarks
 *   Each route is declared through its own call so that TypeScript fixes `S`
 *   from `path` before it types `render`'s parameter: a `render` that
 *   destructures its parameter is context-sensitive, and inferring a whole
 *   record of them at once widens `S` to `string`.
 */
export function defineRoute<const S extends string>(init: RouteInit<S>): RouteInit<S> {
    return init;
}

/**
 * Declare a feature's routes.
 *
 * Keys name the routes, and become the default Sentry span name. The returned
 * entries carry typed href builders, so call sites link by descriptor rather
 * than by hand-built string.
 *
 * @remarks
 *   A `*.routes.ts` must stay cheap to import: the interface's route table
 *   imports every one of them at boot. Reach for pages only through
 *   {@linkcode RouteInit.load}, and keep value imports out of the module —
 *   `import type` is erased, so a descriptor can still be typed against the
 *   page it names.
 * @example
 *     ```ts
 *     export const InvitationRoutes = defineRoutes({
 *     list: defineRoute({
 *     path: "/flow/stages/invitations",
 *     load: () => import("./InvitationListPage.js"),
 *     render: () => html`<ak-stage-invitation-list></ak-stage-invitation-list>`,
 *     }),
 *     });
 *
 *     InvitationRoutes.list.href(); // "/if/admin/flow/stages/invitations"
 *     ```
 */
export function defineRoutes<const T extends RoutePathRecord>(
    routes: T,
    init: RouteGroupInit = {},
): RouteGroup<T> {
    const entries = Object.entries(routes as unknown as Record<string, RouteInit<string>>).map(
        ([key, routeInit]) => [key, createEntry(key, routeInit, init)] as const,
    );

    return Object.freeze(Object.fromEntries(entries)) as RouteGroup<T>;
}

/**
 * Collect a group's compiled routes, in declaration order, for an interface's
 * route table.
 *
 * @remarks
 *   Declaration order is match order: a literal sub-route (`/providers/new`)
 *   must be declared before the sibling it would otherwise be shadowed by
 *   (`/providers/:id`).
 */
export function routeTable(
    ...groups: Record<string, { readonly route: RouteLike }>[]
): RouteLike[] {
    return groups.flatMap((group) => Object.values(group).map((entry) => entry.route));
}

//#endregion
