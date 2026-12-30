import "#elements/forms/DeleteBulkForm";
import { createPaginatedResponse } from "#common/api/responses";

import type { BulkAction, DeleteBulkForm } from "#elements/forms/DeleteBulkForm";
import { showMessage } from "#elements/messages/MessageContainer";
import { PaginatedResponse, Table, type TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { afterEach, describe, expect, it, vi } from "vitest";

import { html } from "lit";

vi.mock("#elements/messages/MessageContainer", async (importOriginal) => {
    const actual = await importOriginal<typeof import("#elements/messages/MessageContainer")>();

    return {
        ...actual,
        showMessage: vi.fn(),
        findMessageContainer: vi.fn(() => null),
    };
});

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
    };

    declare public items: Item[];
    declare public action: BulkAction;
    declare public failing: boolean;

    protected override columns: TableColumn[] = [["ID"]];

    protected override apiEndpoint(): Promise<PaginatedResponse<Item>> {
        return Promise.resolve(createPaginatedResponse<Item>([]));
    }

    protected override row(item: Item): SlottedTemplateResult[] {
        return [String(item.pk)];
    }

    protected override renderToolbarSelected(): SlottedTemplateResult {
        return html`<ak-forms-delete-bulk
            action=${this.action}
            .objects=${this.items}
            .delete=${() => (this.failing ? Promise.reject(new Error("nope")) : Promise.resolve())}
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

    const modal = Array.from(
        document.querySelectorAll<HTMLElement & { updateComplete: Promise<boolean> }>(
            "dialog.ak-c-dialog ak-modal",
        ),
    ).at(-1)!;

    await modal.updateComplete;

    return form;
}

function modalRoot(): ParentNode {
    return Array.from(document.querySelectorAll("dialog.ak-c-dialog ak-modal")).at(-1)!;
}

function text(_element: Element, selector: string): string {
    const modal = modalRoot();

    const match =
        modal.querySelector(selector) ?? (modal as HTMLElement).shadowRoot?.querySelector(selector);

    return match!.textContent!.replace(/\s+/g, " ").trim();
}

function submitButton(_form: DeleteBulkForm<Item>): HTMLButtonElement {
    return modalRoot().querySelector<HTMLButtonElement>("button.pf-m-danger")!;
}

async function submit(form: DeleteBulkForm<Item>): Promise<void> {
    submitButton(form).click();

    await vi.waitFor(() => expect(showMessage).toHaveBeenCalled());
}

describe("ak-forms-delete-bulk", () => {
    afterEach(() => {
        for (const element of mounted) element.remove();
        mounted.clear();

        for (const dialog of document.querySelectorAll("dialog.ak-c-dialog")) dialog.remove();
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

    it("words the error toast for the action and count and stays open", async () => {
        const form = await mount(1, "delete", true);

        await submit(form);

        expect(showMessage).toHaveBeenCalledTimes(1);

        expect(showMessage).toHaveBeenCalledWith(
            expect.objectContaining({
                message: "Failed to delete 1 Brand.",
                description: "nope",
            }),
        );

        expect(form.open).toBe(true);
        expect(document.querySelector("dialog.ak-c-dialog")).not.toBeNull();
    });

    it("fades out the dialog instead of immediately removing it on close", async () => {
        const form = await mount(1);
        const dialog = document.querySelector<HTMLDialogElement>("dialog.ak-c-dialog")!;

        expect(dialog.classList.contains("ak-c-dialog--m-fade-in")).toBe(true);

        form.close();

        expect(dialog.isConnected).toBe(true);
        expect(dialog.classList.contains("ak-c-dialog--m-fade-in")).toBe(false);

        dialog.dispatchEvent(new TransitionEvent("transitionend"));

        await vi.waitFor(() => {
            expect(dialog.isConnected).toBe(false);
            expect(form.open).toBe(false);
        });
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
