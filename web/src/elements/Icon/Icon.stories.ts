/**
 * @file Storybook stories for the `ak-i` Icon element
 */

import "#elements/ak-i";
import Awesome from "./essentials/ak-fa7-actions.json" with { type: "json" };
import Patternfly from "./essentials/patternfly-icons.json" with { type: "json" };
import { akIcon, type IconProps } from "./Icon.builder";
import { type IconEffect, iconEffects, iconVariants, iconSizes } from "./Icon.component";
import { iconRegistry } from "./IconRegistry";

import type { IconifyIcon, IconifyJSON } from "@iconify/types";
import { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

const iconNames = [
    ...Object.keys(Awesome.icons),
    ...Object.keys(Awesome.aliases),
    ...Object.keys(Patternfly.icons),
    ...Object.keys(Patternfly.aliases),
].sort();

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
        size: {
            options: [undefined, ...iconSizes],
            control: { type: "select" },
            description: "Size modifier. Unset means 1em, following the surrounding font size",
        },
        variant: {
            options: [undefined, ...iconVariants],
            control: { type: "select" },
            description: "Variant color. Unset inherits the text color",
        },
        effect: {
            options: [undefined, ...iconEffects],
            control: { type: "select" },
            description: "Animation effect. Reduced motion stops all but `spin`, which slows",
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
    },
};

export default meta;

type Story = StoryObj<IconProps>;

const describe = (story: string) => ({ docs: { description: { story } } });

export const Basic: Story = {
    parameters: describe("A single icon. Use the controls to try each property."),
    render: (args) => html` <div style="padding: 2rem; font-size: 2rem;">${akIcon(args)}</div> `,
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

export const Sizes: Story = {
    parameters: describe(
        "`size` sets the icon box from PatternFly's icon sizes, independent of the surrounding `font-size`. Unset, the icon is 1em.",
    ),
    render: () => html`
        <div style="padding: 2rem; display: flex; align-items: end; gap: 2rem;">
            ${([undefined, ...iconSizes] as const).map(
                (size) => html`
                    <figure style="margin: 0; text-align: center;">
                        ${akIcon({ icon: "action.edit", size })}
                        <figcaption><code>${size ?? "unset"}</code></figcaption>
                    </figure>
                `,
            )}
        </div>
    `,
};

export const Variants: Story = {
    parameters: describe(
        "`variant` colors the icon from PatternFly's status colors. Unset, the icon inherits the text color.",
    ),
    render: () => html`
        <div style="padding: 2rem; font-size: 2rem; display: flex; gap: 2rem;">
            ${([undefined, ...iconVariants] as const).map(
                (variant) => html`
                    <figure style="margin: 0; text-align: center;">
                        ${akIcon({ icon: "action.test", variant })}
                        <figcaption style="font-size: 0.875rem;">
                            <code>${variant ?? "unset"}</code>
                        </figcaption>
                    </figure>
                `,
            )}
        </div>
    `,
};

export const Alignment: Story = {
    parameters: describe(
        "Icons drop 0.125em below the baseline so they center on capitals, beside text or alone in a button. Set `--ak-c-icon--VerticalAlign` to override.",
    ),
    render: () => html`
        <div style="padding: 2rem; font-size: 1.5rem; display: grid; gap: 1rem;">
            <p><ak-i icon="action.download"></ak-i> Download</p>
            <p style="--ak-c-icon--VerticalAlign: baseline">
                <ak-i icon="action.download"></ak-i> Download (on the baseline)
            </p>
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

const iconAnimationPairs: [string, IconEffect][] = [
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
    parameters: describe(
        "The `effect` property animates the icon. Under `prefers-reduced-motion`, every effect stops except `spin`, which runs at half speed.",
    ),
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

export const TunedEffects: Story = {
    parameters: describe(
        "Each effect reads `--ak-c-icon--m-<effect>--*` tokens, and every effect reads `--ak-c-icon--AnimationDelay`, `--ak-c-icon--AnimationDirection`, and `--ak-c-icon--AnimationIterationCount`. These override them on single icons: a fast spin, a bigger beat, a higher bounce, and a shake that plays once. Reload the story to replay it.",
    ),
    render: () => html`
        <div style="padding: 2rem; font-size: 2rem; display: flex; gap: 2.5rem;">
            ${akIcon({
                icon: "action.import",
                effect: "spin",
                style: "--ak-c-icon--m-spin--AnimationDuration: 0.5s;",
            })}
            ${akIcon({
                icon: "action.test",
                effect: "beat",
                style: "--ak-c-icon--m-beat--Scale: 1.6;",
            })}
            ${akIcon({
                icon: "action.download",
                effect: "bounce",
                style: "--ak-c-icon--m-bounce--JumpHeight: 1em;",
            })}
            ${akIcon({
                icon: "action.reveal",
                effect: "shake",
                style: "--ak-c-icon--AnimationIterationCount: 1;",
            })}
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

const Skull = `<g>
	<path style="fill:#030104;" d="M227.284,207.911l-11.56-1.894c-4.408-0.619-8.66,2.893-9.666,7.667l-0.999,4.767l-27.899-7.528
		c1.885-4.276,2.762-10.551,2.884-15.827l25.634-8.672l1.886,5.027c2.122,4.402,6.532,7.541,10.798,6.154l11.176-3.645
		c4.395-1.51,6.541-6.413,5.029-11.299l-9.416-29.02c-1.51-4.9-6.405-7.416-10.801-6.033l-11.196,3.641
		c-4.396,1.389-6.774,6.529-5.141,11.312l1.261,5.282l-13.831,4.394c-0.741-11.435,7.42-26.011,16.343-31.536V54.529
		c0-26.244-33.916-57.782-73.75-54.258C88.228-3.253,54.312,28.285,54.312,54.529v86.172c8.908,5.525,17.081,20.102,16.336,31.536
		l-13.825-4.394l1.26-5.282c1.637-4.782-0.759-9.923-5.154-11.312l-11.183-3.641c-4.395-1.383-9.292,1.133-10.799,6.033
		l-9.417,29.02c-1.508,4.886,0.626,9.789,5.029,11.299l11.176,3.645c4.268,1.387,8.663-1.752,10.8-6.154l1.886-5.027l25.632,8.672
		c0.738,5.654,0.999,11.551,2.873,15.827l-27.887,7.528l-0.999-4.767c-1.004-4.774-5.275-8.286-9.67-7.667l-11.557,1.894
		c-4.52,0.625-7.54,5.397-6.767,10.422l4.875,30.019c0.768,5.028,5.162,8.292,9.683,7.67l11.679-1.892
		c4.159-0.62,7.667-5.899,6.775-10.3l-0.987-5.152l34.033-8.667c14.435,9.045,66.441,8.543,79.891,0l34.033,8.667l-1,5.152
		c-0.891,4.4,2.65,9.68,6.787,10.3l11.678,1.892c4.513,0.622,8.921-2.642,9.686-7.67l4.888-30.019
		C234.822,213.309,231.805,208.536,227.284,207.911z M101.289,195.466h-10.29v-15.57h10.29V195.466z M101.289,174.494h-10.29v-15.58
		h10.29V174.494z M94.499,121.358c-8.663,0-15.688-7.034-15.688-15.698c0-8.665,7.025-15.704,15.688-15.704
		c8.667,0,15.713,7.04,15.713,15.704C110.212,114.323,103.166,121.358,94.499,121.358z M122.005,195.466h-10.291v-15.57h10.291
		V195.466z M122.005,174.494h-10.291v-15.58h10.291V174.494z M115.475,148.996l12.56-24.994l12.44,24.994H115.475z M144.369,195.466
		H134.07v-15.57h10.299V195.466z M144.369,174.494H134.07v-15.58h10.299V174.494z M165.117,195.466h-10.308v-15.57h10.308V195.466z
		 M165.117,174.494h-10.308v-15.58h10.308V174.494z M161.576,121.358c-8.661,0-15.704-7.034-15.704-15.698
		c0-8.665,7.043-15.704,15.704-15.704c8.678,0,15.709,7.04,15.709,15.704C177.285,114.323,170.254,121.358,161.576,121.358z"/>
</g>`;

const Cat = `<g>
	<g>
		<path d="M455.386,286.131c-22.399-0.839-45.857,1.434-67.019,9.109c-21.468,7.784-49.726,28.455-39.183,55.167
			c4.731,11.979,16.975,19.721,31.19,19.721c5.13,0,10.213-0.982,15.111-2.914c18.924-7.473,28.94-27.164,22.33-43.902
			c-1.562-3.949-3.938-7.432-6.929-10.334c11.515-2.898,25.904-4.686,43.647-4.02c6.281,0.213,11.602-4.685,11.839-10.989
			C466.611,291.666,461.689,286.368,455.386,286.131z M384.7,339.899c-1.428,0.566-2.926,0.861-4.325,0.861
			c-2.458,0-3.73-0.885-3.875-1.139c-0.162-0.654,1.255-4.002,5.801-5.795c1.428-0.568,2.926-0.863,4.325-0.863
			c2.453,0,3.73,0.885,3.875,1.146C390.663,334.757,389.246,338.101,384.7,339.899z"/>
		<path d="M223.592,295.24c-21.167-7.675-44.619-9.954-67.018-9.109c-6.304,0.237-11.226,5.535-10.989,11.838
			c0.237,6.304,5.558,11.196,11.839,10.989c17.744-0.672,32.132,1.121,43.647,4.02c-2.99,2.902-5.373,6.385-6.929,10.334
			c-6.61,16.738,3.412,36.436,22.33,43.902c4.899,1.938,9.982,2.914,15.112,2.914c14.215,0,26.459-7.742,31.19-19.721
			C273.324,323.694,245.06,303.024,223.592,295.24z M235.46,339.622c-0.145,0.26-1.417,1.139-3.875,1.139
			c-1.399,0-2.897-0.301-4.326-0.861c-4.545-1.799-5.962-5.143-5.801-5.795c0.145-0.26,1.417-1.146,3.875-1.146
			c1.399,0,2.897,0.301,4.326,0.863C234.205,335.62,235.622,338.962,235.46,339.622z"/>
		<path d="M228.259,177.368c0,0,12.406-41.114-18.738-62.652c-3.209-2.221-49.835,51.507-45.92,101.481
			C163.601,216.204,202.807,186.182,228.259,177.368z"/>
		<path d="M448.358,216.204c3.915-49.975-42.71-103.702-45.92-101.481c-31.144,21.537-18.738,62.651-18.738,62.651
			C409.152,186.182,448.358,216.204,448.358,216.204z"/>
		<path d="M612,277.779l-13.383-1.66c-0.503-0.063-50.767-6.998-84.067-46.603c-3.471-4.129-7.184-8.195-11.075-12.134
			c-0.439-33.787-11.596-118.716-106.964-163.838l-7.976-3.777l-7.079,5.274c-1.758,1.313-40.172,30.618-45.799,90.019h-59.332
			c-5.563-60.622-44.301-88.938-46.07-90.204l-7.016-5.002l-7.79,3.684c-95.363,45.128-106.524,130.057-106.964,163.844
			c-3.893,3.938-7.605,8.004-11.081,12.134c-33.301,39.604-83.559,46.539-84.027,46.597L0,277.774l0.515,13.475
			c2.788,72.812,27.066,132.861,72.148,178.562c-3.707,1.521-7.385,3.123-11.017,4.818c-5.714,2.672-8.184,9.467-5.512,15.182
			c1.938,4.152,6.055,6.586,10.358,6.586c1.62,0,3.262-0.346,4.829-1.074c6.559-3.066,13.308-5.807,20.138-8.271
			c31.548,26.164,70.586,46.064,116.374,59.297c31.138,10.537,64.161,15.883,98.15,15.883c33.989,0,67.013-5.346,98.15-15.883
			c45.793-13.227,84.831-33.133,116.374-59.291c6.83,2.465,13.579,5.205,20.138,8.27c1.567,0.73,3.21,1.076,4.829,1.076
			c4.297,0,8.415-2.439,10.358-6.586c2.672-5.715,0.202-12.51-5.512-15.182c-3.633-1.695-7.311-3.297-11.018-4.818
			c45.081-45.701,69.36-105.756,72.147-178.562L612,277.779z M395.672,518.229l-0.659,0.209
			c-28.188,9.578-58.141,14.436-89.036,14.436c-30.889,0-60.847-4.857-89.03-14.436l-0.66-0.209
			c-34.347-9.895-64.404-23.77-89.805-41.42c36.436-8.502,70.454-10.531,86.63-10.994c9.786,20.121,30.796,34.064,55.093,34.064
			c8.559,0,16.818-1.695,24.568-5.037c3.69-0.949,7.698-3.158,13.082-6.559c0.029-0.018,0.058-0.035,0.087-0.053
			c0.029,0.018,0.058,0.035,0.081,0.053c5.39,3.4,9.392,5.609,13.088,6.559c7.749,3.342,16.008,5.037,24.567,5.037
			c24.296,0,45.313-13.949,55.099-34.07c16.142,0.451,50.188,2.457,86.711,10.988C460.087,494.454,430.025,508.335,395.672,518.229z
			 M516.678,450.929c-2.787,2.764-5.662,5.465-8.617,8.098c-41.392-11.902-81.881-15.096-103.5-15.922
			c0.041-0.902,0.063-1.805,0.063-2.719c0-3.412-0.306-6.789-0.885-10.098c20.288-4.969,61.715-12.828,98.867-5.604
			c6.188,1.197,12.187-2.84,13.389-9.035c1.203-6.193-2.839-12.186-9.033-13.389c-43.647-8.484-90.632,1.135-111.638,6.553
			c-0.525-0.82-1.069-1.637-1.642-2.434c-6.923-9.682-16.518-17.074-27.749-21.377l-5.136,13.412l-5.136,13.406
			c12.296,4.707,20.242,15.928,20.242,28.576c0,16.969-14.459,30.768-32.231,30.768c-4.996,0-9.785-1.059-14.227-3.152l-3.91-1.838
			l-0.497,0.068c-2.678-1.533-7.05-4.332-10.891-7.01l-0.295-0.201l17.825-17.826c6.147-6.146,1.793-16.666-6.905-16.666h-37.679
			c-8.698,0-13.053,10.514-6.905,16.666l17.824,17.826l-0.289,0.201c-3.846,2.678-8.218,5.482-10.896,7.016l-0.498-0.068
			l-3.909,1.838c-4.442,2.094-9.225,3.152-14.228,3.152c-17.772,0-32.231-13.805-32.231-30.768c0-12.648,7.947-23.863,20.242-28.576
			l-5.136-13.406l-5.136-13.412c-11.231,4.303-20.826,11.695-27.749,21.377c-0.567,0.791-1.105,1.602-1.631,2.416
			c-21.035-5.418-67.967-15.008-111.574-6.535c-6.194,1.203-10.237,7.201-9.034,13.389c1.203,6.195,7.2,10.236,13.389,9.035
			c37.112-7.213,78.481,0.617,98.798,5.586c-0.578,3.32-0.885,6.697-0.885,10.115c0,0.914,0.023,1.816,0.063,2.719
			c-21.636,0.826-62.079,4.031-103.424,15.916c-2.956-2.639-5.83-5.334-8.618-8.098c-38.274-37.957-60.009-87.826-64.693-148.373
			c20.439-5.095,59.726-18.952,89.308-54.139c4.118-4.898,8.646-9.705,13.452-14.279l4.737-4.511l-0.185-6.541
			c-0.359-12.539,0.792-37.667,12.457-65.081c13.406-31.485,36.604-56.198,69.037-73.571c3.164,3.268,7.166,7.952,11.127,14.077
			c11.353,17.547,17.107,38.147,17.107,61.235v14.684h116.72v-14.684c0-22.613,5.784-43.092,17.194-60.865
			c3.979-6.2,8.004-10.994,11.191-14.366c32.352,17.368,55.509,42.057,68.892,73.496c11.671,27.408,12.815,52.537,12.457,65.081
			l-0.185,6.542l4.736,4.511c4.806,4.575,9.329,9.381,13.452,14.279c29.582,35.186,68.869,49.043,89.308,54.139
			C576.698,363.103,554.964,412.972,516.678,450.929z"/>
	</g>
</g>
`;

const demoCatalog: IconifyJSON = {
    prefix: "demo",
    width: 24,
    height: 24,
    icons: {
        "demo-skull": { body: Skull, width: 256, height: 256 },
        "demo-cat": { body: Cat, width: 600, height: 600 },
    },
    aliases: {
        "demo.status": { parent: "demo-skull" },
    },
};

export const CustomCatalog: Story = {
    parameters: describe(
        "`iconRegistry.addCatalog()` adds a catalog at runtime. Catalogs are scanned most-recent-to-oldest, and updated icons are re-rendered if they're overriden." +
            " Vectors and icons by SVGRepo (https://www.svgrepo.com) [Attribution as requested]",
    ),
    beforeEach() {
        iconRegistry.addCatalog(demoCatalog);

        return () => iconRegistry.reset();
    },
    render: () => html`
        <div style="padding: 2rem; font-size: 2rem; display: flex; gap: 1.5rem;">
            <ak-i icon="demo-skull"></ak-i>
            <ak-i icon="demo-cat"></ak-i>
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
