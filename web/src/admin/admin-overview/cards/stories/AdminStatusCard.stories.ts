import { AdminStatus, AdminStatusCard } from "#admin/admin-overview/cards/AdminStatusCard";

import { P4Disposition } from "#styles/patternfly/constants";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";
import { customElement } from "lit/decorators.js";

// AdminStatusCard is abstract; this subclass only exists so its states can be shown.
// Stories replace both methods per instance, as the other card stories do.
@customElement("story-ak-admin-status-card")
class AdminStatusCardStory extends AdminStatusCard<string> {
    public override icon = "pf-icon pf-icon-server";
    public override label = "Status";

    getPrimaryValue(): Promise<string> {
        return Promise.resolve("OK");
    }

    getStatus(): Promise<AdminStatus> {
        return Promise.resolve({ icon: "fa fa-check-circle pf-m-success", tone: "success" });
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "story-ak-admin-status-card": AdminStatusCardStory;
    }
}

interface AdminStatusCardArgs {
    value: string;
    icon: string;
    message: string;
    tone: P4Disposition;
}

const meta: Meta<AdminStatusCardArgs> = {
    title: "Admin / Overview / Admin Status Card",
    component: "story-ak-admin-status-card",
    argTypes: {
        tone: { control: "select", options: Object.values(P4Disposition) },
    },
};

export default meta;

type Story = StoryObj<AdminStatusCardArgs>;

const render = (
    getPrimaryValue: () => Promise<string>,
    getStatus: (value: string) => Promise<AdminStatus>,
) =>
    html`<story-ak-admin-status-card
        .getPrimaryValue=${getPrimaryValue}
        .getStatus=${getStatus}
    ></story-ak-admin-status-card>`;

const Template: Story = {
    render: ({ value, icon, message, tone }) =>
        render(
            () => Promise.resolve(value),
            () => Promise.resolve({ icon, message: message || undefined, tone }),
        ),
};

export const Success: Story = {
    ...Template,
    args: {
        value: "OK",
        icon: "fa fa-check-circle pf-m-success",
        message: "Everything is ok.",
        tone: P4Disposition.Success,
    },
};

export const Warning: Story = {
    ...Template,
    args: {
        value: "Warning",
        icon: "fa fa-exclamation-triangle pf-m-warning",
        message: "Something needs a look.",
        tone: P4Disposition.Warning,
    },
};

export const Danger: Story = {
    ...Template,
    args: {
        value: "0",
        icon: "fa fa-times-circle pf-m-danger",
        message: "Something is broken.",
        tone: P4Disposition.Danger,
    },
};

export const Loading: Story = {
    render: () => render(() => new Promise(() => {}), AdminStatusCardStory.prototype.getStatus),
};

export const FetchFailed: Story = {
    render: () =>
        render(
            () => Promise.reject(new Error("Connection refused")),
            AdminStatusCardStory.prototype.getStatus,
        ),
};

// The value arrives but deriving its status fails: the card goes to the warning tone.
export const StatusFailed: Story = {
    render: () =>
        render(
            () => Promise.resolve("OK"),
            () => Promise.reject(new Error("Could not evaluate status")),
        ),
};
