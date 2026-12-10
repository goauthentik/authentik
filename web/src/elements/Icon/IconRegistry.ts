import Awesome from "./essentials/ak-fa7-actions.json" with { type: "json" };
import Patternfly from "./essentials/patternfly-icons.json" with { type: "json" };

import type { IconifyIcon, IconifyJSON } from "@iconify/types";
import { getIconData } from "@iconify/utils/lib/icon-set/get-icon";

const DEFAULT_CATALOGS: readonly IconifyJSON[] = [
    Awesome as unknown as IconifyJSON,
    Patternfly as unknown as IconifyJSON,
];

/**
 * The icon and alias names the bundled catalogs define. Names from a catalog added at runtime
 * aren't in it, so `akIcon()` can't take them; give those to `<ak-i icon="…">` instead.
 */
export type IconName =
    | keyof typeof Awesome.icons
    | keyof typeof Awesome.aliases
    | keyof typeof Patternfly.icons
    | keyof typeof Patternfly.aliases;

/**
 * @class IconRegistry Holds the global (or at least SPA-level) Icon catalog. Event targets, it
 *   turns out, don't have to be DOM objects if all they're doing is issuing events.
 */
export class IconRegistry extends EventTarget {
    static readonly changeEvent = "change";

    // Kept highest-priority first, so lookups can stop at the first match.
    #scannable: IconifyJSON[] = DEFAULT_CATALOGS.toReversed();

    setCatalogs(catalogs: readonly IconifyJSON[]) {
        this.#scannable = catalogs.toReversed();
        this.dispatchEvent(new Event(IconRegistry.changeEvent));
    }

    addCatalog(catalog: IconifyJSON) {
        this.setCatalogs([...this.#scannable.toReversed(), catalog]);
    }

    reset() {
        this.setCatalogs(DEFAULT_CATALOGS);
    }

    findIcon(name: string): IconifyIcon | null {
        for (const catalog of this.#scannable) {
            const icon = getIconData(catalog, name);

            if (icon) {
                return icon;
            }
        }

        return null;
    }
}

export const iconRegistry = new IconRegistry();
