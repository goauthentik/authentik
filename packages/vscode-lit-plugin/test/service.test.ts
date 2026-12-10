/**
 * @file Diagnostics and quick fixes from an in-memory snapshot.
 */

import { LineMap } from "#core/positions";
import { LitLanguageService } from "#core/service";
import { mergeSettings } from "#core/settings";
import { createWorkspace, HTML_TAG } from "#test/helpers";

import { describe, expect, it } from "vitest";

const RULE = "no-boolean-in-attribute-binding";

const SOURCE = `${HTML_TAG}const label = "Grüße 😀";
const flag: boolean = Math.random() > 0.5;

export const template = html\`
    <p>\${label}</p>
    <input
        maxlength="\${flag}"
    />
\`;
`;

function setup(settings = {}) {
    const workspace = createWorkspace({ "element.ts": SOURCE });
    const snapshot = workspace.snapshot();
    const service = new LitLanguageService(() => ({ snapshot, changed: false }), settings);

    return { workspace, service, uri: workspace.uri("element.ts") };
}

describe("LitLanguageService", () => {
    it("reports a diagnostic at the right position in a multi-line template", () => {
        const { service, uri } = setup();
        const diagnostics = service.getDiagnostics(uri);

        expect(diagnostics).toHaveLength(1);

        const [diagnostic] = diagnostics;
        const offset = SOURCE.indexOf("maxlength=");
        const expected = new LineMap(SOURCE).positionAt(offset);

        expect(diagnostic).toMatchObject({
            source: "lit-plugin",
            code: RULE,
            severity: 1,
            range: {
                start: expected,
                end: { line: expected.line, character: expected.character + "maxlength".length },
            },
        });
        // The non-ASCII line comes before the template; lines would drift if offsets were bytes.
        expect(SOURCE.split("\n")[diagnostic!.range.start.line]).toContain("maxlength=");
    });

    it("offers a quick fix as a workspace edit", () => {
        const { service, uri } = setup();
        const [diagnostic] = service.getDiagnostics(uri);
        const actions = service.getCodeActions(uri, diagnostic!.range);

        expect(actions).toEqual([
            {
                title: "Change to '?maxlength'",
                kind: "quickfix",
                diagnostics: [diagnostic],
                edit: { changes: { [uri]: [{ range: diagnostic!.range, newText: "?maxlength" }] } },
            },
        ]);
    });

    it("returns no code actions outside the diagnostic range", () => {
        const { service, uri } = setup();
        const range = { start: { line: 0, character: 0 }, end: { line: 0, character: 1 } };

        expect(service.getCodeActions(uri, range)).toEqual([]);
    });

    it("honors a rule disabled in settings", () => {
        const { service, uri } = setup({ rules: { [RULE]: "off" } });
        const codes = service.getDiagnostics(uri).map((diagnostic) => diagnostic.code);

        expect(codes).toEqual(["no-incompatible-type-binding"]);
    });

    it("applies settings changes to later requests", () => {
        const { service, uri } = setup();

        expect(service.getDiagnostics(uri)).toHaveLength(1);

        service.configure({ disable: true });

        expect(service.getDiagnostics(uri)).toEqual([]);
    });

    it("ignores files outside every project", () => {
        const { service, workspace } = setup();

        expect(service.getDiagnostics(workspace.uri("missing.ts"))).toEqual([]);
    });
});

describe("mergeSettings", () => {
    it("layers editor settings over tsconfig options, per rule", () => {
        expect(
            mergeSettings(
                { strict: true, rules: { "no-unknown-tag-name": "error", [RULE]: "warn" } },
                { rules: { [RULE]: "off" } },
                "/project",
            ),
        ).toEqual({
            cwd: "/project",
            strict: true,
            rules: { "no-unknown-tag-name": "error", [RULE]: "off" },
        });
    });
});
