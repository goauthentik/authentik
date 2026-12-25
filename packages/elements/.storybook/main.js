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
        // We set the background in preview.js
        backgrounds: false,
    },
};

export default config;
