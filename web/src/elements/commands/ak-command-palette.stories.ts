import "#elements/commands/ak-command-palette";
import { PaletteCommandDefinition, PaletteCommandNamespace } from "#elements/commands/shared";

import type { Meta, StoryObj } from "@storybook/web-components";
import { action } from "storybook/actions";

import { html } from "lit";

const metadata: Meta = {
    title: "Elements / <ak-command-palette>",
    component: "ak-command-palette",
    // The "Docs/Default" view would produce two palettes which would then conflict
    // over the meaning of "Ctrl-Shift-K"
    tags: ["!autodocs"],

    // Let the keyboard event be to *us*, not to Storybook's command palette
    beforeEach() {
        const guard = (event: KeyboardEvent) => {
            if ((event.metaKey || event.ctrlKey) && (event.key === "k" || event.key === "/")) {
                event.stopPropagation();
            }
        };

        window.addEventListener("keydown", guard, { capture: true });

        return () => window.removeEventListener("keydown", guard, { capture: true });
    },
};

export default metadata;

const command = (
    namespace: PaletteCommandNamespace,
    group: string,
    label: string,
): PaletteCommandDefinition => ({
    namespace,
    group,
    label,
    action: action(`${namespace}: ${label}`),
});

const commands: PaletteCommandDefinition[] = [
    command(PaletteCommandNamespace.Navigation, "Directory", "Users"),
    command(PaletteCommandNamespace.Navigation, "Directory", "Groups"),
    command(PaletteCommandNamespace.Navigation, "Applications", "Applications"),
    command(PaletteCommandNamespace.Navigation, "Applications", "Providers"),
    command(PaletteCommandNamespace.Action, "Applications", "Create application"),
    command(PaletteCommandNamespace.Action, "Directory", "Create user"),
    command(PaletteCommandNamespace.Search, "Users", "Username or email address..."),
];

export const Default: StoryObj = {
    render: () => {
        const palette = document.createElement("ak-command-palette");
        palette.modal.setCommands(commands);

        const modifierKey = navigator.platform.toUpperCase().includes("MAC") ? "⌘" : "Ctrl";

        return html`<div style="padding: 2em">
            <button class="pf-c-button pf-m-primary" @click=${palette.showListener}>
                Open Command Palette
            </button>
            <p style="margin-top: 1em">
                Or press <kbd>${modifierKey}</kbd> + <kbd>K</kbd> anywhere in this frame. Add
                <kbd>Shift</kbd> to open in the action namespace (<code>&gt;</code>), or press
                <kbd>${modifierKey}</kbd> + <kbd>/</kbd> for search (<code>/</code>).
            </p>
            ${palette}
        </div>`;
    },
};
