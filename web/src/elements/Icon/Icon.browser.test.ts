import { akIcon, type Icon } from "#elements/ak-i";
import { iconRegistry } from "#elements/Icon/IconRegistry";

import type { IconifyIcon, IconifyJSON } from "@iconify/types";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cdp } from "vitest/browser";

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

async function mount(icon: string | IconifyIcon): Promise<Icon> {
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

    it("warns once about a name no catalog holds", async () => {
        const warn = vi.spyOn(console, "warn").mockImplementation(() => {});

        await mount("missing.reported-once");
        await mount("missing.reported-once");

        expect(warn).toHaveBeenCalledOnce();
        expect(warn.mock.calls[0][0]).toContain('"missing.reported-once"');

        warn.mockRestore();
    });

    it("types builder names against the bundled catalogs", () => {
        akIcon({ icon: "action.add" });
        // @ts-expect-error: not a name in the bundled catalogs
        akIcon({ icon: "action.nonexistent" });
    });

    it("finds the bundled semantic names by default", () => {
        expect(iconRegistry.findIcon("action.add")?.width).toBe(640);
    });
});

describe("ak-i sizing and effects", () => {
    afterEach(() =>
        cdp().send("Emulation.setEmulatedMedia", {
            features: [{ name: "prefers-reduced-motion", value: "" }],
        }),
    );

    it("leaves the SVG unsized so the host's size applies", async () => {
        iconRegistry.setCatalogs([catalog]);
        const element = await mount("square");
        element.style.setProperty("--ak-c-icon--m-xl--Width", "40px");
        element.style.setProperty("--ak-c-icon--m-xl--Height", "40px");
        element.setAttribute("size", "xl");
        await element.updateComplete;

        expect(svg(element)?.hasAttribute("width")).toBe(false);
        expect(svg(element)?.getBoundingClientRect().width).toBe(40);
    });

    it("sizes the host to an explicit width and keeps the aspect ratio", async () => {
        iconRegistry.setCatalogs([catalog]);
        const element = await mount("wide");
        element.width = "48";
        await element.updateComplete;

        expect(svg(element)?.getAttribute("height")).toBe("24");
        expect(element.getBoundingClientRect().width).toBe(48);
    });

    it("colors the icon by variant", async () => {
        iconRegistry.setCatalogs([catalog]);
        const element = await mount("square");
        element.style.setProperty("--ak-c-icon--m-danger--Color", "rgb(255, 0, 0)");
        element.setAttribute("variant", "danger");
        await element.updateComplete;

        expect(element.getAttribute("variant")).toBe("danger");
        expect(getComputedStyle(element).color).toBe("rgb(255, 0, 0)");
    });

    const animationName = (element: Icon) =>
        getComputedStyle(element.renderRoot.querySelector("[part=icon]")!).animationName;

    it("runs an effect, and stops all but spin under reduced motion", async () => {
        iconRegistry.setCatalogs([catalog]);
        const beat = await mount("square");
        beat.setAttribute("effect", "beat");
        const spin = await mount("square");
        spin.setAttribute("effect", "spin");
        await Promise.all([beat.updateComplete, spin.updateComplete]);

        expect(animationName(beat)).toBe("ak-beat");

        await cdp().send("Emulation.setEmulatedMedia", {
            features: [{ name: "prefers-reduced-motion", value: "reduce" }],
        });

        expect(animationName(beat)).toBe("none");
        expect(animationName(spin)).toBe("ak-spin");
    });
});

describe("ak-i accessibility", () => {
    afterEach(() => {
        vi.restoreAllMocks();
    });

    // The element keeps its ElementInternals private; capture them as they're attached.
    async function mountWithInternals() {
        const attach = vi.spyOn(HTMLElement.prototype, "attachInternals");
        const element = await mount("action.add");
        const internals = attach.mock.results.at(-1)?.value as ElementInternals;

        return { element, internals };
    }

    it("hides an unlabeled icon from assistive technology", async () => {
        const { internals } = await mountWithInternals();

        expect(internals.role).toBeNull();
        expect(internals.ariaHidden).toBe("true");
    });

    it("exposes a labeled icon as a named image, and hides it again when the label goes", async () => {
        const { element, internals } = await mountWithInternals();

        element.label = "Add";
        await element.updateComplete;

        expect(internals.role).toBe("img");
        expect(internals.ariaLabel).toBe("Add");
        expect(internals.ariaHidden).toBeNull();

        element.label = null;
        await element.updateComplete;

        expect(internals.role).toBeNull();
        expect(internals.ariaHidden).toBe("true");
    });
});

describe("ak-i render modes", () => {
    const part = (element: Icon) => element.renderRoot.querySelector("[part=icon]");

    const plain: IconifyIcon = { body: '<path fill="currentColor" d="M0 0h16v16H0z"/>' };

    const animatedInk: IconifyIcon = {
        body: '<path fill="currentColor" d="M0 0h16v16H0z"><animate attributeName="opacity" values="0;1" dur="1s"/></path>',
    };

    const animatedPaint: IconifyIcon = {
        body: '<path fill="red" d="M0 0h16v16H0z"><set attributeName="fill" to="blue"/></path>',
    };

    it("draws inline SVG by default", async () => {
        expect(part(await mount(plain))?.tagName).toBe("svg");
    });

    it("moves content the sanitizer would strip into a CSS image", async () => {
        expect(part(await mount(animatedInk))?.className).toBe("mask");
        expect(part(await mount(animatedPaint))?.className).toBe("bg");
    });

    it("honors a forced mode, and picks the image mode from the body for `style`", async () => {
        const forced = await mount(plain);
        forced.mode = "bg";
        await forced.updateComplete;

        const styled = await mount(plain);
        styled.mode = "style";
        await styled.updateComplete;

        expect(part(forced)?.className).toBe("bg");
        expect(part(styled)?.className).toBe("mask");
    });
});
