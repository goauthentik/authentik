import { StatusGroup, StatusRollupCard } from "#admin/admin-overview/cards/StatusRollupCard";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";
import { customElement } from "lit/decorators.js";

type DemoState = "ok" | "degraded" | "down";

// StatusRollupCard is abstract; this subclass only exists to show the rollup layout.
// OutpostStatusCard and SyncStatusCard have their own stories with real state sets.
@customElement("story-ak-status-rollup-card")
class StatusRollupCardStory extends StatusRollupCard<DemoState> {
    public override icon = "pf-icon pf-icon-server";
    public override label = "Rollup";

    protected kinds = {
        ok: { label: "OK", color: "var(--pf-global--success-color--100)" },
        degraded: { label: "Degraded", color: "var(--pf-global--warning-color--100)" },
        down: { label: "Down", color: "var(--pf-global--danger-color--100)" },
    };
    protected okKinds: DemoState[] = ["ok"];
    protected emptyMessage = "Nothing to report.";

    protected summary(total: number) {
        return `of ${total} OK`;
    }

    getPrimaryValue(): Promise<StatusGroup<DemoState>[]> {
        return Promise.resolve([]);
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "story-ak-status-rollup-card": StatusRollupCardStory;
    }
}

interface StatusRollupCardArgs {
    groups: StatusGroup<DemoState>[];
}

const meta: Meta<StatusRollupCardArgs> = {
    title: "Admin / Overview / Status Rollup Card",
    component: "story-ak-status-rollup-card",
};

export default meta;

type Story = StoryObj<StatusRollupCardArgs>;

const render = (getPrimaryValue: () => Promise<StatusGroup<DemoState>[]>) =>
    html`<story-ak-status-rollup-card
        .getPrimaryValue=${getPrimaryValue}
    ></story-ak-status-rollup-card>`;

const Template: Story = {
    render: ({ groups }) => render(() => Promise.resolve(groups)),
};

export const AllOk: Story = {
    ...Template,
    args: {
        groups: [
            { label: "Alpha", detail: "3 items", counts: { ok: 3 } },
            { label: "Beta", detail: "5 items", counts: { ok: 5 } },
        ],
    },
};

export const Mixed: Story = {
    ...Template,
    args: {
        groups: [
            { label: "Alpha", detail: "3 items", counts: { ok: 3 } },
            { label: "Beta", detail: "6 items", counts: { ok: 3, degraded: 2, down: 1 } },
            { label: "Gamma", detail: "2 items", counts: { down: 2 } },
        ],
    },
};

// A group whose counts sum to zero is left out of the per-group list.
export const ZeroCountGroupHidden: Story = {
    ...Template,
    args: {
        groups: [
            { label: "Alpha", detail: "4 items", counts: { ok: 4 } },
            { label: "Empty", detail: "0 items", counts: { ok: 0, down: 0 } },
        ],
    },
};

export const LongDetailTruncates: Story = {
    ...Template,
    args: {
        groups: [
            {
                label: "Alpha",
                detail: "12 items across several regions, clusters, and deployment targets",
                counts: { ok: 10, degraded: 2 },
            },
        ],
    },
};

export const Empty: Story = { ...Template, args: { groups: [] } };

export const Loading: Story = { render: () => render(() => new Promise(() => {})) };

export const Failed: Story = {
    render: () => render(() => Promise.reject(new Error("Connection refused"))),
};
