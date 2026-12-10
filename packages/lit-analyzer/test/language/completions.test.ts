import { ELEMENT, atCursor } from "#test/helpers/language";

import { describe, expect, it } from "vitest";

function names(files: Parameters<typeof atCursor>[0]) {
    const { analyzer, sourceFile, position } = atCursor(files);

    return analyzer.getCompletionsAtPosition(sourceFile, position)?.map(({ name }) => name);
}

describe("html completions", () => {
    it("completes tag names after <", () => {
        const { analyzer, sourceFile, position, textOf } = atCursor([ELEMENT, "html`<my-e‸`"]);
        const completions = analyzer.getCompletionsAtPosition(sourceFile, position)!;
        const element = completions.find(({ name }) => name === "my-element");

        expect(element).toMatchObject({ insert: "my-element", kind: "member", importance: "high" });
        expect(textOf(element!.range!)).toBe("my-e");
        expect(element!.documentation?.()).toContain("A test element.");
        expect(completions.some(({ name }) => name === "div")).toBe(true);
    });

    it("offers only the open tag after </", () => {
        const { analyzer, sourceFile, position, textOf } = atCursor([
            ELEMENT,
            "html`<my-element></‸`",
        ]);
        const completions = analyzer.getCompletionsAtPosition(sourceFile, position)!;

        expect(completions.map(({ name }) => name)).toEqual(["</my-element>"]);
        expect(textOf(completions[0]!.range!)).toBe("</");
    });

    it("completes attributes, skipping ones already set", () => {
        const completions = names([ELEMENT, `html\`<my-element open ‸></my-element>\``]);

        expect(completions).toContain("size");
        expect(completions).not.toContain("open");
    });

    it("completes properties after .", () => {
        const { analyzer, sourceFile, position, textOf } = atCursor([
            ELEMENT,
            "html`<my-element .si‸></my-element>`",
        ]);
        const completions = analyzer.getCompletionsAtPosition(sourceFile, position)!;
        const size = completions.find(({ name }) => name === ".size");

        expect(size).toMatchObject({ insert: ".size", kind: "member" });
        expect(textOf(size!.range!)).toBe(".si");
        expect(size!.documentation?.()).toContain("The size.");
        expect(completions.map(({ name }) => name)).toContain(".value");
    });

    it("keeps the attribute being edited in the list", () => {
        const completions = names([ELEMENT, "html`<my-element .si‸ze=${'small'}></my-element>`"]);

        expect(completions).toContain(".size");
    });

    it("completes only boolean attributes after ?", () => {
        const completions = names([ELEMENT, "html`<my-element ?‸></my-element>`"]);

        expect(completions).toContain("?open");
        expect(completions).not.toContain("?size");
    });

    it("completes events after @", () => {
        const completions = names([ELEMENT, "html`<my-element @‸></my-element>`"]);

        expect(completions).toContain("@my-change");
        expect(completions).toContain("@click");
    });

    it("completes attribute values from a union of literals", () => {
        const completions = names([ELEMENT, `html\`<my-element size="‸"></my-element>\``]);

        expect(completions?.toSorted()).toEqual(["large", "small"]);
    });

    it("completes slot names of the parent element", () => {
        const completions = names([
            ELEMENT,
            `html\`<my-element><div slot="‸"></div></my-element>\``,
        ]);

        expect(completions).toEqual(["header"]);
    });

    it("returns nothing in expression bindings", () => {
        expect(names([ELEMENT, "html`<my-element .size=${‸}></my-element>`"])).toBeUndefined();
    });

    it("returns undefined outside templates", () => {
        expect(names([ELEMENT, "const x = 1;‸"])).toBeUndefined();
    });
});

describe("css completions", () => {
    it("completes css properties", () => {
        const completions = names([ELEMENT, "css`:host { colo‸ }`"]);

        expect(completions).toContain("color");
    });

    it("completes custom properties declared by components", () => {
        const completions = names([ELEMENT, "css`:host { color: var(--my‸); }`"]);

        expect(completions).toContain("--my-color");
    });

    it("completes css parts inside ::part()", () => {
        const completions = names([ELEMENT, "css`my-element::part(‸) { color: red; }`"]);

        expect(completions).toContain("label");
    });
});

describe("completion details", () => {
    it("returns the documentation of a named completion", () => {
        const { analyzer, sourceFile, position } = atCursor([
            ELEMENT,
            "html`<my-element .‸></my-element>`",
        ]);

        expect(
            analyzer.getCompletionDetailsAtPosition(sourceFile, position, ".size"),
        ).toMatchObject({ name: ".size", primaryInfo: expect.stringContaining("The size.") });
    });
});
