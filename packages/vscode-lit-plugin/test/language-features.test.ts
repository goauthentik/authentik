/**
 * @file LSP conversion of completions, hover, definitions, renames and folding.
 */

import {
    toCompletionItem,
    toFoldingRanges,
    toHover,
    toLocationLinks,
    toWorkspaceEdit,
} from "#core/language-features";
import { LineMap } from "#core/positions";
import { LitLanguageService } from "#core/service";
import { createWorkspace, HTML_TAG } from "#test/helpers";

import { makeSourceFileRange } from "@goauthentik/lit-analyzer";

import { describe, expect, it } from "vitest";

const range = (start: number, end: number) => makeSourceFileRange({ start, end });

describe("LSP conversion", () => {
    const lineMap = new LineMap("first\nsecond line\nthird");

    it("converts a completion with a replacement range and markdown documentation", () => {
        expect(
            toCompletionItem(
                {
                    name: ".size",
                    insert: ".size",
                    kind: "member",
                    importance: "high",
                    range: range(6, 9),
                    documentation: () => "The size.",
                },
                lineMap,
            ),
        ).toEqual({
            label: ".size",
            kind: 5,
            sortText: "0.size",
            textEdit: {
                range: { start: { line: 1, character: 0 }, end: { line: 1, character: 3 } },
                newText: ".size",
            },
            documentation: { kind: "markdown", value: "The size." },
        });
    });

    it("marks snippets and colors, and inserts at the cursor without a range", () => {
        expect(
            toCompletionItem(
                {
                    name: "red",
                    insert: "red: $0",
                    snippet: true,
                    kind: "constElement",
                    kindModifiers: "color",
                    sortText: "a",
                },
                lineMap,
            ),
        ).toEqual({
            label: "red",
            kind: 16,
            sortText: "a",
            insertText: "red: $0",
            insertTextFormat: 2,
        });
    });

    it("renders hover as a code block followed by markdown", () => {
        expect(
            toHover(
                { range: range(0, 5), primaryInfo: "<my-element>", secondaryInfo: "Docs" },
                lineMap,
            ),
        ).toEqual({
            contents: { kind: "markdown", value: "```typescript\n<my-element>\n```\n\nDocs" },
            range: { start: { line: 0, character: 0 }, end: { line: 0, character: 5 } },
        });
    });

    it("links definitions from the origin range to each resolvable target", () => {
        const target = new LineMap("class MyElement {}");
        const links = toLocationLinks(
            {
                fromRange: range(0, 5),
                targets: [
                    { fileName: "/a.ts", range: range(6, 15) },
                    { fileName: "/missing.ts", range: range(0, 1) },
                ],
            },
            lineMap,
            (fileName) =>
                fileName === "/a.ts" ? { uri: "file:///a.ts", lineMap: target } : undefined,
        );
        const targetRange = { start: { line: 0, character: 6 }, end: { line: 0, character: 15 } };

        expect(links).toEqual([
            {
                originSelectionRange: {
                    start: { line: 0, character: 0 },
                    end: { line: 0, character: 5 },
                },
                targetUri: "file:///a.ts",
                targetRange,
                targetSelectionRange: targetRange,
            },
        ]);
    });

    it("groups rename edits by document", () => {
        const edit = toWorkspaceEdit(
            [
                { fileName: "/a.ts", range: range(0, 5) },
                { fileName: "/a.ts", range: range(6, 8) },
            ],
            "new-name",
            () => ({ uri: "file:///a.ts", lineMap }),
        );

        expect(edit.changes?.["file:///a.ts"]?.map(({ newText }) => newText)).toEqual([
            "new-name",
            "new-name",
        ]);
    });

    it("drops folding spans within one line", () => {
        expect(
            toFoldingRanges(
                [
                    { location: range(0, 12), bannerText: "ul", kind: "code" },
                    { location: range(6, 8), bannerText: "li", kind: "code" },
                ],
                lineMap,
            ),
        ).toEqual([{ startLine: 0, endLine: 1 }]);
    });
});

const ELEMENT = `/**
 * A test element.
 */
export class MyElement extends HTMLElement {
    static properties = { size: { type: String } };

    /** The size. */
    size = "small";
}
customElements.define("my-element", MyElement);
`;

const USAGE = `${HTML_TAG}import "./element.ts";
export const template = html\`
    <my-element .size=\${"large"}>
        <span>text</span>
    </my-element>
\`;
const value = 1;
`;

describe("LitLanguageService editor features", () => {
    function setup() {
        const workspace = createWorkspace({ "element.ts": ELEMENT, "usage.ts": USAGE });
        const snapshot = workspace.snapshot();
        const service = new LitLanguageService(() => ({ snapshot, changed: false }));
        const lineMap = new LineMap(USAGE);
        const at = (needle: string, delta = 1) => lineMap.positionAt(USAGE.indexOf(needle) + delta);

        return { workspace, service, uri: workspace.uri("usage.ts"), at };
    }

    it("completes properties inside a template and returns null outside", () => {
        const { service, uri, at } = setup();
        const labels = service.getCompletions(uri, at(".size", 2))?.map(({ label }) => label);

        expect(labels).toContain(".size");
        expect(service.getCompletions(uri, at("const value", 3))).toBeNull();
    });

    it("hovers a tag", () => {
        const { service, uri, at } = setup();
        const hover = service.getHover(uri, at("<my-element", 3));

        expect(hover?.contents).toMatchObject({
            value: expect.stringContaining("A test element."),
        });
    });

    it("jumps to the element class in another file", () => {
        const { service, workspace, uri, at } = setup();
        const [link] = service.getDefinition(uri, at("<my-element", 3))!;
        const classAt = new LineMap(ELEMENT).positionAt(ELEMENT.indexOf("MyElement"));

        expect(link).toMatchObject({
            targetUri: workspace.uri("element.ts"),
            targetSelectionRange: { start: classAt },
        });
    });

    it("renames a tag in every template and its definition", () => {
        const { service, workspace, uri, at } = setup();

        expect(service.prepareRename(uri, at("<my-element", 3))).toMatchObject({
            placeholder: "my-element",
        });

        const edit = service.rename(uri, at("<my-element", 3), "your-element")!;

        expect(edit.changes?.[uri]).toHaveLength(2);
        expect(edit.changes?.[workspace.uri("element.ts")]).toHaveLength(1);
    });

    it("folds elements spanning lines", () => {
        const { service, uri } = setup();

        expect(service.getFoldingRanges(uri)).toEqual([{ startLine: 3, endLine: 4 }]);
    });
});
