import { ELEMENT, atCursor } from "#test/helpers/language";

import { describe, expect, it } from "vitest";

describe("quick info", () => {
    it("describes a custom element tag", () => {
        const { analyzer, sourceFile, position, textOf } = atCursor([
            ELEMENT,
            "html`<my-el‸ement></my-element>`",
        ]);
        const info = analyzer.getQuickInfoAtPosition(sourceFile, position)!;

        expect(info.primaryInfo).toBe("<my-element>");
        expect(info.secondaryInfo).toContain("A test element.");
        expect(info.secondaryInfo).toContain("@slot header");
        expect(textOf(info.range)).toBe("my-element");
    });

    it("describes the closing tag too", () => {
        const { analyzer, sourceFile, position, textOf } = atCursor([
            ELEMENT,
            "html`<my-element></my-el‸ement>`",
        ]);

        expect(textOf(analyzer.getQuickInfoAtPosition(sourceFile, position)!.range)).toBe(
            "my-element",
        );
    });

    it("describes a property binding with its type", () => {
        const { analyzer, sourceFile, position, textOf } = atCursor([
            ELEMENT,
            "html`<my-element .si‸ze=${'small'}></my-element>`",
        ]);
        const info = analyzer.getQuickInfoAtPosition(sourceFile, position)!;

        expect(info.primaryInfo).toBe('(property) .size: "large" | "small"');
        expect(info.secondaryInfo).toBe("The size.");
        expect(textOf(info.range)).toBe("size");
    });

    it("describes an event binding", () => {
        const { analyzer, sourceFile, position } = atCursor([
            ELEMENT,
            "html`<my-element @my-ch‸ange=${() => {}}></my-element>`",
        ]);
        const info = analyzer.getQuickInfoAtPosition(sourceFile, position)!;

        expect(info.primaryInfo).toMatch(/^\(event\) @my-change/);
        expect(info.secondaryInfo).toBe("Fired on change.");
    });

    it("describes a slot name", () => {
        const { analyzer, sourceFile, position } = atCursor([
            ELEMENT,
            `html\`<my-element><div slot="hea‸der"></div></my-element>\``,
        ]);

        expect(analyzer.getQuickInfoAtPosition(sourceFile, position)).toMatchObject({
            primaryInfo: "(slot) header",
            secondaryInfo: "The header.",
        });
    });

    it("describes a css part", () => {
        const { analyzer, sourceFile, position } = atCursor([
            ELEMENT,
            "css`my-element::part(la‸bel) { color: red; }`",
        ]);

        expect(analyzer.getQuickInfoAtPosition(sourceFile, position)).toMatchObject({
            primaryInfo: "(css part) label",
            secondaryInfo: expect.stringContaining("The label."),
        });
    });

    it("describes a css custom property", () => {
        const { analyzer, sourceFile, position } = atCursor([
            ELEMENT,
            "css`:host { color: var(--my-co‸lor); }`",
        ]);

        expect(analyzer.getQuickInfoAtPosition(sourceFile, position)).toMatchObject({
            primaryInfo: "(css property) --my-color",
            secondaryInfo: expect.stringContaining("The text color."),
        });
    });

    it("describes a css property through the css language service", () => {
        const { analyzer, sourceFile, position } = atCursor([
            ELEMENT,
            "css`:host {\n  colo‸r: red;\n}`",
        ]);

        expect(analyzer.getQuickInfoAtPosition(sourceFile, position)?.secondaryInfo).toContain(
            "color",
        );
    });

    it("returns nothing for unknown tags", () => {
        const { analyzer, sourceFile, position } = atCursor(["html`<unkn‸own-thing>`"]);

        expect(analyzer.getQuickInfoAtPosition(sourceFile, position)).toBeUndefined();
    });
});

describe("definition", () => {
    it("jumps from a tag to the class name", () => {
        const { analyzer, sourceFile, position, textOf } = atCursor([
            ELEMENT,
            "html`<my-el‸ement></my-element>`",
        ]);
        const definition = analyzer.getDefinitionAtPosition(sourceFile, position)!;
        const [target] = definition.targets;

        expect(textOf(definition.fromRange)).toBe("my-element");
        expect(target!.fileName).toMatch(/my-element\.ts$/);
        expect(ELEMENT.text.slice(target!.range.start, target!.range.end)).toBe("MyElement");
    });

    it("jumps from a property binding to the member", () => {
        const { analyzer, sourceFile, position } = atCursor([
            ELEMENT,
            "html`<my-element .val‸ue=${1}></my-element>`",
        ]);
        const [target] = analyzer.getDefinitionAtPosition(sourceFile, position)!.targets;

        expect(ELEMENT.text.slice(target!.range.start, target!.range.end)).toBe("value");
        expect(target!.name).toBe("value");
    });

    it("jumps from a css custom property to the declaring component", () => {
        const { analyzer, sourceFile, position } = atCursor([
            ELEMENT,
            "css`:host { color: var(--my-co‸lor); }`",
        ]);
        const [target] = analyzer.getDefinitionAtPosition(sourceFile, position)!.targets;

        expect(ELEMENT.text.slice(target!.range.start, target!.range.end)).toBe("MyElement");
    });

    it("finds nothing for elements without a definition", () => {
        const { analyzer, sourceFile, position } = atCursor([
            {
                text: "class SomeElement extends HTMLElement {}\nhtml`<some-el‸ement></some-element>`",
            },
        ]);

        expect(analyzer.getDefinitionAtPosition(sourceFile, position)).toBeUndefined();
    });

    it("ignores templates with other tags", () => {
        const { analyzer, sourceFile, position } = atCursor([
            ELEMENT,
            "nothtml`<my-el‸ement></my-element>`",
        ]);

        expect(analyzer.getDefinitionAtPosition(sourceFile, position)).toBeUndefined();
    });
});

describe("rename", () => {
    const usage = (text: string) => ({ fileName: "usage.ts", text });

    it("renames a tag in templates and in its definition", () => {
        const { analyzer, sourceFile, position, textOf } = atCursor([
            ELEMENT,
            usage("html`<my-el‸ement></my-element><div></div>`"),
        ]);
        const info = analyzer.getRenameInfoAtPosition(sourceFile, position)!;

        expect(info.fullDisplayName).toBe("my-element");
        expect(textOf(info.range)).toBe("my-element");

        const locations = analyzer.getRenameLocationsAtPosition(sourceFile, position);
        const texts = locations.map(({ fileName, range }) => [
            fileName.split("/").at(-1),
            fileName.endsWith("usage.ts")
                ? textOf(range)
                : ELEMENT.text.slice(range.start, range.end),
        ]);

        expect(texts).toEqual([
            ["usage.ts", "my-element"],
            ["usage.ts", "my-element"],
            ["my-element.ts", "my-element"],
        ]);
    });

    it("renames from the define call", () => {
        const text = ELEMENT.text.replace('define("my-el', 'define("my-el‸');
        const { analyzer, sourceFile, position } = atCursor([{ fileName: "my-element.ts", text }]);

        expect(analyzer.getRenameInfoAtPosition(sourceFile, position)?.fullDisplayName).toBe(
            "my-element",
        );
    });

    it("does not rename built-in tags", () => {
        const { analyzer, sourceFile, position } = atCursor(["html`<di‸v></div>`"]);

        expect(analyzer.getRenameInfoAtPosition(sourceFile, position)).toBeUndefined();
    });
});

describe("closing tag", () => {
    it("closes the tag after >", () => {
        const { analyzer, sourceFile, position } = atCursor([ELEMENT, "html`<my-element>‸`"]);

        expect(analyzer.getClosingTagAtPosition(sourceFile, position)).toEqual({
            newText: "</my-element>",
        });
    });

    it("does not close void elements", () => {
        const { analyzer, sourceFile, position } = atCursor(["html`<input>‸`"]);

        expect(analyzer.getClosingTagAtPosition(sourceFile, position)).toBeUndefined();
    });
});

describe("outlining", () => {
    it("folds elements with an end tag", () => {
        const text = "html`<ul>\n  <li>one</li>\n  <li>two</li>\n</ul>`‸";
        const { analyzer, sourceFile, textOf } = atCursor([text]);
        const spans = analyzer.getOutliningSpansInFile(sourceFile);

        expect(spans.map((span) => [span.bannerText, textOf(span.location)])).toEqual([
            ["ul", "\n  <li>one</li>\n  <li>two</li>"],
            ["li", "one"],
            ["li", "two"],
        ]);
    });
});
