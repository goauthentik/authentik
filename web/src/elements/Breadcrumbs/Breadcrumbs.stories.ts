/**
 * @file Storybook stories for the default Breadcrumbs component implementation
 */

import "#elements/ak-breadcrumbs";
import { akBreadcrumbs, type BreadcrumbsProps } from "#elements/ak-breadcrumbs";

import type { Meta, StoryObj } from "@storybook/web-components";

const meta: Meta<BreadcrumbsProps> = {
    title: "Elements / <ak-breadcrumbs>",
    component: "ak-breadcrumbs",
    tags: ["autodocs"],
    parameters: {
        docs: {
            description: {
                component: /* md */ `
# Breadcrumbs

Each entry is a \`{ label, path }\` pair. Entries with a \`path\` render as links; entries whose
\`path\` is \`null\` (such as a sidebar group, which has no page of its own) render as plain text.
The last entry is never linked, and is marked \`aria-current="page"\`. An empty or \`null\` list
renders nothing.

## Usage

\`\`\`Typescript
import "#elements/ak-breadcrumbs";
\`\`\`

\`\`\`html
<ak-breadcrumbs .entries=\${[{ label: "Users", path: "#/identity/users" }]}></ak-breadcrumbs>
\`\`\`
`,
            },
        },
    },
    argTypes: {
        entries: {
            control: "object",
            description: "The trail, from the outermost entry to the current page",
        },
    },
    render: (args) => akBreadcrumbs(args),
};

export default meta;

type Story = StoryObj<BreadcrumbsProps>;

export const Basic: Story = {
    args: {
        entries: [
            { label: "Directory", path: null },
            { label: "Users", path: "#/identity/users" },
            { label: "akadmin", path: "#/identity/users/1" },
        ],
    },
};

export const EndingInATab: Story = {
    args: {
        entries: [
            { label: "Applications", path: "#/core/applications" },
            { label: "Grafana", path: "#/core/applications/grafana" },
            { label: "Policy / Group / User Bindings", path: null },
        ],
    },
};

export const SingleEntry: Story = {
    args: {
        entries: [{ label: "Overview", path: "#/administration/overview" }],
    },
};

export const Empty: Story = {
    args: {
        entries: [],
    },
};
