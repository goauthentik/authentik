import "#elements/dialogs/ak-table-select-modal";
import { createPaginatedResponse } from "#common/api/responses";
import { PFSize } from "#common/enums";

import { DialogInit, modalInvoker, TableSelectModal } from "#elements/dialogs";
import { PaginatedResponse, Table, type TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { afterEach, describe, expect, it, vi } from "vitest";
import { page } from "vitest/browser";

import { html, LitElement, render } from "lit";

interface DemoItem {
    pk: number;
    name: string;
}

class DemoSelectableTable extends Table<DemoItem> {
    public items: DemoItem[] = [];

    protected override columns: TableColumn[] = [["Name"]];

    public constructor() {
        super();
        this.checkbox = true;
    }

    protected override apiEndpoint(): Promise<PaginatedResponse<DemoItem>> {
        return Promise.resolve(createPaginatedResponse(this.items));
    }

    protected override rowLabel(item: DemoItem): string {
        return item.name;
    }

    protected override row(item: DemoItem): SlottedTemplateResult[] {
        return [item.name];
    }
}

customElements.define("test-table-select-demo-table", DemoSelectableTable);

class TestInterfaceRoot extends LitElement {
    protected override createRenderRoot(): HTMLElement {
        return this;
    }
}

customElements.define("test-table-select-interface-root", TestInterfaceRoot);

const containers: HTMLElement[] = [];

afterEach(() => {
    for (const container of containers.splice(0)) container.remove();

    for (const dialog of document.querySelectorAll("dialog.ak-c-dialog")) {
        dialog.remove();
    }
});

function mountTrigger(
    onConfirm: (items: DemoItem[]) => void | Promise<void>,
    items: DemoItem[],
    options?: {
        renderTable?: () => SlottedTemplateResult;
        dialogOptions?: DialogInit;
    },
): HTMLButtonElement {
    const container = document.createElement("test-table-select-interface-root");
    container.id = "interface-root";
    containers.push(container);
    document.body.append(container);

    const renderTable =
        options?.renderTable ??
        (() => html`<test-table-select-demo-table .items=${items}></test-table-select-demo-table>`);

    render(
        html`<button
            type="button"
            aria-haspopup="dialog"
            ${modalInvoker(
                TableSelectModal,
                {
                    headline: "Select demo items",
                    help: "Pick one or more items.",
                    renderTable,
                    onConfirm,
                },
                options?.dialogOptions,
            )}
        >
            Open selector
        </button>`,
        container,
    );

    return container.querySelector("button")!;
}

describe("ak-table-select-modal", () => {
    it("opens via modalInvoker without double-wrapping ak-modal and returns selected items", async () => {
        const onConfirm = vi.fn();

        const items: DemoItem[] = [
            { pk: 1, name: "Alpha" },
            { pk: 2, name: "Beta" },
        ];

        const trigger = mountTrigger(onConfirm, items);

        trigger.click();

        const dialog = page.getByRole("dialog", { name: "Select demo items" });

        await expect.element(dialog).toBeVisible();

        expect(
            document.querySelectorAll("dialog.ak-c-dialog > ak-table-select-modal"),
        ).toHaveLength(1);

        expect(document.querySelectorAll("dialog.ak-c-dialog > ak-modal")).toHaveLength(0);

        await page.getByRole("checkbox", { name: 'Select "Beta" row' }).click();
        await page.getByRole("button", { name: "Confirm" }).click();

        await expect.poll(() => onConfirm.mock.calls).toEqual([[[items[1]]]]);
    });

    it("does not invoke onConfirm when cancelled", async () => {
        const onConfirm = vi.fn();
        const trigger = mountTrigger(onConfirm, [{ pk: 1, name: "Alpha" }]);

        trigger.click();

        await expect.element(page.getByRole("dialog", { name: "Select demo items" })).toBeVisible();
        await page.getByRole("button", { name: "Cancel" }).click();

        expect(onConfirm).not.toHaveBeenCalled();
    });

    it("surfaces onConfirm failures, preserves table selections across re-renders, and allows retry", async () => {
        const onConfirm = vi
            .fn<(items: DemoItem[]) => Promise<void>>()
            .mockRejectedValueOnce(new Error("Network failure"))
            .mockResolvedValueOnce(undefined);

        const items: DemoItem[] = [
            { pk: 1, name: "Alpha" },
            { pk: 2, name: "Beta" },
        ];

        const renderTable = vi.fn(
            () =>
                html`<test-table-select-demo-table
                    .items=${items}
                    .selectedMap=${new Map<number, DemoItem>()}
                ></test-table-select-demo-table>`,
        );

        const trigger = mountTrigger(onConfirm, items, { renderTable });

        trigger.click();

        const dialog = page.getByRole("dialog", { name: "Select demo items" });

        await expect.element(dialog).toBeVisible();

        await page.getByRole("checkbox", { name: 'Select "Beta" row' }).click();
        await page.getByRole("button", { name: "Confirm" }).click();

        await expect.element(page.getByText("Network failure")).toBeVisible();
        await expect.element(dialog).toBeVisible();
        expect(renderTable).toHaveBeenCalledTimes(1);

        await page.getByRole("button", { name: "Confirm" }).click();

        await expect.poll(() => onConfirm.mock.calls).toEqual([[[items[1]]], [[items[1]]]]);
        await expect.element(dialog).not.toBeInTheDocument();
    });

    it("forwards options.size to AKModal subclasses invoked via modalInvoker", async () => {
        const trigger = mountTrigger(vi.fn(), [{ pk: 1, name: "Alpha" }], {
            dialogOptions: { size: PFSize.Large },
        });

        trigger.click();

        const dialog = page.getByRole("dialog", { name: "Select demo items" });

        await expect.element(dialog).toBeVisible();

        const dialogElement = document.querySelector("dialog.ak-c-dialog");

        expect(dialogElement?.classList.contains(PFSize.Large)).toBe(true);
    });
});
