import "#elements/ak-treeview";
import { EVENT_REFRESH } from "#common/constants";

import { akTreeView, type TreeView, type TreeViewProps } from "#elements/ak-treeview";

import { afterEach, describe, expect, it } from "vitest";

import { render } from "lit";

const paths = ["users", "users/admins", "users/staff", "users/staff/web", "services"];

async function settle(tree: TreeView) {
    await tree.updateComplete;

    // Nodes render one level per update; let every level and the firstUpdated reopenings land.
    for (let i = 0; i < 6; i++) {
        await Promise.all(
            Array.from(
                tree.shadowRoot!.querySelectorAll("ak-treeview-node"),
                (n) => n.updateComplete,
            ),
        );
    }
}

async function mount(options: TreeViewProps = {}): Promise<TreeView> {
    const host = document.createElement("div");
    document.body.append(host);
    render(akTreeView({ label: "Paths", items: paths, ...options }), host);

    const tree = host.querySelector("ak-treeview")!;
    await settle(tree);

    return tree;
}

const item = (tree: TreeView, label: string) =>
    tree.shadowRoot!.querySelector<HTMLLIElement>(`[part="list-item"][aria-label="${label}"]`)!;

const childList = (li: HTMLLIElement) =>
    li.querySelector<HTMLUListElement>(':scope > [part="list"]')!;

afterEach(() => {
    document.body.innerHTML = "";
    window.history.replaceState(null, "", window.location.pathname);
});

describe("ak-treeview", () => {
    it("builds a labelled tree from the paths, with the root open", async () => {
        const tree = await mount();
        const list = tree.shadowRoot!.querySelector('[role="tree"]')!;

        expect(list.getAttribute("aria-label")).toBe("Paths");
        expect(item(tree, "users")).not.toBeNull();
        expect(item(tree, "services")).not.toBeNull();
        expect(childList(item(tree, "Root")).hidden).toBe(false);
    });

    it("records each node's depth for indentation", async () => {
        const tree = await mount();

        const depth = (label: string) =>
            item(tree, label).style.getPropertyValue("--ak-c-tree-view__node--depth");

        expect(depth("Root")).toBe("0");
        expect(depth("users")).toBe("1");
        expect(depth("staff")).toBe("2");
        expect(depth("web")).toBe("3");
    });

    it("marks only branches as expandable, and toggles them", async () => {
        const tree = await mount();
        const users = item(tree, "users");

        expect(item(tree, "services").hasAttribute("aria-expanded")).toBe(false);
        expect(users.getAttribute("aria-expanded")).toBe("false");
        expect(childList(users).hidden).toBe(true);

        users.querySelector<HTMLButtonElement>('[part="node-toggle"]')!.click();
        await settle(tree);

        expect(users.getAttribute("aria-expanded")).toBe("true");
        expect(childList(users).hidden).toBe(false);
    });

    it("opens the way to, and selects, the default active path", async () => {
        const tree = await mount({ defaultActivePath: "users/staff/web" });

        expect(item(tree, "users").getAttribute("aria-expanded")).toBe("true");
        expect(item(tree, "staff").getAttribute("aria-expanded")).toBe("true");
        expect(item(tree, "web").getAttribute("aria-selected")).toBe("true");
        expect(item(tree, "users").getAttribute("aria-selected")).toBe("false");
    });

    it("selects a node on click and announces its path", async () => {
        const tree = await mount();
        const events: string[] = [];
        tree.addEventListener(EVENT_REFRESH, (ev) => events.push((ev as CustomEvent).detail.path));

        item(tree, "services").querySelector<HTMLButtonElement>('[part="node-text"]')!.click();
        await settle(tree);

        // The label button and the node row both handle the click, so the event fires twice.
        expect(new Set(events)).toEqual(new Set(["services"]));
        expect(item(tree, "services").getAttribute("aria-selected")).toBe("true");
        expect(new URLSearchParams(window.location.search).get("path")).toBe("services");
    });
});
