import { expect, test } from "#e2e";

import { IDGenerator } from "@goauthentik/core/id";
import { series } from "@goauthentik/core/promises";

test.describe("User tokens", () => {
    const tokenIdentifiers = new Map<string, string>();

    test.beforeEach("Prepare token identifier", async ({ session }, { testId }) => {
        const seed = IDGenerator.randomID(6).toLowerCase();

        tokenIdentifiers.set(testId, `e2e-token-${seed}`);

        await test.step("Authenticate", async () => {
            await session.login({
                to: "/if/user/settings",
            });
        });
    });

    test("Create, edit, and delete a user API token", async ({ form, page }, testInfo) => {
        const identifier = tokenIdentifiers.get(testInfo.testId)!;
        const { fill } = form;

        await test.step("Open credentials tab", async () => {
            await page.getByRole("tab", { name: "Credentials" }).click();

            const credentialsPanel = page.getByRole("tabpanel", { name: "Credentials" });

            await expect(credentialsPanel, "Credentials tab panel is visible").toBeVisible();
        });

        const credentialsPanel = page.getByRole("tabpanel", { name: "Credentials" });

        await test.step("Create a new API token", async () => {
            const createDialog = page.getByRole("dialog", { name: "New Token" });

            await credentialsPanel.getByRole("button", { name: "New Token", exact: true }).click();
            await expect(createDialog, "New Token dialog opens").toBeVisible();

            await series(
                [fill, /^Identifier/, identifier, createDialog],
                [fill, /^Description/, "Initial token description", createDialog],
            );

            await createDialog.getByRole("button", { name: "Create Token" }).click();
            await expect(createDialog, "New Token dialog closes").toBeHidden();

            await expect(
                credentialsPanel.getByRole("row", { name: identifier }),
                "Created token appears in user tokens table",
            ).toBeVisible();
        });

        await test.step("Edit the API token", async () => {
            const row = credentialsPanel.getByRole("row", { name: identifier });
            const editDialog = page.getByRole("dialog", { name: "Update Token" });

            await row.getByRole("button", { name: "Edit token", exact: true }).click();
            await expect(editDialog, "Update Token dialog opens").toBeVisible();

            await fill(/^Description/, "Updated token description", editDialog);
            await editDialog.getByRole("button", { name: "Save Changes" }).click();
            await expect(editDialog, "Update Token dialog closes").toBeHidden();

            await row.getByRole("button", { name: "Edit token", exact: true }).click();
            await expect(editDialog, "Update Token dialog reopens").toBeVisible();

            await expect(
                editDialog.getByRole("textbox", { name: /^Description/ }),
                "Updated token description persists",
            ).toHaveValue("Updated token description");

            await editDialog.getByRole("button", { name: "Close dialog" }).click();
            await expect(editDialog, "Update Token dialog closes on dismiss").toBeHidden();
        });

        await test.step("Delete the API token via bulk delete modal", async () => {
            const row = credentialsPanel.getByRole("row", { name: identifier });
            const deleteDialog = page.getByRole("dialog", { name: "Delete 1 Token" });

            await row.getByRole("checkbox").check();

            await credentialsPanel
                .getByRole("toolbar", { name: "User Tokens actions" })
                .getByRole("button", { name: "Delete", exact: true })
                .click();

            await expect(deleteDialog, "Delete token dialog opens").toBeVisible();

            await deleteDialog.getByRole("button", { name: "Delete" }).click();
            await expect(deleteDialog, "Delete token dialog closes").toBeHidden();

            await expect(row, "Deleted token is removed from table").toBeHidden();
        });
    });
});
