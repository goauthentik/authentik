import { expect, test } from "#e2e";
import { randomName } from "#e2e/utils/generators";

import { IDGenerator } from "@goauthentik/core/id";
import { series } from "@goauthentik/core/promises";

import { snakeCase } from "change-case";

test.describe("Roles", () => {
    const roleNames = new Map<string, string>();

    //#region Lifecycle

    test.beforeEach("Prepare role", async ({ session }, { testId }) => {
        const seed = IDGenerator.randomID(6);
        const roleName = `${randomName(seed)} (${seed})`;

        roleNames.set(testId, roleName);

        await test.step("Authenticate", async () => {
            await session.login({
                to: "/if/admin/identity/roles",
            });
        });
    });

    //#endregion

    //#region Tests

    test("Simple role", async ({ form, pointer, page }, testInfo) => {
        const roleName = roleNames.get(testInfo.testId)!;

        const { fill, search } = form;
        const { click } = pointer;

        const dialog = page.getByRole("dialog", { name: "New Role" });

        await test.step("Create role", async () => {
            await expect(dialog, "Dialog is initially closed").toBeHidden();

            await click("New Role", "button");

            await expect(dialog, "Dialog opens").toBeVisible();

            await fill(/^Role Name/, roleName, dialog);

            await dialog.getByRole("button", { name: "Create Role" }).click();

            await expect(dialog, "Dialog closes after creating role").toBeHidden();
        });

        await test.step("Verify role creation", async () => {
            const $role = await search(roleName);

            await expect($role, "Role is visible in the table").toBeVisible();
        });
    });

    test("Edit role", async ({ form, pointer, page }, testInfo) => {
        const roleName = roleNames.get(testInfo.testId)!;

        const { fill, search } = form;
        const { click } = pointer;

        const newRoleDialog = page.getByRole("dialog", { name: "New Role" });
        const editRoleDialog = page.getByRole("dialog", { name: "Edit Role" });

        await test.step("Create role", async () => {
            await click("New Role", "button");

            await expect(newRoleDialog, "Dialog opens").toBeVisible();

            await fill(/^Role Name/, roleName, newRoleDialog);

            await newRoleDialog.getByRole("button", { name: "Create Role" }).click();

            await expect(newRoleDialog, "Dialog closes after creating role").toBeHidden();
        });

        const updatedName = `${roleName} Edited`;

        await test.step("Edit role via row action", async () => {
            const $role = await search(roleName);

            await expect($role, "Role is visible").toBeVisible();

            await $role.getByRole("button", { name: "Edit" }).click();

            await expect(editRoleDialog, "Edit dialog opens").toBeVisible();

            const nameInput = editRoleDialog.getByRole("textbox", { name: /Role Name/ });

            await expect(nameInput, "Name input is visible").toBeVisible();

            await expect(nameInput, "Name is pre-filled").toHaveValue(roleName);

            await nameInput.fill(updatedName);

            await editRoleDialog.getByRole("button", { name: "Save Changes" }).click();

            await expect(editRoleDialog, "Edit dialog closes after saving").toBeHidden();
        });

        await test.step("Verify role was updated", async () => {
            const $updatedRole = await search(updatedName);

            await expect($updatedRole, "Updated role is visible in the table").toBeVisible();
        });
    });

    test("Edit role from view page", async ({ navigator, form, pointer, page }, testInfo) => {
        const roleName = roleNames.get(testInfo.testId)!;

        const { fill, search } = form;
        const { click } = pointer;

        const newRoleDialog = page.getByRole("dialog", { name: "New Role" });
        const editRoleDialog = page.getByRole("dialog", { name: "Edit Role" });

        await test.step("Create role", async () => {
            await click("New Role", "button");

            await expect(newRoleDialog, "Dialog opens").toBeVisible();

            await fill(/^Role Name/, roleName, newRoleDialog);

            await newRoleDialog.getByRole("button", { name: "Create Role" }).click();

            await expect(newRoleDialog, "Dialog closes after creating role").toBeHidden();
        });

        await test.step("Navigate to role view page", async () => {
            const $role = await search(roleName);

            await expect($role, "Role is visible").toBeVisible();

            const viewLink = $role.getByRole("link", { name: "view details" });
            await expect(viewLink, "View details link is visible").toBeVisible();

            const viewURL = await viewLink.evaluate((el: HTMLAnchorElement) => el.href);
            await navigator.navigate(viewURL);
        });

        const updatedName = `${roleName} View Edited`;

        await test.step("Edit role from view page", async () => {
            await expect(editRoleDialog, "Edit dialog is initially closed").toBeHidden();

            await click("Edit", "button");

            await expect(editRoleDialog, "Edit dialog opens").toBeVisible();

            const nameInput = editRoleDialog.getByRole("textbox", { name: /Role Name/ });

            await expect(nameInput, "Name input is visible").toBeVisible();
            await expect(nameInput, "Name is pre-filled").toHaveValue(roleName);

            await nameInput.fill(updatedName);

            await editRoleDialog.getByRole("button", { name: "Save Changes" }).click();

            await expect(editRoleDialog, "Edit dialog closes after saving").toBeHidden();
        });

        await test.step("Verify role name updated on view page", async () => {
            await expect(
                page.getByRole("heading", { level: 1, name: `Role ${updatedName}` }),
                "Updated role name is visible on view page",
            ).toBeVisible();
        });
    });

    test("Assign role to a user via related role list", async ({
        navigator,
        form,
        pointer,
        page,
    }, testInfo) => {
        const roleName = roleNames.get(testInfo.testId)!;
        const userSeed = IDGenerator.randomID(6);
        const userDisplayName = `Member ${randomName(userSeed)} (${userSeed})`;
        const username = snakeCase(`${randomName(userSeed)} ${userSeed}`);

        const { fill, search } = form;
        const { click } = pointer;

        await test.step("Create role", async () => {
            const newRoleDialog = page.getByRole("dialog", { name: "New Role" });

            await click("New Role", "button");
            await expect(newRoleDialog, "Role dialog opens").toBeVisible();
            await fill(/^Role Name/, roleName, newRoleDialog);
            await newRoleDialog.getByRole("button", { name: "Create Role" }).click();
            await expect(newRoleDialog, "Role dialog closes after creating role").toBeHidden();
        });

        await test.step("Create user to assign the role to", async () => {
            await navigator.navigate("/if/admin/identity/users");

            const userWizard = page.getByRole("dialog", { name: "New User Wizard" });

            await click("New User", "button");
            await expect(userWizard, "User wizard opens").toBeVisible();
            await userWizard.getByRole("radio", { name: "Internal" }).click({ force: true });

            await series(
                [fill, /^Username/, username, userWizard],
                [fill, /^Display Name/, userDisplayName, userWizard],
                [fill, /^Email Address/, `${username}@example.com`, userWizard],
                [fill, /^Path/, "users", userWizard],
            );

            await userWizard.getByRole("button", { name: "Create" }).click();
            await expect(userWizard, "User wizard closes after creation").toBeHidden();
        });

        await test.step("Navigate to the user's Roles tab", async () => {
            const $user = await search(username);

            await expect($user, "User is visible").toBeVisible();

            const viewLink = $user.getByRole("link", {
                name: `View details for ${userDisplayName}`,
            });

            await expect(viewLink, "View details link is visible").toBeVisible();
            await viewLink.click();

            await click("Roles", "tab");
        });

        await test.step("Assign the role using the table selection modal", async () => {
            const rolesPanel = page.getByRole("tabpanel", { name: "Roles" });
            const addRoleDialog = page.getByRole("dialog", { name: "New Role" });

            const selectRolesDialog = page.getByRole("dialog", {
                name: "Assign Additional Roles",
            });

            await rolesPanel.getByRole("button", { name: "Add to existing role" }).click();
            await expect(addRoleDialog, "Add role dialog opens").toBeVisible();

            await addRoleDialog.getByRole("button", { name: "Select roles", exact: true }).click();
            await expect(selectRolesDialog, "Role selection modal opens").toBeVisible();

            const roleRow = await search(roleName, selectRolesDialog);

            await expect(roleRow, "Role is visible in selection table").toBeVisible();
            await roleRow.getByRole("checkbox").check();
            await selectRolesDialog.getByRole("button", { name: "Confirm" }).click();
            await expect(selectRolesDialog, "Role selection modal closes").toBeHidden();

            await addRoleDialog.getByRole("button", { name: "Create Role", exact: true }).click();
            await expect(addRoleDialog, "Add role dialog closes").toBeHidden();

            await expect(
                rolesPanel.getByRole("link", { name: roleName }),
                "Assigned role appears in the user's related role list",
            ).toBeVisible();
        });
    });

    test("Assign global permission to a role", async ({
        navigator,
        form,
        pointer,
        page,
    }, testInfo) => {
        const roleName = roleNames.get(testInfo.testId)!;
        const { fill, search } = form;
        const { click } = pointer;

        await test.step("Create role and open its view page", async () => {
            const newRoleDialog = page.getByRole("dialog", { name: "New Role" });

            await click("New Role", "button");
            await expect(newRoleDialog, "Role dialog opens").toBeVisible();
            await fill(/^Role Name/, roleName, newRoleDialog);
            await newRoleDialog.getByRole("button", { name: "Create Role" }).click();
            await expect(newRoleDialog, "Role dialog closes after creating role").toBeHidden();

            const $role = await search(roleName);

            await expect($role, "Role is visible").toBeVisible();

            const viewLink = $role.getByRole("link", { name: "view details" });
            const viewURL = await viewLink.evaluate((el: HTMLAnchorElement) => el.href);

            await navigator.navigate(viewURL);
        });

        await test.step("Assign a global permission via the permission selection modal", async () => {
            await click("Permissions", "tab");

            const permissionsPanel = page.getByRole("tabpanel", { name: "Permissions" });

            const selectPermissionsDialog = page.getByRole("dialog", {
                name: "Select permissions to assign",
            });

            await permissionsPanel.getByRole("button", { name: "Assign permission" }).click();

            const openPickerButton = page.getByRole("button", {
                name: "Select permissions",
                exact: true,
            });

            await expect(openPickerButton, "Permission picker trigger is visible").toBeVisible();
            await openPickerButton.click();

            await expect(selectPermissionsDialog, "Permission selection modal opens").toBeVisible();

            const permissionRow = await search(
                "Can view Blueprint Instance",
                selectPermissionsDialog,
            );

            await expect(permissionRow, "Permission is visible in selection table").toBeVisible();
            await permissionRow.getByRole("checkbox").check();
            await selectPermissionsDialog.getByRole("button", { name: "Confirm" }).click();
            await expect(selectPermissionsDialog, "Permission selection modal closes").toBeHidden();

            await page.getByRole("button", { name: "Assign", exact: true }).click();

            await expect(
                permissionsPanel.getByRole("cell", { name: "Can view Blueprint Instance" }).first(),
                "Assigned permission appears in the role's global permissions table",
            ).toBeVisible();
        });
    });

    //#endregion
});
