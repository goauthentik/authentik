import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { expect, test } from "vitest";

const bin = fileURLToPath(new URL("../src/cli/main.ts", import.meta.url));
const cwd = fileURLToPath(new URL("./fixtures/cli-project/", import.meta.url));

function run(...args: string[]) {
    return spawnSync(process.execPath, [bin, ...args], {
        cwd,
        encoding: "utf8",
        env: { ...process.env, NO_COLOR: "1" },
    });
}

test("reports diagnostics from a tsconfig project and fails", () => {
    const { status, stdout } = run("src", "--format", "list");

    expect(stdout).toContain("no-nullable-attribute-binding");
    // `my-global-attribute` comes from the tsconfig plugin options.
    expect(stdout).not.toContain("my-global-attribute");
    expect(stdout).toContain("1 problem in 1 file (1 error, 0 warnings)");
    expect(status).toBe(1);
});

test("rule overrides from the command line", () => {
    const { status, stdout } = run(
        "src",
        "--rules.no-nullable-attribute-binding",
        "off",
        "--rules.no-incompatible-type-binding=off",
    );

    expect(stdout).toContain("Found 0 problems in 1 file");
    expect(status).toBe(0);
});
