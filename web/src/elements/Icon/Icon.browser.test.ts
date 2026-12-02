import "#elements/ak-icon";
import type { AkIcon } from "#elements/ak-icon";
import { aliasProvider } from "#elements/Icon/lib/aliases";
import {
    catalogProvider,
    catalogURLProvider,
    registerIconCatalogs,
} from "#elements/Icon/lib/catalog";
import { registerIconProvider } from "#elements/Icon/lib/provider";

import type { IconifyJSON } from "@iconify/types";
import { afterEach, describe, expect, it, vi } from "vitest";

import { html, render, type TemplateResult } from "lit";

const catalog: IconifyJSON = {
    prefix: "test",
    width: 24,
    height: 24,
    icons: {
        "square": { body: '<path fill="currentColor" d="M0 0h24v24H0z"/>' },
        "wide": { body: '<path fill="#f00" d="M0 0h48v24H0z"/>', width: 48 },
        "spinner": {
            body: '<path fill="currentColor" d="M0 0h24v24H0z"><animateTransform attributeName="transform" type="rotate" dur="1s" values="0 12 12;360 12 12" repeatCount="indefinite"/></path>',
        },
        "colored-spinner": {
            body: '<path fill="#f00" d="M0 0h24v24H0z"><animate attributeName="opacity" dur="1s" values="0;1"/></path>',
        },
        "hostile": {
            body: '<path d="M0 0h24v24H0z" onclick="alert(1)"/><script>alert(1)</script><foreignObject><div>x</div></foreignObject>',
        },
    },
    aliases: {
        box: { parent: "square" },
    },
};

registerIconProvider("test", catalogProvider(catalog));

const mounted = new Set<HTMLElement>();

function attach(template: TemplateResult): AkIcon {
    const container = document.body.appendChild(document.createElement("div"));
    mounted.add(container);
    render(template, container);

    return container.querySelector("ak-icon")!;
}

async function mountTemplate(template: TemplateResult): Promise<AkIcon> {
    const element = attach(template);
    await element.updateComplete;

    return element;
}

const mount = (icon: string) => mountTemplate(html`<ak-icon icon=${icon}></ak-icon>`);

const svg = (element: AkIcon) => element.renderRoot.querySelector("svg");

const span = (element: AkIcon) => element.renderRoot.querySelector<HTMLSpanElement>("span");

afterEach(() => {
    mounted.forEach((container) => container.remove());
    mounted.clear();
    vi.restoreAllMocks();
});

describe("ak-icon: rendering", () => {
    it("renders a catalog icon as a 1em inline SVG", async () => {
        const element = await mount("test:square");
        const node = svg(element)!;

        expect(element.status).toBe("rendered");
        expect(node.getAttribute("part")).toBe("icon");
        expect(node.getAttribute("viewBox")).toBe("0 0 24 24");
        expect(node.getAttribute("width")).toBe("1em");
        expect(node.getAttribute("height")).toBe("1em");
    });

    it("resolves aliases and the prefix-name shorthand", async () => {
        expect(svg(await mount("test:box"))).not.toBeNull();
        expect(svg(await mount("test-box"))).not.toBeNull();
    });

    it("keeps the icon's aspect ratio", async () => {
        const node = svg(await mount("test:wide"))!;

        expect(node.getAttribute("width")).toBe("2em");
        expect(node.getAttribute("height")).toBe("1em");
    });

    it("applies size, rotation, and flips", async () => {
        const element = await mountTemplate(
            html`<ak-icon
                icon="test:square"
                width="32"
                rotate="90deg"
                flip="horizontal"
            ></ak-icon>`,
        );

        const node = svg(element)!;

        expect(node.getAttribute("width")).toBe("32");
        expect(node.getAttribute("height")).toBe("32");
        expect(node.innerHTML).toContain("rotate(90 12 12)");
        expect(node.innerHTML).toContain("scale(-1 1)");
    });

    it("renders a single icon passed as data, without a provider", async () => {
        const element = await mountTemplate(
            html`<ak-icon
                .icon=${{ body: '<circle cx="5" cy="5" r="5"/>', width: 10, height: 10 }}
            ></ak-icon>`,
        );

        expect(svg(element)?.getAttribute("viewBox")).toBe("0 0 10 10");
    });

    it("updates when the icon changes", async () => {
        const element = await mount("test:square");
        element.icon = "test:wide";
        await element.updateComplete;

        expect(svg(element)?.getAttribute("width")).toBe("2em");
    });

    it("renders nothing for an icon missing from its catalog", async () => {
        const element = await mount("test:missing");

        expect(element.status).toBe("failed");
        expect(element.renderRoot.querySelector('[part="icon"]')).toBeNull();
    });
});

describe("ak-icon: render modes", () => {
    it("draws animated single-colour icons as a mask", async () => {
        const node = span(await mount("test:spinner"))!;

        expect(node.className).toBe("mask");
        expect(node.style.getPropertyValue("--svg")).toMatch(/^url\("data:image\/svg\+xml,/);
    });

    it("draws animated multi-colour icons as a background", async () => {
        expect(span(await mount("test:colored-spinner"))?.className).toBe("bg");
    });

    it("lets mode force a choice", async () => {
        const element = await mountTemplate(
            html`<ak-icon icon="test:wide" mode="mask" width="10"></ak-icon>`,
        );

        const node = span(element)!;

        expect(node.className).toBe("mask");
        expect(node.style.width).toBe("10px");
    });

    it("picks mask or background for mode=style", async () => {
        const square = await mountTemplate(
            html`<ak-icon icon="test:square" mode="style"></ak-icon>`,
        );

        const wide = await mountTemplate(html`<ak-icon icon="test:wide" mode="style"></ak-icon>`);

        expect(span(square)?.className).toBe("mask");
        expect(span(wide)?.className).toBe("bg");
    });
});

describe("ak-icon: security", () => {
    it("sanitizes inline SVG", async () => {
        const node = svg(await mount("test:hostile"))!;

        expect(node.querySelector("path")).not.toBeNull();
        expect(node.querySelector("script")).toBeNull();
        expect(node.querySelector("foreignObject")).toBeNull();
        expect(node.querySelector("[onclick]")).toBeNull();
    });

    it("throws when no provider is registered for the prefix", async () => {
        const element = attach(html`<ak-icon icon="unregistered:home"></ak-icon>`);

        await expect(element.updateComplete).rejects.toThrow(/no icon provider/);
    });

    it("throws for a name without a prefix", async () => {
        const element = attach(html`<ak-icon icon="home"></ak-icon>`);

        await expect(element.updateComplete).rejects.toThrow(TypeError);
    });

    it("rejects Iconify's API provider syntax", async () => {
        const element = attach(html`<ak-icon icon="@iconify:test:square"></ak-icon>`);

        await expect(element.updateComplete).rejects.toThrow(TypeError);
    });
});

describe("ak-icon: semantic aliases", () => {
    registerIconProvider(
        "sem",
        aliasProvider({
            copy: { parent: "test:square" },
            back: { parent: "test:wide", hFlip: true },
            duplicate: { parent: "sem:copy" },
            loop: { parent: "sem:loop" },
            elsewhere: { parent: "unregistered:square" },
            gone: { parent: "test:missing" },
        }),
    );

    it("resolves a name to an icon in another catalog", async () => {
        expect(svg(await mount("sem:copy"))?.getAttribute("viewBox")).toBe("0 0 24 24");
    });

    it("applies the alias's transformations", async () => {
        const node = svg(await mount("sem:back"))!;

        expect(node.getAttribute("width")).toBe("2em");
        expect(node.innerHTML).toContain("scale(-1 1)");
    });

    it("follows aliases of aliases", async () => {
        expect(svg(await mount("sem:duplicate"))).not.toBeNull();
    });

    it("fails a name whose icon is missing from its catalog", async () => {
        expect((await mount("sem:gone")).status).toBe("failed");
    });

    it("throws for a name outside the vocabulary", async () => {
        const element = attach(html`<ak-icon icon="sem:nonexistent"></ak-icon>`);

        await expect(element.updateComplete).rejects.toThrow(/not in the icon vocabulary/);
    });

    it("throws for a name inherited from Object.prototype", async () => {
        const element = attach(html`<ak-icon icon="sem:constructor"></ak-icon>`);

        await expect(element.updateComplete).rejects.toThrow(/not in the icon vocabulary/);
    });

    it("throws for an alias that leads back to itself", async () => {
        const element = attach(html`<ak-icon icon="sem:loop"></ak-icon>`);

        await expect(element.updateComplete).rejects.toThrow(/leads back to itself/);
    });

    it("throws for an alias into an unregistered prefix", async () => {
        const element = attach(html`<ak-icon icon="sem:elsewhere"></ak-icon>`);

        await expect(element.updateComplete).rejects.toThrow(/no icon provider/);
    });
});

describe("ak-icon: catalogs fetched from a URL", () => {
    const asDataURL = (value: unknown) =>
        `data:application/json,${encodeURIComponent(JSON.stringify(value))}`;

    it("fetches the catalog once for every icon in it", async () => {
        const fetchSpy = vi.spyOn(globalThis, "fetch");

        registerIconProvider(
            "remote",
            catalogURLProvider(asDataURL({ ...catalog, prefix: "remote" })),
        );

        const square = attach(html`<ak-icon icon="remote:square"></ak-icon>`);
        const wide = attach(html`<ak-icon icon="remote:wide"></ak-icon>`);

        expect(square.status).toBe("loading");

        await vi.waitFor(() => expect(svg(square) && svg(wide)).toBeTruthy());
        expect(fetchSpy).toHaveBeenCalledTimes(1);
    });

    it("fails icons from a document that is not a catalog", async () => {
        vi.spyOn(console, "warn").mockImplementation(() => {});
        registerIconProvider("broken", catalogURLProvider(asDataURL({ nope: true })));

        const element = attach(html`<ak-icon icon="broken:square"></ak-icon>`);

        await vi.waitFor(() => expect(element.status).toBe("failed"));
    });

    it("registers brand catalogs, keeping a provider whose URL is unchanged", async () => {
        const fetchSpy = vi.spyOn(globalThis, "fetch");
        const url = asDataURL({ ...catalog, prefix: "brand" });

        registerIconCatalogs({ brand: url });

        const first = attach(html`<ak-icon icon="brand:square"></ak-icon>`);

        await vi.waitFor(() => expect(first.status).toBe("rendered"));

        registerIconCatalogs({ brand: url });

        const second = attach(html`<ak-icon icon="brand:wide"></ak-icon>`);

        await vi.waitFor(() => expect(second.status).toBe("rendered"));
        expect(fetchSpy).toHaveBeenCalledTimes(1);

        registerIconCatalogs({ brand: asDataURL({ ...catalog, prefix: "brand", icons: {} }) });

        const third = attach(html`<ak-icon icon="brand:square"></ak-icon>`);

        await vi.waitFor(() => expect(third.status).toBe("failed"));
        expect(fetchSpy).toHaveBeenCalledTimes(2);
    });
});

describe("ak-icon: visibility", () => {
    const offscreen = (noobserver: boolean) =>
        attach(
            html`<div style="position: absolute; top: 200vh">
                <ak-icon icon="test:square" ?noobserver=${noobserver}></ak-icon>
            </div>`,
        );

    it("removes icons scrolled out of view", async () => {
        const element = offscreen(false);
        await element.updateComplete;

        await vi.waitFor(() => expect(svg(element)).toBeNull());
        expect(element.status).toBe("rendered");
    });

    it("keeps them with noobserver", async () => {
        const element = offscreen(true);
        await element.updateComplete;
        await new Promise((resolve) => requestAnimationFrame(resolve));
        await element.updateComplete;

        expect(svg(element)).not.toBeNull();
    });
});
