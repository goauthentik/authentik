import {
    HtmlNodeAttrAssignmentKind,
    type HtmlDocument,
    type IHtmlNodeAttrAssignmentMixed,
    type IHtmlNodeAttrAssignmentString,
    parseHtmlDocument,
} from "#index";
import { compileFiles, findTaggedTemplate } from "#test/helpers/compile";

import { expect, test } from "vitest";

function parseHtml(html: string): HtmlDocument {
    const { sourceFile } = compileFiles(`html\`${html}\``);

    return parseHtmlDocument(findTaggedTemplate(sourceFile)!);
}

// https://github.com/runem/lit-analyzer/issues/44
test("Correctly parses binding without a missing start quote", () => {
    const res = parseHtml('<button @tap=${console.log}"></button>');
    const assignment = res.findAttr((attr) => attr.name === "tap")!.assignment!;

    expect(assignment.kind).toBe(HtmlNodeAttrAssignmentKind.MIXED);
    expect(typeof (assignment as IHtmlNodeAttrAssignmentMixed).values[0]).toBe("object");
    expect((assignment as IHtmlNodeAttrAssignmentMixed).values[1]).toBe('"');
});

test("Parses element binding", () => {
    const res = parseHtml("<input ${ref(testRef)} />");
    const attr = res.findAttr((attr) => attr.name.startsWith("_"))!;

    expect(attr.assignment!.kind).toBe(HtmlNodeAttrAssignmentKind.ELEMENT_EXPRESSION);
});

test("Parses multiple element bindings", () => {
    const res = parseHtml("<input ${x} ${y}/>");

    // Two attributes even though both expressions have the same length.
    expect(res.rootNodes[0]!.attributes).toHaveLength(2);
});

test("Parses more than 10 element bindings", () => {
    const res = parseHtml("<input ${a} ${b} ${c} ${d} ${e} ${f} ${g} ${h} ${i} ${j} ${k}/>");
    const input = res.rootNodes[0]!;

    expect(input.attributes).toHaveLength(11);
    expect(input.attributes[10]!.assignment!.kind).toBe(
        HtmlNodeAttrAssignmentKind.ELEMENT_EXPRESSION,
    );
});

test("Correctly parses binding with no quotes", () => {
    const res = parseHtml('<input value=${"text"} />');

    expect(res.findAttr((attr) => attr.name === "value")!.assignment!.kind).toBe(
        HtmlNodeAttrAssignmentKind.EXPRESSION,
    );
});

test("Correctly parses binding with no expression and no quotes", () => {
    const res = parseHtml("<input value=text />");
    const assignment = res.findAttr((attr) => attr.name === "value")!.assignment!;

    expect(assignment.kind).toBe(HtmlNodeAttrAssignmentKind.STRING);
    expect((assignment as IHtmlNodeAttrAssignmentString).value).toBe("text");
});

test("Correctly parses binding with single quotes", () => {
    const res = parseHtml("<input value='text' />");

    expect(res.findAttr((attr) => attr.name === "value")!.assignment!.kind).toBe(
        HtmlNodeAttrAssignmentKind.STRING,
    );
});

test("Correctly parses boolean binding", () => {
    const res = parseHtml("<input required />");

    expect(res.findAttr((attr) => attr.name === "required")!.assignment!.kind).toBe(
        HtmlNodeAttrAssignmentKind.BOOLEAN,
    );
});
