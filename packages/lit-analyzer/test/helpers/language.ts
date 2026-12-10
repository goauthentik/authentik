/**
 * @file Runs editor features at a cursor marked with `‸` in the entry file.
 */

import { LitAnalyzer } from "#analyzer";
import type { LitAnalyzerUserConfig } from "#config";
import { compileFiles, type TestFile } from "#test/helpers/compile";

import type { SourceFile } from "typescript/ast";

export const CURSOR = "‸";

export interface CursorSetup {
    analyzer: LitAnalyzer;
    sourceFile: SourceFile;
    position: number;
    /**
     * Source text of a range in the entry file.
     */
    textOf(range: { start: number; end: number }): string;
}

/**
 * Compiles `files`; the entry is the last file, and its `‸` marks the cursor.
 */
export function atCursor(
    files: readonly (TestFile | string)[],
    config: LitAnalyzerUserConfig = {},
): CursorSetup {
    const entry = files.at(-1)!;
    const entryText = typeof entry === "string" ? entry : entry.text;
    const position = entryText.indexOf(CURSOR);

    if (position === -1) throw new Error("No cursor marker in the entry file");

    const text = entryText.replace(CURSOR, "");
    const input = files.map((file, index) => {
        if (index !== files.length - 1) return file;

        return typeof file === "string" ? { text, entry: true } : { ...file, text, entry: true };
    });
    const { program, sourceFile } = compileFiles(input);
    const analyzer = new LitAnalyzer({ program, checker: program.getProject().checker, config });

    return {
        analyzer,
        sourceFile,
        position,
        textOf: ({ start, end }) => text.slice(start, end),
    };
}

export const ELEMENT: TestFile = {
    fileName: "my-element.ts",
    text: `
/**
 * A test element.
 * @slot header - The header.
 * @fires my-change - Fired on change.
 * @cssprop --my-color - The text color.
 * @csspart label - The label.
 */
export class MyElement extends HTMLElement {
    /**
     * The size.
     */
    @property({ type: String }) size: "small" | "large" = "small";
    @property({ type: Boolean }) open = false;
    /**
     * A plain property.
     */
    value = 1;
}
customElements.define("my-element", MyElement);
`,
};
