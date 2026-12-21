/**
 * @file Pure path helpers for path-routed tabs.
 *   A tab panel is a slotted child named `page-<segment>`; its URL is the tab
 *   group's mount path plus that segment (`/if/user/settings` + `sessions` →
 *   `/if/user/settings/sessions`). These functions map between the two and pick
 *   the active tab from a location. No DOM, no globals — unit-testable in Node.
 */

/**
 * The `slot` prefix every tab panel carries. The URL segment is the slot name
 * with this removed.
 */
export const SLOT_PREFIX = "page-";

export const slotToSegment = (slot: string): string => slot.slice(SLOT_PREFIX.length);
export const segmentToSlot = (segment: string): string => `${SLOT_PREFIX}${segment}`;

/**
 * The segments a location names past the group's base, empty when it names none
 * — the bare base, or a path outside the group's subtree.
 *
 * An empty result is what separates "no tab chosen" from "the first tab", which
 * share a rendering on desktop but not on a narrow viewport, where the group
 * shows an index until a tab is opened. The first segment selects this group's
 * tab; the rest belong to whatever nests below it.
 *
 * @param base The group's mount path, e.g. `/if/user/settings`.
 * @param pathname The current `location.pathname`.
 */
export function pluckPathSegments(base: string, pathname: string): string[] {
    const normalizedBase = base.replace(/\/+$/, "");

    if (!pathname.startsWith(`${normalizedBase}/`)) {
        return [];
    }

    return pathname
        .slice(normalizedBase.length + 1)
        .split("/")
        .filter(Boolean);
}

/**
 * The active tab slot for a location, or `null` when the group has no tabs.
 *
 * The first tab is the default: the bare base (and any path outside the group's
 * subtree) resolves to it. A path whose first segment past the base names a
 * known tab selects that tab; an unknown segment falls back to the first.
 *
 * @param base The group's mount path, e.g. `/if/user/settings`.
 * @param pathname The current `location.pathname`.
 * @param slots The group's slot names, in tab order.
 */
export function activeSlotForPath(
    base: string,
    pathname: string,
    slots: readonly string[],
): string | null {
    const [segment] = pluckPathSegments(base, pathname);

    if (segment) {
        const slot = segmentToSlot(segment);

        if (slots.includes(slot)) {
            return slot;
        }
    }

    return slots[0] ?? null;
}

/**
 * The URL a tab links to: `base/segment`, for every tab including the first.
 *
 * The bare base stays valid and still resolves to the first tab, so existing
 * links keep working; giving the first tab its own URL is what leaves the bare
 * base free to mean the index.
 *
 * @param base The group's mount path.
 * @param slotName The tab's slot name.
 */
export function tabHref(base: string, slotName: string): string {
    const normalizedBase = base.replace(/\/+$/, "");

    return `${normalizedBase}/${slotToSegment(slotName)}`;
}
