/**
 * @file Navigation guards.
 *   A page with unsaved work can refuse a navigation away from it. Modals never
 *   needed this — closing one was the only way out — but a full-page form is
 *   left by the back button, the sidebar, and a typed URL alike, so the refusal
 *   has to live where every one of those passes: `navigate`, the outlet's
 *   `popstate` handling, and `beforeunload` for a real page load.
 *   A guard answers synchronously, because `popstate` and `beforeunload` give it
 *   no chance to await. A guard that wants to _ask_ the user returns `false`
 *   now, puts its own dialog on screen, and navigates again once answered.
 *   The router core stays free of UI.
 */

/**
 * Decides whether a navigation away from the current page may proceed.
 *
 * @param destination Where the navigation is headed. A guard may let some
 *   destinations through — a form permitting links within its own subtree.
 *
 * @returns `true` to allow the navigation.
 */
export type NavigationGuard = (destination: URL) => boolean;

const guards = new Set<NavigationGuard>();

/**
 * Warn before a full page load — a reload, a cross-interface link, or closing
 * the tab — while any guard is registered. The browser shows its own wording.
 */
const onBeforeUnload = (event: BeforeUnloadEvent): void => {
    if (mayNavigate(new URL(window.location.href))) return;

    event.preventDefault();
};

/**
 * Register a guard for as long as a page has unsaved work.
 *
 * @returns A function that removes the guard. Call it on disconnect; a guard
 *   left registered blocks the whole interface.
 */
export function registerNavigationGuard(guard: NavigationGuard): () => void {
    if (!guards.size) {
        window.addEventListener("beforeunload", onBeforeUnload);
    }

    guards.add(guard);

    return () => {
        if (!guards.delete(guard)) return;

        if (!guards.size) {
            window.removeEventListener("beforeunload", onBeforeUnload);
        }
    };
}

/**
 * Whether every registered guard allows a navigation to `destination`.
 *
 * @remarks
 *   Every guard is consulted, even once one has refused, so a guard that opens
 *   a confirmation is not skipped by the order it registered in.
 */
export function mayNavigate(destination: URL): boolean {
    let allowed = true;

    for (const guard of guards) {
        if (!guard(destination)) {
            allowed = false;
        }
    }

    return allowed;
}

/**
 * Whether any guard is registered.
 */
export function hasNavigationGuards(): boolean {
    return guards.size > 0;
}

/**
 * Drop every guard.
 *
 * @remarks
 *   Test-only. Production call sites use the disposer
 *   {@linkcode registerNavigationGuard} returns.
 */
export function clearNavigationGuards(): void {
    guards.clear();

    window.removeEventListener("beforeunload", onBeforeUnload);
}
