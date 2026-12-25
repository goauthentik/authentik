/**
 * @file Vitest configuration. The element tests need a real DOM, so they all run in Chromium.
 */

import { playwright } from "@vitest/browser-playwright";
import { defineConfig } from "vitest/config";

export default defineConfig({
    test: {
        include: ["src/**/*.browser.test.ts"],
        name: "Browser Tests",
        browser: {
            enabled: true,
            headless: true,
            provider: playwright(),
            instances: [{ browser: "chromium" }],
        },
    },
});
