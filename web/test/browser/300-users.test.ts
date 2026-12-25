import { expect, test } from "#e2e";
import { randomName } from "#e2e/utils/generators";

import { IDGenerator } from "@goauthentik/core/id";
import { series } from "@goauthentik/core/promises";

import { snakeCase } from "change-case";

test.describe("Users", () => {
    const usernames = new Map<string, string>();
    const displayNames = new Map<string, string>();

    //#region Lifecycle

    test.beforeEach("Prepare user", async ({ session }, { testId }) => {
        const seed = IDGenerator.randomID(6);
        const displayName = `${randomName(seed)} (${seed})`;

        displayNames.set(testId, displayName);
        usernames.set(testId, snakeCase(displayName));

        await test.step("Authenticate", async () => {
            await session.login({
                to: "/if/admin/identity/users",
            });
        });
    });

    test.afterEach("Verification", async ({ form }, { testId }) => {
        //#region Confirm user

        const username = usernames.get(testId)!;
        const { search } = form;

        const $user = await test.step("Find user via search", () => search(username));

        await expect($user, "User is visible").toBeVisible();

        //#endregion
    });

    //#endregion

    //#region Tests

    // TODO: The use of `force: true` is a temporary workaround for
    // buttons with slotted content, which are not considered visible by
    // Playwright. This should be removed after native dialog modals are implemented.

    test("Simple user", async ({ form, pointer, page }, testInfo) => {
        const displayName = displayNames.get(testInfo.testId)!;
        const username = usernames.get(testInfo.testId)!;

        const { fill } = form;
        const { click } = pointer;

        const dialog = page.getByRole("dialog", { name: "New User Wizard" });

        await expect(dialog, "Dialog is initially closed").toBeHidden();

        await click("New User", "button");

        await expect(dialog, "Dialog opens").toBeVisible();

        await test.step("Select user type", async () => {
            await dialog.getByRole("radio", { name: "Internal" }).click({ force: true });
        });

        await series(
            [fill, /^Username/, username, dialog],
            [fill, /^Display Name/, displayName, dialog],
            [fill, /^Email Address/, `${username}@example.com`, dialog],
            [fill, /^Path/, "users", dialog],
        );

        await dialog.getByRole("button", { name: "Create" }).click();

        await expect(dialog, "Dialog closes after creating user").toBeHidden();
    });

    test("Service user", async ({ form, pointer, page }, testInfo) => {
        const username = usernames.get(testInfo.testId)!;

        const { fill } = form;
        const { click } = pointer;

        const dialog = page.getByRole("dialog", { name: "New User Wizard" });
        const nextButton = dialog.getByTestId("wizard-navigation-next");

        await expect(dialog, "Dialog is initially closed").toBeHidden();

        await click("New User", "button");

        await expect(dialog, "Dialog opens").toBeVisible();

        await test.step("Select user type", async () => {
            await dialog.getByRole("radio", { name: "Service Account" }).click({ force: true });
        });

        await series(
            // ---
            [fill, /^Username/, username, dialog],
        );

        await nextButton.click();

        await expect(dialog, "Credentials page is visible").toBeVisible();

        await nextButton.click();

        await expect(dialog, "Dialog closes after creating service account").toBeHidden();

        const userPathsTree = page.getByRole("tree", { name: "User paths" });
        await expect(userPathsTree, "User paths tree is visible").toBeVisible();

        await userPathsTree
            .getByRole("button", { name: `Select "goauthentik.io"`, exact: true })
            .click();
    });

    //#endregion
});

test.describe("Impersonation", () => {
    const usernames = new Map<string, string>();
    const displayNames = new Map<string, string>();

    test.beforeEach("Prepare user", async ({ session }, { testId }) => {
        const seed = IDGenerator.randomID(6);
        const displayName = `${randomName(seed)} (${seed})`;

        displayNames.set(testId, displayName);
        usernames.set(testId, snakeCase(displayName));

        await test.step("Authenticate", async () => {
            await session.login({
                to: "/if/admin/identity/users",
            });
        });
    });

    test("Impersonate user", async ({ form, pointer, page, navigator }, testInfo) => {
        const displayName = displayNames.get(testInfo.testId)!;
        const username = usernames.get(testInfo.testId)!;

        const { fill, search } = form;
        const { click } = pointer;

        const createDialog = page.getByRole("dialog", { name: "New User Wizard" });
        const impersonateDialog = page.getByRole("dialog", { name: "Impersonate User" });

        await test.step("Create user", async () => {
            await click("New User", "button");

            await expect(createDialog, "Create dialog opens").toBeVisible();

            await test.step("Select user type", async () => {
                await createDialog.getByRole("radio", { name: "Internal" }).click({ force: true });
            });

            await series(
                [fill, /^Username/, username, createDialog],
                [fill, /^Display Name/, displayName, createDialog],
                [fill, /^Email Address/, `${username}@example.com`, createDialog],
                [fill, /^Path/, "users", createDialog],
            );

            await createDialog.getByRole("button", { name: "Create" }).click();

            await createDialog.waitFor({ state: "hidden" });
            await expect(createDialog, "Create dialog closes").toBeHidden();
        });

        await test.step("Open impersonate dialog", async () => {
            const $user = await search(username);

            await expect($user, "User is visible").toBeVisible();

            const impersonateButton = $user.getByRole("button", { name: "Impersonate" });
            await expect(impersonateButton, "Impersonate button is visible").toBeVisible();

            await impersonateButton.click();

            await expect(impersonateDialog, "Impersonate dialog opens").toBeVisible();

            const reasonInput = impersonateDialog.getByRole("textbox", { name: /Reason/ });
            await fill(reasonInput, "Testing impersonation");

            await impersonateDialog.getByRole("button", { name: "Impersonate" }).click();

            await navigator.waitForPathname("/if/user/library");
        });

        await test.step("Confirm impersonation", async () => {
            const banner = page.getByRole("banner", { name: "Main" });

            await expect(
                banner,
                "User library banner is visible after impersonation",
            ).toBeVisible();

            const stopImpersonationButton = banner.getByRole("button", {
                name: "Stop impersonation",
            });

            await expect(
                stopImpersonationButton,
                "Stop impersonation button is visible",
            ).toBeVisible();
        });
    });
});

test.describe("User bulk actions", () => {
    const usernames = new Map<string, string>();
    const displayNames = new Map<string, string>();

    test.beforeEach("Prepare user", async ({ session }, { testId }) => {
        const seed = IDGenerator.randomID(6);
        const displayName = `${randomName(seed)} (${seed})`;

        displayNames.set(testId, displayName);
        usernames.set(testId, snakeCase(displayName));

        await test.step("Authenticate", async () => {
            await session.login({
                to: "/if/admin/identity/users",
            });
        });
    });

    test("Revoke sessions and bulk delete a user", async ({ form, pointer, page }, testInfo) => {
        const displayName = displayNames.get(testInfo.testId)!;
        const username = usernames.get(testInfo.testId)!;

        const { fill, search } = form;
        const { click } = pointer;

        await test.step("Create user", async () => {
            const createDialog = page.getByRole("dialog", { name: "New User Wizard" });

            await click("New User", "button");
            await expect(createDialog, "Create dialog opens").toBeVisible();

            await createDialog.getByRole("radio", { name: "Internal" }).click({ force: true });

            await series(
                [fill, /^Username/, username, createDialog],
                [fill, /^Display Name/, displayName, createDialog],
                [fill, /^Email Address/, `${username}@example.com`, createDialog],
                [fill, /^Path/, "users", createDialog],
            );

            await createDialog.getByRole("button", { name: "Create" }).click();
            await expect(createDialog, "Create dialog closes").toBeHidden();
        });

        await test.step("Revoke user sessions via bulk modal", async () => {
            const $user = await search(username);

            await expect($user, "Created user is visible in table").toBeVisible();

            await $user.getByRole("checkbox").check();

            const revokeDialog = page.getByRole("dialog", { name: "Revoke Sessions" });

            await page.getByRole("button", { name: "Revoke Sessions", exact: true }).click();
            await expect(revokeDialog, "Revoke sessions dialog opens").toBeVisible();

            await expect(
                revokeDialog.getByText(username),
                "Selected user is listed in revoke sessions dialog",
            ).toBeVisible();

            await revokeDialog.getByRole("button", { name: "Revoke Sessions" }).click();
            await expect(revokeDialog, "Revoke sessions dialog closes").toBeHidden();

            await expect(
                page.getByText(/Successfully revoked \d+ sessions? for 1 user\./),
                "Session revocation success notification is shown",
            ).toBeVisible();
        });

        await test.step("Delete user via bulk delete modal", async () => {
            await expect(
                page.getByRole("button", { name: "Revoke Sessions", exact: true }),
                "Previous selection clears after refresh",
            ).toBeDisabled();

            const $user = await search(username);

            await expect($user, "User is still visible before deletion").toBeVisible();

            await $user.getByRole("checkbox").check();

            const deleteDialog = page.getByRole("dialog", { name: "Delete 1 User" });

            await page.getByRole("button", { name: "Delete", exact: true }).click();
            await expect(deleteDialog, "Bulk delete dialog opens").toBeVisible();

            await expect(
                deleteDialog.getByText(username),
                "Selected user is listed in bulk delete dialog",
            ).toBeVisible();

            await deleteDialog.getByRole("button", { name: "Delete" }).click();
            await expect(deleteDialog, "Bulk delete dialog closes").toBeHidden();

            await expect(
                page.getByText("Successfully deleted 1 User."),
                "Bulk deletion success notification is shown",
            ).toBeVisible();

            await expect($user, "Deleted user is removed from table").toBeHidden();
        });
    });
});
