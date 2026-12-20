import "#elements/ak-breadcrumbs";
import { akBreadcrumbs, type BreadcrumbItem, type Breadcrumbs } from "#elements/ak-breadcrumbs";

import { afterEach, describe, expect, it } from "vitest";

import { html, render, TemplateResult } from "lit";

async function mount(template: TemplateResult): Promise<Breadcrumbs> {
    const host = document.createElement("div");
    document.body.append(host);
    render(template, host);

    const breadcrumbs = host.querySelector("ak-breadcrumbs")!;
    await breadcrumbs.updateComplete;

    return breadcrumbs;
}

const items = (breadcrumbs: Breadcrumbs) => [
    ...breadcrumbs.shadowRoot!.querySelectorAll<HTMLLIElement>('[part="item"]'),
];

const ENTRIES: BreadcrumbItem[] = [
    { label: "Directory", path: null },
    { label: "Users", path: "#/identity/users" },
    { label: "akadmin", path: "#/identity/users/1" },
];

afterEach(() => {
    document.body.innerHTML = "";
});

describe("ak-breadcrumbs", () => {
    it.each([
        ["null", null],
        ["empty", []],
    ])("renders nothing when entries are %s", async (_, entries) => {
        const breadcrumbs = await mount(
            html`<ak-breadcrumbs .entries=${entries}></ak-breadcrumbs>`,
        );

        expect(breadcrumbs.shadowRoot!.querySelector("nav")).toBeNull();
    });

    it("renders a labelled navigation landmark with one item per entry", async () => {
        const breadcrumbs = await mount(akBreadcrumbs({ entries: ENTRIES }));
        const nav = breadcrumbs.shadowRoot!.querySelector("nav")!;

        expect(nav.getAttribute("aria-label")).toBe("Breadcrumbs");

        expect(items(breadcrumbs).map((li) => li.textContent?.trim())).toEqual([
            "Directory",
            "Users",
            "akadmin",
        ]);
    });

    it("links entries that have a path", async () => {
        const breadcrumbs = await mount(akBreadcrumbs({ entries: ENTRIES }));
        const link = items(breadcrumbs)[1].querySelector("a")!;

        expect(link.getAttribute("href")).toBe("#/identity/users");
        expect(link.getAttribute("part")).toBe("link");
    });

    it("does not link entries without a path, and does not mark them current", async () => {
        const breadcrumbs = await mount(akBreadcrumbs({ entries: ENTRIES }));
        const [group] = items(breadcrumbs);

        expect(group.querySelector("a")).toBeNull();
        expect(group.querySelector("span")!.hasAttribute("aria-current")).toBe(false);
    });

    it("never links the last entry, and marks it as the current page", async () => {
        const breadcrumbs = await mount(akBreadcrumbs({ entries: ENTRIES }));
        const last = items(breadcrumbs).at(-1)!;

        expect(last.querySelector("a")).toBeNull();
        expect(last.querySelector("span")!.getAttribute("aria-current")).toBe("page");
    });

    it("re-renders when entries change", async () => {
        const breadcrumbs = await mount(akBreadcrumbs({ entries: ENTRIES }));
        breadcrumbs.entries = [{ label: "Overview", path: "#/" }];
        await breadcrumbs.updateComplete;

        expect(items(breadcrumbs)).toHaveLength(1);

        expect(items(breadcrumbs)[0].querySelector("span")!.getAttribute("aria-current")).toBe(
            "page",
        );
    });
});
