import { expect, test } from "#e2e";

import { IDGenerator } from "@goauthentik/core/id";

test.describe("Invitation form", () => {
    const invitationNames = new Map<string, string>();

    //#region Lifecycle

    test.beforeEach("Seed names", async ({ session }, { testId }) => {
        const seed = IDGenerator.randomID(6).toLowerCase();
        invitationNames.set(testId, `invite-${seed}`);

        await test.step("Authenticate", () =>
            session.login({ to: "/if/admin/flow/stages/invitations" }));
    });

    test.afterEach("Verify invitation was created", async ({ form }, { testId }) => {
        const name = invitationNames.get(testId)!;
        const $invitation = await test.step("Find invitation via search", () => form.search(name));

        await expect($invitation, "Invitation is visible in the table").toBeVisible();
    });

    //#endregion

    // Regression for goauthentik/authentik#22637: typing custom attributes into the
    // CodeMirror editor must not block submission.
    test("Create invitation with custom attributes", async ({ page, form, pointer }, testInfo) => {
        const name = invitationNames.get(testInfo.testId)!;
        const { fill, selectSearchValue } = form;
        const { click } = pointer;

        const $dialog = page.getByRole("dialog", { name: "New Invitation" });
        const $successDialog = page.getByRole("dialog", { name: "Invitation Details" });
        const $editor = $dialog.locator("ak-code-editor");

        await test.step("Open the invitation form", async () => {
            await expect($dialog, "Form is initially closed").toBeHidden();

            await click("New Invitation", "button");

            await expect($dialog, "Form opens").toBeVisible();
        });

        await test.step("Fill invitation details", async () => {
            await fill("Invitation Name", name, $dialog);

            await selectSearchValue("Flow", /default-source-enrollment/, $dialog);
        });

        await test.step("Edit custom attributes (#22637)", async () => {
            await $editor.click();
            await page.keyboard.press("ControlOrMeta+a");
            await page.keyboard.type("department: engineering");
        });

        await test.step("Create the invitation", async () => {
            await click("Create Invitation", "button", $dialog);

            await expect(
                page.getByText("Successfully created invitation."),
                "Success message confirms the invitation was created",
            ).toBeVisible();
        });

        await test.step("Success modal presents the invitation link", async () => {
            await expect($successDialog, "Success modal opens").toBeVisible();

            await expect(
                $successDialog.getByRole("button", { name: "Copy Link" }),
                "Copy Link action is available",
            ).toBeVisible();

            await expect(
                $successDialog.getByRole("button", { name: "Send via Email" }),
                "Send via Email action is available",
            ).toBeVisible();

            await expect(
                $successDialog.getByRole("textbox", { name: "Invitation Link" }),
                "Link points at the invitation's own flow",
            ).toHaveValue(/\/if\/flow\/default-source-enrollment\/\?itoken=/);

            await expect(
                $successDialog.getByRole("combobox", { name: "Enrollment Flow" }),
                "Flow picker is hidden when the invitation has a flow",
            ).toBeHidden();
        });

        await test.step("Send via Email opens the email form", async () => {
            const $emailDialog = page.getByRole("dialog", { name: "Send Invitation via Email" });

            await click("Send via Email", "button", $successDialog);

            await expect($emailDialog, "Email form opens").toBeVisible();

            await expect(
                $emailDialog.getByRole("textbox", { name: "To" }),
                "Recipient field is visible",
            ).toBeVisible();

            await page.keyboard.press("Escape");

            await expect($emailDialog, "Email form closes").toBeHidden();
        });

        await test.step("Close the success modal", async () => {
            await $successDialog.getByRole("button", { name: "Close", exact: true }).click();

            await expect($successDialog, "Success modal closes").toBeHidden();
        });
    });

    test("Pick an enrollment flow for an invitation whose flow was deleted", async ({
        page,
        form,
        pointer,
        navigator,
    }, testInfo) => {
        test.setTimeout(120_000);

        const name = invitationNames.get(testInfo.testId)!;
        const seed = name.replace("invite-", "");
        const flowSlug = `invite-flow-${seed}`;
        const { fill, search, selectSearchValue } = form;
        const { click } = pointer;

        const $dialog = page.getByRole("dialog", { name: "New Invitation" });
        const $flowDialog = page.getByRole("dialog", { name: "New Enrollment Flow" });
        const $successDialog = page.getByRole("dialog", { name: "Invitation Details" });

        await test.step("Create an invitation with its own enrollment flow", async () => {
            await click("New Invitation", "button");
            await selectSearchValue("Flow", /Create a new enrollment flow/, $dialog);

            await fill("Flow Name", `Invite Flow ${seed}`, $flowDialog);
            await fill("Flow Slug", flowSlug, $flowDialog);
            await fill("Invitation Stage Name", `invite-stage-${seed}`, $flowDialog);
            await click("Create Enrollment Flow", "button", $flowDialog);

            await expect($flowDialog, "Flow form closes after creation").toBeHidden({
                timeout: 20_000,
            });

            await fill("Invitation Name", name, $dialog);
            await click("Create Invitation", "button", $dialog);

            await expect($successDialog, "Success modal opens").toBeVisible();

            await $successDialog.getByRole("button", { name: "Close", exact: true }).click();
        });

        await test.step("Delete the invitation's flow", async () => {
            await navigator.navigate("/if/admin/flow/flows");

            const $row = await search(flowSlug);

            await $row.getByRole("checkbox").check();
            await page.getByRole("button", { name: "Delete", exact: true }).first().click();

            const $confirm = page.getByRole("dialog", { name: "Delete 1 Flow" });

            await expect($confirm, "Delete flow dialog opens").toBeVisible();
            await $confirm.getByRole("button", { name: "Delete", exact: true }).click();

            await expect(page.getByText(/Successfully deleted/), "Flow is deleted").toBeVisible({
                timeout: 15_000,
            });
        });

        await test.step("Flow picker drives the invitation link", async () => {
            await navigator.navigate("/if/admin/flow/stages/invitations");

            const $row = await search(name);

            await $row.getByRole("button", { name: /expand/i }).click();

            const $details = page.locator("ak-stage-invitation-list-link");
            const $link = $details.getByRole("textbox", { name: "Invitation Link" });
            const $picker = $details.getByRole("combobox", { name: "Enrollment Flow" });

            await expect($picker, "Flow picker is shown once the flow is gone").toBeVisible();

            await expect($picker.locator("option").first(), "Flow picker loads").not.toHaveText(
                /Loading/,
            );

            await expect($link, "Link never points at a null flow").not.toHaveValue(
                /\/if\/flow\/null\//,
            );

            const slugs = await $picker
                .locator("option")
                .evaluateAll((options) =>
                    options.map((option) => (option as HTMLOptionElement).value),
                );

            const slug = slugs.at(-1)!;

            await $picker.selectOption(slug);

            await expect($link, "Link follows the picked flow").toHaveValue(
                new RegExp(`/if/flow/${slug}/\\?itoken=`),
            );
        });
    });

    test("Create enrollment flow with invitation stage from the flow select", async ({
        page,
        form,
        pointer,
    }, testInfo) => {
        // The blueprint import in the middle of this test eats most of the default
        // budget on its own; the remaining steps still need room after it.
        test.setTimeout(90_000);

        const name = invitationNames.get(testInfo.testId)!;
        const seed = name.replace("invite-", "");
        const { fill, selectSearchValue } = form;
        const { click } = pointer;

        const $dialog = page.getByRole("dialog", { name: "New Invitation" });
        const $flowDialog = page.getByRole("dialog", { name: "New Enrollment Flow" });
        const $successDialog = page.getByRole("dialog", { name: "Invitation Details" });

        await test.step("Open the invitation form", async () => {
            await click("New Invitation", "button");

            await expect($dialog, "Form opens").toBeVisible();
        });

        await test.step("Open the stacked enrollment flow form via the flow select", async () => {
            await selectSearchValue("Flow", /Create a new enrollment flow/, $dialog);

            await expect($flowDialog, "Enrollment flow form opens on top").toBeVisible();
        });

        await test.step("Create the enrollment flow and invitation stage", async () => {
            await fill("Flow Name", `Invite Flow ${seed}`, $flowDialog);
            // Seed the slug too. It defaults to a fixed `enrollment-with-invitation`, and
            // the blueprint import upserts by slug — so without this every run targets the
            // same flow record and the assertion below reads back a previous run's name.
            await fill("Flow Slug", `invite-flow-${seed}`, $flowDialog);
            await fill("Invitation Stage Name", `invite-stage-${seed}`, $flowDialog);

            await click("Create Enrollment Flow", "button", $flowDialog);

            // Creating the flow posts a blueprint import, which builds the flow, the
            // invitation stage, and the binding between them in one synchronous request.
            // That runs well past the 5s default.
            await expect($flowDialog, "Flow form closes after creation").toBeHidden({
                timeout: 20_000,
            });

            await expect($dialog, "Invitation form is still open underneath").toBeVisible();
        });

        await test.step("The newly created flow is selected", async () => {
            await expect(
                $dialog.getByRole("combobox", { name: "Flow" }),
                "Flow search adopts the newly created flow",
            ).toHaveValue(new RegExp(seed));
        });

        await test.step("Create the invitation", async () => {
            await fill("Invitation Name", name, $dialog);

            await click("Create Invitation", "button", $dialog);

            await expect($successDialog, "Success modal opens").toBeVisible();

            await $successDialog.getByRole("button", { name: "Close", exact: true }).click();
        });
    });

    test("Create enrollment flow from the flow select after a search", async ({
        page,
        form,
        pointer,
    }, testInfo) => {
        test.setTimeout(90_000);

        const name = invitationNames.get(testInfo.testId)!;
        const seed = name.replace("invite-", "");
        const { fill } = form;
        const { click } = pointer;

        const $dialog = page.getByRole("dialog", { name: "New Invitation" });
        const $flowDialog = page.getByRole("dialog", { name: "New Enrollment Flow" });
        const $successDialog = page.getByRole("dialog", { name: "Invitation Details" });
        const $flowSearch = $dialog.locator('ak-search-select[name="flow"]');
        const $flowInput = $flowSearch.getByRole("combobox");

        await test.step("Open the invitation form", async () => {
            await click("New Invitation", "button");

            await expect($dialog, "Form opens").toBeVisible();
        });

        await test.step("Search for a flow that does not exist", async () => {
            await $flowInput.click();
            await $flowInput.fill(`no-such-flow-${seed}`);
        });

        await test.step("Open the stacked enrollment flow form from the action", async () => {
            await $flowSearch.getByRole("option", { name: /Create a new enrollment flow/ }).click();

            await expect($flowDialog, "Enrollment flow form opens on top").toBeVisible();
        });

        await test.step("Create the enrollment flow and invitation stage", async () => {
            await fill("Flow Name", `Invite Flow ${seed}`, $flowDialog);
            await fill("Flow Slug", `invite-flow-${seed}`, $flowDialog);
            await fill("Invitation Stage Name", `invite-stage-${seed}`, $flowDialog);

            await click("Create Enrollment Flow", "button", $flowDialog);

            await expect($flowDialog, "Flow form closes after creation").toBeHidden({
                timeout: 20_000,
            });
        });

        await test.step("The newly created flow is selected by name", async () => {
            await expect(
                $flowInput,
                "Flow search shows the new flow's label, not the stale search text or a UUID",
            ).toHaveValue(new RegExp(seed));

            await expect(
                $flowInput,
                "Flow search does not show the stale search text",
            ).not.toHaveValue(/no-such-flow/);
        });

        await test.step("Create the invitation", async () => {
            await fill("Invitation Name", name, $dialog);

            await click("Create Invitation", "button", $dialog);

            await expect($successDialog, "Success modal opens").toBeVisible();

            await $successDialog.getByRole("button", { name: "Close", exact: true }).click();
        });
    });
});
