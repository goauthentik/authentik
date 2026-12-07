/**
 * @file Storybook stories for the `ak-i` Icon element
 */

import "#elements/ak-i";
import Actions from "./essentials/ak-fa7-actions.json" with { type: "json" };
import { akIcon, type IconProps } from "./Icon.builder";
import { iconRegistry } from "./IconRegistry";

import type { IconifyIcon, IconifyJSON } from "@iconify/types";
import { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";

const iconNames = [...Object.keys(Actions.icons), ...Object.keys(Actions.aliases)].sort();

const meta: Meta<IconProps> = {
    title: "Elements/Icon",
    component: "ak-i",
    tags: ["autodocs"],
    parameters: {
        docs: {
            description: {
                component: `
Displays icons from any Iconify icon data package, either passed directly as an
IconifyIcon object or as a name in the global \`iconRegistry\` object.  We ship
a specific icon library that contains all the semantic icons needed to help in
navigating authentik.
`,
            },
        },
    },
    argTypes: {
        icon: {
            options: iconNames,
            control: { type: "select" },
            description: "A registry name, or an `IconifyIcon` object (property only)",
        },
        mode: {
            options: [undefined, "svg", "bg", "mask", "style"],
            control: { type: "select" },
            description: "Render mode. Unset means inline SVG, unless 'purify' requires an image",
        },
        inline: {
            control: "boolean",
            description: "Aligns the icon with the text baseline",
        },
        width: { control: "text", description: "Width; a bare number is pixels" },
        height: { control: "text", description: "Height; a bare number is pixels" },
        rotate: {
            control: "text",
            description: 'Rotation: quarter turns ("1") or degrees ("90deg")',
        },
        flip: {
            options: [undefined, "horizontal", "vertical", "horizontal,vertical"],
            control: { type: "select" },
        },
        label: {
            control: "text",
            description: "Accessible name. Unset hides the icon from assistive technology",
        },
    },
    args: {
        icon: "action.add",
        inline: false,
    },
};

export default meta;

type Story = StoryObj<IconProps>;

const describe = (story: string) => ({ docs: { description: { story } } });

export const Basic: Story = {
    parameters: describe("A single icon. Use the controls to try each property."),
    render: (args) => html`
        <div style="padding: 2rem; font-size: 2rem;">
            <ak-i
                .icon=${args.icon}
                mode=${ifDefined(args.mode)}
                ?inline=${args.inline}
                width=${ifDefined(args.width)}
                height=${ifDefined(args.height)}
                rotate=${ifDefined(args.rotate)}
                flip=${ifDefined(args.flip)}
                label=${ifDefined(args.label)}
            ></ak-i>
        </div>
    `,
};

export const Catalog: Story = {
    parameters: describe(
        "Every icon and alias in the default catalog, by the name `iconRegistry` resolves.",
    ),
    render: () => html`
        <div
            style="padding: 2rem; display: grid; gap: 1rem; grid-template-columns: repeat(auto-fill, minmax(10rem, 1fr));"
        >
            ${iconNames.map(
                (name) => html`
                    <div style="display: flex; align-items: center; gap: 0.5rem;">
                        <ak-i icon=${name} style="font-size: 1.5rem;"></ak-i>
                        <code>${name}</code>
                    </div>
                `,
            )}
        </div>
    `,
};

export const SizeAndColor: Story = {
    parameters: describe(
        "Icons inherit `font-size` and `color`. Explicit `width` or `height` override the `em` sizing; a bare number is pixels.",
    ),
    render: () => html`
        <div style="padding: 2rem; display: flex; align-items: center; gap: 1.5rem;">
            <ak-i icon="action.edit" style="font-size: 1rem;"></ak-i>
            <ak-i
                icon="action.edit"
                style="font-size: 2rem; color: var(--pf-global--primary-color--100);"
            ></ak-i>
            <ak-i
                icon="action.edit"
                style="font-size: 3rem; color: var(--pf-global--danger-color--100);"
            ></ak-i>
            <ak-i icon="action.edit" width="64"></ak-i>
            <ak-i icon="action.edit" height="4rem"></ak-i>
        </div>
    `,
};

export const Inline: Story = {
    parameters: describe(
        "The `inline` attribute shifts the icon down to sit on the text baseline.",
    ),
    render: () => html`
        <div style="padding: 2rem; font-size: 1.5rem; display: grid; gap: 1rem;">
            <p>Without inline: <ak-i icon="action.download"></ak-i> Download</p>
            <p>With inline: <ak-i icon="action.download" inline></ak-i> Download</p>
        </div>
    `,
};

export const Transforms: Story = {
    parameters: describe(
        "`rotate` takes quarter turns or degrees; `flip` takes `horizontal`, `vertical`, or both.",
    ),
    render: () => html`
        <div style="padding: 2rem; font-size: 2rem; display: flex; gap: 1.5rem;">
            <ak-i icon="action.sign-out" label="Unrotated"></ak-i>
            <ak-i icon="action.sign-out" rotate="1" label="Rotated one quarter turn"></ak-i>
            <ak-i icon="action.sign-out" rotate="180deg" label="Rotated 180 degrees"></ak-i>
            <ak-i icon="action.sign-out" flip="horizontal" label="Flipped horizontally"></ak-i>
            <ak-i icon="action.sign-out" flip="vertical" label="Flipped vertically"></ak-i>
        </div>
    `,
};

const iconAnimationPairs: [string, string][] = [
    ["action.import", "spin"],
    ["action.test", "beat"],
    ["action.permissions", "fade"],
    ["action.delete", "beat-fade"],
    ["action.edit", "flip"],
    ["action.copy", "flip-down"],
    ["action.reveal", "shake"],
    ["action.download", "bounce"],
];

export const AnimationEffects: Story = {
    parameters: {
        docs: {
            description: {
                story: "Icon component with various animation effects. Animations respect prefers-reduced-motion settings.",
            },
        },
    },
    render: () => html`
        <div
            style="padding: 2rem; display: grid; gap: 2rem; grid-template-columns: repeat(auto-fill, minmax(10rem, 1fr));"
        >
            ${iconAnimationPairs.map(
                ([name, effect]) => html`
                    <div style="display: flex; align-items: center; gap: 0.5rem;">
                        <ak-i icon=${name} effect=${effect} style="font-size: 1.5rem;"></ak-i>
                        <code>${name}: ${effect}</code>
                    </div>
                `,
            )}
        </div>
    `,
};

export const RenderModes: Story = {
    parameters: describe(
        "`svg` draws inline SVG. `mask` and `bg` draw the SVG as a CSS image; only `mask` honors `currentColor`, so the `bg` icon below ignores the purple. `style` picks `mask` or `bg` from the body. Image modes can render poorly on Safari.",
    ),
    render: () => html`
        <div
            style="padding: 2rem; font-size: 2rem; color: rebeccapurple; display: flex; gap: 2rem;"
        >
            ${(["svg", "mask", "bg", "style"] as const).map(
                (mode) => html`
                    <figure style="margin: 0; text-align: center;">
                        <ak-i icon="action.refresh" mode=${mode}></ak-i>
                        <figcaption style="font-size: 0.875rem;"><code>${mode}</code></figcaption>
                    </figure>
                `,
            )}
        </div>
    `,
};

const triangle: IconifyIcon = {
    body: '<path fill="currentColor" d="M12 2L22 20H2z"/>',
    width: 24,
    height: 24,
};

export const IconData: Story = {
    parameters: describe(
        "The `icon` property also takes an `IconifyIcon` object directly, bypassing the registry.",
    ),
    render: () => html`
        <div style="padding: 2rem; font-size: 2rem;">
            <ak-i .icon=${triangle} label="Triangle"></ak-i>
        </div>
    `,
};

const demoCatalog: IconifyJSON = {
    prefix: "demo",
    width: 24,
    height: 24,
    icons: {
        "demo-circle": { body: '<circle fill="currentColor" cx="12" cy="12" r="10"/>' },
        "demo-square": { body: '<rect fill="currentColor" x="3" y="3" width="18" height="18"/>' },
    },
    aliases: {
        "demo.status": { parent: "demo-circle" },
    },
};

export const CustomCatalog: Story = {
    parameters: describe(
        "`iconRegistry.addCatalog()` adds a catalog at runtime. Later catalogs win name collisions, and connected icons re-render when the catalogs change.",
    ),
    beforeEach() {
        iconRegistry.addCatalog(demoCatalog);

        return () => iconRegistry.reset();
    },
    render: () => html`
        <div style="padding: 2rem; font-size: 2rem; display: flex; gap: 1.5rem;">
            <ak-i icon="demo-circle"></ak-i>
            <ak-i icon="demo-square"></ak-i>
            <ak-i icon="demo.status"></ak-i>
        </div>
    `,
};

export const UnknownName: Story = {
    parameters: describe(
        "A name no catalog holds renders nothing, and the element's `status` is `failed`. The dashed box marks where the icon would be.",
    ),
    render: () => html`
        <div style="padding: 2rem; font-size: 2rem;">
            <span
                style="display: inline-block; min-width: 1em; min-height: 1em; outline: 1px dashed;"
                ><ak-i icon="action.nonexistent"></ak-i
            ></span>
        </div>
    `,
};

export const HelperFunction: Story = {
    parameters: describe("Using the `akIcon` helper function to create icons programmatically."),
    render: () => html`
        <div style="padding: 2rem; font-size: 2rem; display: flex; gap: 1.5rem;">
            ${akIcon({ icon: "action.copy" })}
            ${akIcon({ icon: "action.delete", label: "Delete", inline: true })}
            ${akIcon({ icon: triangle, rotate: "1", width: "48" })}
        </div>
    `,
};
