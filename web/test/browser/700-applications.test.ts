import { expect, test } from "#e2e";
import { randomName } from "#e2e/utils/generators";

import { IDGenerator } from "@goauthentik/core/id";
import { series } from "@goauthentik/core/promises";

test.describe("Applications", () => {
    const providerNames = new Map<string, string>();

    //#region Lifecycle

    test.beforeEach("Configure Providers", async ({ page: _page }, { testId }) => {
        const seed = IDGenerator.randomID(6);
        const providerName = `${randomName(seed)} (${seed})`;

        providerNames.set(testId, providerName);
    });

    test("Create application with existing provider", async ({
        session,
        navigator,
        form,
        pointer,
        page,
    }, testInfo) => {
        const providerName = providerNames.get(testInfo.testId)!;
        const appName = `${providerName} App`;

        const { fill, search, selectSearchValue } = form;
        const { click } = pointer;

        await test.step("Authenticate", async () => {
            await session.login({
                to: "/if/admin/core/providers",
            });
        });

        //#region Create provider

        const providerDialog = page.getByRole("dialog", { name: "New Provider Wizard" });

        await test.step("Create OAuth2 provider", async () => {
            await expect(providerDialog, "Provider dialog is initially closed").toBeHidden();

            await page
                .locator('[part="toolbar-secondary"]')
                .getByRole("button", { name: "New Provider" })
                .click();

            await expect(providerDialog, "Provider dialog opens").toBeVisible();

            await series(
                [click, "OAuth2/OpenID", "option"],
                [fill, "Provider Name", providerName],
                [
                    selectSearchValue,
                    "Authorization Flow",
                    /default-provider-authorization-explicit-consent/,
                ],
                [click, "Create"],
            );

            await expect(providerDialog, "Provider dialog closes after creation").toBeHidden();
        });

        await test.step("Verify provider creation", async () => {
            const $provider = await search(providerName);

            await expect($provider, "Provider is visible").toBeVisible();
        });

        //#endregion

        //#region Create application

        await test.step("Navigate to applications", async () => {
            await navigator.navigate("/if/admin/core/applications");
        });

        const appDialog = page.getByRole("dialog", { name: "New Application" });

        await test.step("Create application", async () => {
            await expect(appDialog, "Application dialog is initially closed").toBeHidden();

            await click("New Application options", "button");
            await click("With Existing Provider...", "menuitem");

            await expect(appDialog, "Application dialog opens").toBeVisible();

            await series(
                [fill, /^Application Name/, appName, appDialog],
                [selectSearchValue, "Provider", providerName, appDialog],
            );

            await appDialog.getByRole("button", { name: "Create Application" }).click();

            await expect(appDialog, "Application dialog closes after creation").toBeHidden();
        });

        await test.step("Verify application creation", async () => {
            const $app = await search(appName);

            await expect($app, "Application is visible in the table").toBeVisible();
        });

        //#endregion
    });

    test("Create application with new provider via wizard", async ({
        session,
        form,
        pointer,
        page,
    }, testInfo) => {
        const providerName = providerNames.get(testInfo.testId)!;
        const appName = `${providerName} App`;

        const { fill, search, selectSearchValue } = form;
        const { click } = pointer;

        await test.step("Authenticate", async () => {
            await session.login({
                to: "/if/admin/core/applications",
            });
        });

        const wizardDialog = page.getByRole("dialog", { name: "New Application Wizard" });

        await test.step("Open wizard", async () => {
            await expect(wizardDialog, "Wizard is initially closed").toBeHidden();

            await click("New Application", "button");

            await expect(wizardDialog, "Wizard opens").toBeVisible();
        });

        await test.step("Step 1: Configure Application", async () => {
            await fill(/^Application Name/, appName, wizardDialog);

            await click("Next", "button", wizardDialog);
        });

        await test.step("Step 2: Choose a Provider", async () => {
            await click("OAuth2/OpenID Provider", "option", wizardDialog);

            await click("Next", "button", wizardDialog);
        });

        await test.step("Step 3: Configure Provider", async () => {
            // Provider Name is auto-filled as "Provider for {appName}"
            const providerNameInput = wizardDialog.getByRole("textbox", {
                name: /Provider Name/,
            });

            await expect(providerNameInput, "Provider name is pre-filled").toHaveValue(
                `Provider for ${appName}`,
            );

            await series([
                selectSearchValue,
                "Authorization Flow",
                /default-provider-authorization-explicit-consent/,
                wizardDialog,
            ]);

            await click("Next", "button", wizardDialog);
        });

        await test.step("Step 4: Configure Bindings (skip)", async () => {
            await expect(
                wizardDialog.getByRole("heading", { name: /Configure Policy/ }),
                "The bindings step is showing",
            ).toBeVisible();

            await click("Next", "button", wizardDialog);
        });

        await test.step("Step 5: Review and Submit", async () => {
            await click("Create Application", "button", wizardDialog);

            await expect(
                wizardDialog.getByRole("heading", { name: "Your application has been saved" }),
            ).toBeVisible();

            await click("Finish", "button", wizardDialog);
        });

        await test.step("Verify application creation", async () => {
            await expect(wizardDialog, "Wizard closes after submission").toBeHidden();

            const $app = await search(appName);

            await expect($app, "Application is visible in the table").toBeVisible();
        });
    });

    test("Create application with a group binding via wizard", async ({
        session,
        form,
        pointer,
        page,
    }, testInfo) => {
        const providerName = providerNames.get(testInfo.testId)!;
        const appName = `${providerName} App`;

        const { fill, search, selectSearchValue } = form;
        const { click } = pointer;

        const wizardDialog = page.getByRole("dialog", { name: "New Application Wizard" });

        await test.step("Authenticate", async () => {
            await session.login({ to: "/if/admin/core/applications" });
        });

        await test.step("Configure the application and provider", async () => {
            await click("New Application", "button");
            await expect(wizardDialog, "Wizard opens").toBeVisible();

            await fill(/^Application Name/, appName, wizardDialog);
            await click("Next", "button", wizardDialog);

            await click("OAuth2/OpenID Provider", "option", wizardDialog);
            await click("Next", "button", wizardDialog);

            await selectSearchValue(
                "Authorization Flow",
                /default-provider-authorization-explicit-consent/,
                wizardDialog,
            );

            await click("Next", "button", wizardDialog);
        });

        await test.step("Bind a group", async () => {
            await click("Bind policy/group/user", "button", wizardDialog);

            await wizardDialog.getByRole("button", { name: "Group", exact: true }).click();

            await selectSearchValue("Group", "authentik Admins", wizardDialog);

            await click("Save Binding", "button", wizardDialog);

            await expect(
                wizardDialog.getByRole("row", { name: /authentik Admins/ }),
                "The binding lists the chosen group",
            ).toBeVisible();

            await click("Next", "button", wizardDialog);
        });

        await test.step("Create the application", async () => {
            await click("Create Application", "button", wizardDialog);

            await expect(
                wizardDialog.getByRole("heading", { name: "Your application has been saved" }),
            ).toBeVisible();

            await click("Finish", "button", wizardDialog);
        });

        await test.step("Verify application creation", async () => {
            await expect(wizardDialog, "Wizard closes after submission").toBeHidden();

            const $app = await search(appName);

            await expect($app, "Application is visible in the table").toBeVisible();
        });
    });

    test("Advance past the provider step while a default flow is still loading", async ({
        session,
        form,
        pointer,
        page,
    }, testInfo) => {
        const appName = `${providerNames.get(testInfo.testId)!} App`;

        const { fill, selectSearchValue } = form;
        const { click } = pointer;

        const wizardDialog = page.getByRole("dialog", { name: "New Application Wizard" });

        // Hold back the invalidation flows, so the required field's default is preselected
        // only after Next is clicked. Validating before the field settles rejects the step.
        let releaseInvalidationFlows!: () => void;

        const invalidationFlowsHeld = new Promise<void>((resolve) => {
            releaseInvalidationFlows = resolve;
        });

        await page.route(/\/flows\/instances\/\?.*designation=invalidation/, async (route) => {
            await invalidationFlowsHeld;
            await route.continue();
        });

        await test.step("Authenticate", async () => {
            await session.login({ to: "/if/admin/core/applications" });
        });

        await test.step("Reach the provider step", async () => {
            await click("New Application", "button");
            await expect(wizardDialog, "Wizard opens").toBeVisible();

            await fill(/^Application Name/, appName, wizardDialog);
            await click("Next", "button", wizardDialog);

            await click("OAuth2/OpenID Provider", "option", wizardDialog);
            await click("Next", "button", wizardDialog);

            await selectSearchValue(
                "Authorization Flow",
                /default-provider-authorization-explicit-consent/,
                wizardDialog,
            );
        });

        await test.step("Click Next before the invalidation flow has loaded", async () => {
            await click("Next", "button", wizardDialog);

            releaseInvalidationFlows();

            await expect(
                wizardDialog.getByRole("button", { name: "Bind policy/group/user" }),
                "The wizard advances once the default invalidation flow is preselected",
            ).toBeVisible();
        });
    });

    test("Attach a backchannel provider to an application", async ({
        session,
        navigator,
        form,
        pointer,
        page,
    }, testInfo) => {
        const providerName = providerNames.get(testInfo.testId)!;
        const appName = `${providerName} App`;

        const { fill, search } = form;
        const { click } = pointer;

        await test.step("Authenticate", async () => {
            await session.login({ to: "/if/admin/core/providers" });
        });

        await test.step("Create a SCIM backchannel provider", async () => {
            const providerDialog = page.getByRole("dialog", { name: "New Provider Wizard" });

            await page
                .locator('[part="toolbar-secondary"]')
                .getByRole("button", { name: "New Provider" })
                .click();

            await expect(providerDialog, "Provider wizard opens").toBeVisible();

            await series(
                [click, "SCIM Provider", "option", providerDialog],
                [fill, "Provider Name", providerName, providerDialog],
                [fill, /^URL/, "https://scim.example.com/v2", providerDialog],
                [click, "Modify", "button", providerDialog],
                [fill, /^Token/, "test-scim-token", providerDialog],
                [click, "Create", "button", providerDialog],
            );

            await expect(providerDialog, "Provider wizard closes after creation").toBeHidden();
        });

        await test.step("Create application with the backchannel provider", async () => {
            await navigator.navigate("/if/admin/core/applications");

            const appDialog = page.getByRole("dialog", { name: "New Application" });

            const selectProvidersDialog = page.getByRole("dialog", {
                name: "Backchannel Providers",
            });

            await click("New Application options", "button");
            await click("With Existing Provider...", "menuitem");
            await expect(appDialog, "Application dialog opens").toBeVisible();

            await fill(/^Application Name/, appName, appDialog);

            await appDialog
                .getByRole("button", { name: "Select backchannel providers", exact: true })
                .click();

            await expect(
                selectProvidersDialog,
                "Backchannel provider selection modal opens",
            ).toBeVisible();

            const providerRow = await search(providerName, selectProvidersDialog);

            await expect(
                providerRow,
                "SCIM provider is listed in backchannel selection table",
            ).toBeVisible();

            await providerRow.getByRole("checkbox").check();
            await selectProvidersDialog.getByRole("button", { name: "Confirm" }).click();

            await expect(
                selectProvidersDialog,
                "Backchannel provider selection modal closes",
            ).toBeHidden();

            await expect(
                appDialog.locator("ak-chip", { hasText: providerName }),
                "Selected backchannel provider chip is shown on the form",
            ).toBeVisible();

            await appDialog.getByRole("button", { name: "Create Application" }).click();
            await expect(appDialog, "Application dialog closes after creation").toBeHidden();
        });

        await test.step("Verify backchannel provider persisted on edit", async () => {
            const $app = await search(appName);

            await expect($app, "Application is visible in the table").toBeVisible();
            await $app.getByRole("button", { name: /^Edit/ }).click();

            const editDialog = page.getByRole("dialog", { name: "Edit Application" });

            await expect(editDialog, "Edit application dialog opens").toBeVisible();

            await expect(
                editDialog.locator("ak-chip", { hasText: providerName }),
                "Backchannel provider chip persists when editing the application",
            ).toBeVisible();
        });
    });

    test("Manage application entitlements", async ({ session, form, pointer, page }, testInfo) => {
        const seed = providerNames.get(testInfo.testId)!;
        const appName = `${seed} App`;
        const entitlementName = `${seed} Entitlement`;
        const updatedEntitlementName = `${entitlementName} Updated`;

        const { fill, search } = form;
        const { click } = pointer;

        await test.step("Authenticate", async () => {
            await session.login({ to: "/if/admin/core/applications" });
        });

        await test.step("Create application", async () => {
            const appDialog = page.getByRole("dialog", { name: "New Application" });

            await click("New Application options", "button");
            await click("With Existing Provider...", "menuitem");
            await expect(appDialog, "Application dialog opens").toBeVisible();

            await fill(/^Application Name/, appName, appDialog);
            await appDialog.getByRole("button", { name: "Create Application" }).click();
            await expect(appDialog, "Application dialog closes after creation").toBeHidden();
        });

        await test.step("Open application entitlements tab", async () => {
            const $app = await search(appName);

            await expect($app, "Application is visible in table").toBeVisible();

            await $app.getByRole("link", { name: appName }).click();
            await page.getByRole("tab", { name: "Application entitlements" }).click();

            const entitlementsPanel = page.getByRole("tabpanel", {
                name: "Application entitlements",
            });

            await expect(
                entitlementsPanel,
                "Application entitlements tab is visible",
            ).toBeVisible();
        });

        const entitlementsPanel = page.getByRole("tabpanel", {
            name: "Application entitlements",
        });

        await test.step("Create an entitlement", async () => {
            const createDialog = page.getByRole("dialog", { name: "Create Entitlement" });

            await entitlementsPanel
                .getByRole("button", { name: "Create entitlement", exact: true })
                .click();

            await expect(createDialog, "Create entitlement dialog opens").toBeVisible();

            await fill(/^Entitlement Name/, entitlementName, createDialog);

            await createDialog
                .getByRole("button", { name: "Create Application Entitlement" })
                .click();

            await expect(createDialog, "Create entitlement dialog closes").toBeHidden();

            await expect(
                entitlementsPanel.getByRole("row", { name: entitlementName }),
                "Created entitlement appears in table",
            ).toBeVisible();
        });

        await test.step("Edit the entitlement", async () => {
            const row = entitlementsPanel.getByRole("row", { name: entitlementName });
            const editDialog = page.getByRole("dialog", { name: "Update Entitlement" });

            await row.getByRole("button", { name: "Edit", exact: true }).click();
            await expect(editDialog, "Update entitlement dialog opens").toBeVisible();

            await fill(/^Entitlement Name/, updatedEntitlementName, editDialog);
            await editDialog.getByRole("button", { name: "Save Changes" }).click();
            await expect(editDialog, "Update entitlement dialog closes").toBeHidden();

            await expect(
                entitlementsPanel.getByRole("row", { name: updatedEntitlementName }),
                "Updated entitlement name appears in table",
            ).toBeVisible();
        });

        await test.step("Delete the entitlement", async () => {
            const row = entitlementsPanel.getByRole("row", { name: updatedEntitlementName });

            const deleteDialog = page.getByRole("dialog", {
                name: "Delete 1 Application entitlement",
            });

            await row.getByRole("checkbox").check();
            await entitlementsPanel.getByRole("button", { name: "Delete", exact: true }).click();
            await expect(deleteDialog, "Delete entitlement dialog opens").toBeVisible();

            await deleteDialog.getByRole("button", { name: "Delete" }).click();
            await expect(deleteDialog, "Delete entitlement dialog closes").toBeHidden();

            await expect(row, "Deleted entitlement is removed from table").toBeHidden();
        });
    });

    test("Clear application cache", async ({ session, page }) => {
        await test.step("Authenticate", async () => {
            await session.login({ to: "/if/admin/core/applications" });
        });

        await test.step("Confirm clearing application cache", async () => {
            const confirmDialog = page.getByRole("dialog", { name: "Clear Application cache" });

            await page.getByRole("button", { name: "Clear cache", exact: true }).click();
            await expect(confirmDialog, "Clear cache confirmation dialog opens").toBeVisible();

            await confirmDialog.getByRole("button", { name: "Clear Cache" }).click();
            await expect(confirmDialog, "Clear cache confirmation dialog closes").toBeHidden();

            await expect(
                page.getByText("Successfully cleared application cache"),
                "Cache cleared success notification is shown",
            ).toBeVisible();
        });
    });
});
