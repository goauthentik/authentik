/**
 * @import { StorybookConfig } from "@storybook/web-components-vite";
 * @file Storybook configuration.
 */

/**
 * @satisfies {StorybookConfig}
 */
const config = {
    stories: ["../src/**/*.stories.ts"],
    addons: ["@storybook/addon-docs"],
    framework: "@storybook/web-components-vite",
    features: {
        // The theme toolbar sets the background, via `preview.css`.
        backgrounds: false,
    },
};

export default config;
