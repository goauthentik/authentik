/**
 * @file Storybook stories for the default TreeView component implementation
 */

import "../ak-treeview";
import { akTreeView, type TreeViewProps } from "../ak-treeview";

import { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

const paths = [
    "users",
    "users/admins",
    "users/admins/breakglass",
    "users/staff",
    "users/staff/engineering",
    "users/staff/engineering/web",
    "users/staff/sales",
    "goauthentik.io/sources/ldap",
    "goauthentik.io/sources/saml",
];

const meta: Meta<TreeViewProps> = {
    title: "Elements / <ak-treeview>",
    component: "ak-treeview",
    tags: ["autodocs"],
    argTypes: {
        label: { control: "text", description: "Accessible name for the tree" },
        defaultActivePath: {
            control: "text",
            description: "Path of the node to select, and open the way to, on load",
        },
    },
    args: {
        label: "User paths",
        items: paths,
    },
    render: (args) => html`<div style="max-width: 24rem">${akTreeView(args)}</div>`,
};

export default meta;

type Story = StoryObj<TreeViewProps>;

export const Default: Story = {};

export const WithActivePath: Story = {
    args: { defaultActivePath: "users/staff/engineering/web" },
};

export const Flat: Story = {
    args: { items: ["Rachel", "Ross", "Monica", "Chandler", "Phoebe", "Joey"] },
};
