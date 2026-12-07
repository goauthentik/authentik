import "#elements/ak-i";
import type { Icon } from "#elements/ak-i";
import { iconRegistry } from "#elements/Icon/IconRegistry";

import type { IconifyJSON } from "@iconify/types";
import { afterEach, describe, expect, it } from "vitest";

const catalog: IconifyJSON = {
    prefix: "test",
    width: 24,
    height: 24,
    icons: {
        square: { body: '<path fill="currentColor" d="M0 0h24v24H0z"/>' },
        wide: { body: '<path fill="currentColor" d="M0 0h48v24H0z"/>', width: 48 },
    },
    aliases: {
        "box": { parent: "square" },
        "box.rotated": { parent: "box", rotate: 1 },
    },
};

const override: IconifyJSON = {
    prefix: "override",
    icons: { square: { body: '<circle cx="8" cy="8" r="8"/>' } },
};

const mounted = new Set<Icon>();

async function mount(icon: string): Promise<Icon> {
    const element = document.body.appendChild(document.createElement("ak-i"));
    element.icon = icon;
    mounted.add(element);
    await element.updateComplete;

    return element;
}

const svg = (element: Icon) => element.renderRoot.querySelector("svg");

afterEach(() => {
    mounted.forEach((element) => element.remove());
    mounted.clear();
    iconRegistry.reset();
});

describe("ak-i with the icon registry", () => {
    it("applies the catalog's default dimensions to a named icon", async () => {
        iconRegistry.setCatalogs([catalog]);
        const element = await mount("square");

        expect(element.status).toBe("rendered");
        expect(svg(element)?.getAttribute("viewBox")).toBe("0 0 24 24");
    });

    it("keeps an icon's own dimensions over the catalog's", async () => {
        iconRegistry.setCatalogs([catalog]);

        expect(svg(await mount("wide"))?.getAttribute("viewBox")).toBe("0 0 48 24");
    });

    it("resolves alias chains and their transforms", async () => {
        iconRegistry.setCatalogs([catalog]);

        expect(iconRegistry.findIcon("box")?.body).toBe(catalog.icons.square.body);
        expect(iconRegistry.findIcon("box.rotated")?.rotate).toBe(1);
        expect(iconRegistry.findIcon("box")).not.toHaveProperty("parent");
    });

    it("prefers the last catalog", () => {
        iconRegistry.setCatalogs([catalog, override]);

        expect(iconRegistry.findIcon("square")?.body).toBe(override.icons.square.body);
        expect(iconRegistry.findIcon("wide")?.width).toBe(48);
    });

    it("fails an unknown name", async () => {
        iconRegistry.setCatalogs([catalog]);

        expect((await mount("nonexistent")).status).toBe("failed");
    });

    it("re-renders connected icons when the catalogs change", async () => {
        iconRegistry.setCatalogs([]);
        const element = await mount("square");
        expect(element.status).toBe("failed");

        iconRegistry.addCatalog(catalog);
        await element.updateComplete;

        expect(element.status).toBe("rendered");
    });

    it("looks itself up again when reconnected after a change", async () => {
        iconRegistry.setCatalogs([catalog]);
        const element = await mount("square");
        element.remove();

        iconRegistry.setCatalogs([]);
        document.body.append(element);
        await element.updateComplete;

        expect(element.status).toBe("failed");
    });

    it("finds the bundled semantic names by default", () => {
        expect(iconRegistry.findIcon("action.add")?.width).toBe(640);
    });
});
