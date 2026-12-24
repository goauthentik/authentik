/**
 * @import { Preview } from "@storybook/web-components-vite";
 * @file Storybook preview configuration.
 */

import "@goauthentik/fonts/faces.css";
import "@goauthentik/fonts/icons.css";
import "@goauthentik/theme/index.css";
import "./theme-gaps.css";
import "../src/Divider/Divider.root.css";
import "../src/Label/Label.root.css";
import "../src/Progress/Progress.root.css";
import "../src/StructuredView/StructuredView.root.css";
import "./preview.css";

/**
 * @satisfies {Preview}
 */
const preview = {
    tags: ["autodocs"],

    globalTypes: {
        theme: {
            description: "authentik color scheme",
            toolbar: {
                title: "Theme",
                icon: "mirror",
                items: [
                    { value: "light", title: "Light", icon: "sun" },
                    { value: "dark", title: "Dark", icon: "moon" },
                ],
                dynamicTitle: true,
            },
        },
    },

    initialGlobals: {
        theme: matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light",
    },

    decorators: [
        // The theme and the `.root.css` files key their dark rules on this attribute.
        (story, { globals }) => {
            document.documentElement.dataset.theme = globals.theme;

            return story();
        },
    ],
};

export default preview;
