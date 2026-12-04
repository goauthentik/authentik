import { IconifyAlias, IconifyIcon, IconifyJSON } from "@iconify/types";

import type { LitElement, ReactiveController } from "lit";

type ReactiveElementHost = LitElement & ReactiveController;

export class IconRequest extends Event {
    static readonly eventName = "icon-request";

    public icon: IconifyIcon | Promise<IconifyIcon> | null = null;
    public name: string;

    constructor(name: string) {
        super(IconRequest.eventName, { bubbles: true, composed: true });
        this.name = name;
    }

    set(icon: IconifyIcon | Promise<IconifyIcon> | null) {
        this.icon = icon;
    }
}

type RegisteredIcons = Omit<IconifyJSON, "icons" | "aliases"> & {
    icons: Map<string, IconifyIcon>;
    aliases: Map<string, IconifyAlias>;
};

const registerCatalog = (catalog: IconifyJSON): RegisteredIcons => ({
    ...catalog,
    icons: new Map(Object.entries(catalog.icons ?? {})),
    aliases: new Map(Object.entries(catalog.aliases ?? {})),
});

export class IconRegistry implements ReactiveController {
    #catalogs: IconifyJSON[] = [];
    #scannable: RegisteredIcons[] = [];
    #host: ReactiveElementHost;

    constructor(host: ReactiveElementHost, initialCatalogs?: IconifyJSON | IconifyJSON[]) {
        this.#host = host;
        if (initialCatalogs) {
            this.#catalogs = Array.isArray(initialCatalogs) ? initialCatalogs : [initialCatalogs];
        }
        this.#makeScannable();
    }

    #makeScannable() {
        this.#scannable = this.#catalogs.toReversed().map(registerCatalog);
    }

    addCatalog(catalog: IconifyJSON) {
        this.#catalogs.push(catalog);
        this.#makeScannable();
    }

    findIcon(name: string) {
        for (const catalog of this.#scannable) {
            const alias = catalog.aliases.get(name);
            if (alias) {
                const icon = catalog.icons.get(alias.parent);
                if (icon) {
                    return {
                        ...icon,
                        ...alias,
                    };
                }
                console.warn(
                    `No matching icon '${alias.parent}' found for alias '${name}' in '${catalog.prefix}'`,
                );
            }
            const icon = catalog.icons.get(name);
            if (icon) {
                return icon;
            }
        }
        return null;
    }

    handleIconRequest = (ev: IconRequest) => {
        ev.set(this.findIcon(ev.name));
    };

    hostConnected() {
        this.#host.addEventListener(IconRequest.eventName, this.handleIconRequest);
    }

    hostDisconnected() {
        this.#host.removeEventListener(IconRequest.eventName, this.handleIconRequest);
    }
}

declare global {
    interface GlobalEventHandlersEventMap {
        [IconRequest.eventName]: IconRequest;
    }
}
