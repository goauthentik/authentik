/**
 * @file Storybook stories for the default Bookmark component implementation
 */

import "../ak-bookmark";
import { akBookmark, type BookmarkProps, bookmarkStates } from "../ak-bookmark";

import { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

const meta: Meta<BookmarkProps> = {
    title: "Elements / <ak-bookmark>",
    component: "ak-bookmark",
    tags: ["autodocs"],
    parameters: {
        docs: {
            description: {
                component: `
Shows if the current page can be bookmarked; filled in when the page *is* bookmarked.
        `,
            },
        },
    },
    argTypes: {
        state: {
            options: bookmarkStates,
            control: { type: "select" },
            description: "Which glyph to show, if any",
            table: {
                type: { summary: "string" },
                defaultValue: { summary: "hidden" },
            },
        },
    },
    args: {
        state: "unmarked",
    },
    render: (args) => html`<h1>A Very Important Object! ${akBookmark(args)}</h1>`,
};

export default meta;

type Story = StoryObj<BookmarkProps>;

export const Unmarked: Story = {};

export const Marked: Story = {
    args: { state: "marked" },
};

export const Hidden: Story = {
    args: { state: "hidden" },
};
