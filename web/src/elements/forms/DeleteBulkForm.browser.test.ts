import "#elements/forms/DeleteBulkForm";
import { createPaginatedResponse } from "#common/api/responses";
import { EVENT_REFRESH } from "#common/constants";

import type { BulkAction, DeleteBulkForm } from "#elements/forms/DeleteBulkForm";
import { showMessage } from "#elements/messages/MessageContainer";
import { Table, type TableColumn } from "#elements/table/Table";

import { afterEach, describe, expect, it, vi } from "vitest";

import { html } from "lit";

vi.mock("#elements/messages/MessageContainer", () => ({ showMessage: vi.fn() }));

interface Item {
    pk: number;
}

/**
 * A table that declares its object names the way list pages do, and renders the form in its
 * toolbar.
 */
class BrandTable extends Table<Item> {
    public static override verboseName = "Brand";
    public static override verboseNamePlural = "Brands";

    public static override properties = {
        items: { attribute: false },
        action: {},
        failing: { type: Boolean },
        deleteItem: { attribute: false },
    };

    declare public items: Item[];
    declare public action: BulkAction;
    declare public failing: boolean;
    declare public deleteItem?: (item: Item) => Promise<unknown>;

    protected columns: TableColumn[] = [["ID"]];

    protected apiEndpoint() {
        return Promise.resolve(createPaginatedResponse<Item>([]));
    }

    protected row(item: Item) {
        return [String(item.pk)];
    }

    protected override renderToolbarSelected() {
        return html`<ak-forms-delete-bulk
            action=${this.action}
            .objects=${this.items}
            .delete=${
                this.deleteItem ??
                (() => (this.failing ? Promise.reject(new Error("nope")) : Promise.resolve()))
            }
        ></ak-forms-delete-bulk>`;
    }
}

customElements.define("test-delete-bulk-brand-table", BrandTable);

const mounted = new Set<HTMLElement>();

async function mount(
    count: number,
    action: BulkAction = "delete",
    failing = false,
): Promise<DeleteBulkForm<Item>> {
    const table = new BrandTable();

    table.items = Array.from({ length: count }, (_, pk) => ({ pk }));
    table.action = action;
    table.failing = failing;

    document.body.appendChild(table);
    mounted.add(table);
    await table.updateComplete;

    const form = table.renderRoot.querySelector<DeleteBulkForm<Item>>("ak-forms-delete-bulk")!;

    form.open = true;
    await form.updateComplete;

    return form;
}

function text(element: Element, selector: string): string {
    return element.shadowRoot!.querySelector(selector)!.textContent!.replace(/\s+/g, " ").trim();
}

function submitButton(form: DeleteBulkForm<Item>): HTMLElement {
    return form.renderRoot.querySelector<HTMLElement>("ak-spinner-button.pf-m-danger")!;
}

async function submit(form: DeleteBulkForm<Item>): Promise<void> {
    submitButton(form).shadowRoot!.querySelector("button")!.click();

    await vi.waitFor(() => expect(showMessage).toHaveBeenCalled());
}

describe("ak-forms-delete-bulk", () => {
    afterEach(() => {
        for (const element of mounted) element.remove();
        mounted.clear();
        vi.mocked(showMessage).mockClear();
    });

    it("takes the object names from the table that renders it", async () => {
        const one = await mount(1);

        expect(text(one, "h1")).toBe("Delete 1 Brand");
        expect(text(one, "p.pf-c-title")).toBe("Are you sure you want to delete 1 Brand?");

        const many = await mount(3);

        expect(text(many, "h1")).toBe("Delete 3 Brands");
        expect(text(many, "p.pf-c-title")).toBe("Are you sure you want to delete 3 Brands?");
    });

    it("words the success toast for the action and count", async () => {
        const form = await mount(2, "remove");

        await submit(form);

        expect(showMessage).toHaveBeenCalledWith(
            expect.objectContaining({ message: "Successfully removed 2 Brands." }),
        );
    });

    it("words the error toast for the action and count", async () => {
        const form = await mount(1, "delete", true);

        await submit(form);

        expect(showMessage).toHaveBeenCalledWith(
            expect.objectContaining({ message: "Failed to delete 1 Brand." }),
        );
    });

    it("retries only the failed objects after a partial failure", async () => {
        const form = await mount(3);
        const table = (form.getRootNode() as ShadowRoot).host as BrandTable;

        const deleteItem = vi.fn((item: Item) =>
            item.pk === 1 ? Promise.reject(new Error("nope")) : Promise.resolve(),
        );

        // List pages clear their selection when they refresh.
        const onRefresh = vi.fn(() => {
            table.items = [];
        });

        table.deleteItem = deleteItem;
        table.addEventListener(EVENT_REFRESH, onRefresh);
        await table.updateComplete;

        await submit(form);
        await vi.waitFor(() => expect(showMessage).toHaveBeenCalledTimes(2));
        await table.updateComplete;
        await form.updateComplete;

        expect(showMessage).toHaveBeenCalledWith(
            expect.objectContaining({ message: "Successfully deleted 2 Brands." }),
        );

        expect(showMessage).toHaveBeenCalledWith(
            expect.objectContaining({
                message: "Failed to delete 1 Brand.",
                description: "nope",
            }),
        );

        expect(onRefresh).toHaveBeenCalledOnce();
        expect(form.open).toBe(true);
        expect(text(form, "h1")).toBe("Delete 1 Brand");

        deleteItem.mockClear();
        deleteItem.mockResolvedValue(undefined);
        vi.mocked(showMessage).mockClear();

        // The button ignores clicks until it resets after the first attempt.
        await vi.waitFor(
            () =>
                expect(
                    submitButton(form).shadowRoot!.querySelector("button")!.classList,
                ).not.toContain("working"),
            { timeout: 5000 },
        );

        await submit(form);

        expect(deleteItem.mock.calls).toEqual([[{ pk: 1 }]]);

        expect(showMessage).toHaveBeenCalledExactlyOnceWith(
            expect.objectContaining({ message: "Successfully deleted 1 Brand." }),
        );

        await vi.waitFor(() => expect(form.open).toBe(false));
    });

    it("does not refresh when every object fails", async () => {
        const form = await mount(2, "delete", true);
        const onRefresh = vi.fn();

        form.addEventListener(EVENT_REFRESH, onRefresh);
        await submit(form);

        expect(showMessage).toHaveBeenCalledExactlyOnceWith(
            expect.objectContaining({ message: "Failed to delete 2 Brands." }),
        );

        expect(onRefresh).not.toHaveBeenCalled();
        expect(form.open).toBe(true);
    });

    it("forgets failed objects when the dialog is reopened", async () => {
        const form = await mount(3);
        const table = (form.getRootNode() as ShadowRoot).host as BrandTable;

        table.deleteItem = (item) =>
            item.pk === 1 ? Promise.reject(new Error("nope")) : Promise.resolve();

        await table.updateComplete;
        await submit(form);
        await vi.waitFor(() => expect(text(form, "h1")).toBe("Delete 1 Brand"));

        form.open = false;
        await form.updateComplete;
        table.items = [{ pk: 7 }, { pk: 8 }];
        await table.updateComplete;
        form.open = true;
        await form.updateComplete;

        expect(text(form, "h1")).toBe("Delete 2 Brands");
    });

    it("labels the cancel button with the heading, not a bare Cancel", async () => {
        const form = await mount(2, "cancel");

        expect(text(form, "h1")).toBe("Cancel 2 Brands");
        expect(submitButton(form).textContent!.trim()).toBe("Cancel 2 Brands");
    });

    it("prefers explicit names and a custom prompt over the table's", async () => {
        const form = await mount(2, "remove");

        form.verboseName = "Group";
        form.verboseNamePlural = "Groups";
        form.actionSubtext = "Remove the user from these groups?";
        await form.updateComplete;

        expect(text(form, "h1")).toBe("Remove 2 Groups");
        expect(text(form, "p.pf-c-title")).toBe("Remove the user from these groups?");
    });
});
