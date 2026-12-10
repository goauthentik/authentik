/**
 * @file Template text with substitutions replaced by same-length placeholders.
 */

import type {
    DocumentOffset,
    DocumentRange,
    Range,
    SourceFilePosition,
    SourceFileRange,
} from "#types/range";
import { intersects, makeSourceFileRange } from "#util/range";

import type { Expression, Node, TaggedTemplateExpression } from "typescript/ast";
import {
    isNoSubstitutionTemplateLiteral,
    isTemplateExpression,
    isTemplateSpan,
} from "typescript/ast/is";

export type VirtualDocumentPart = Expression | string;

export interface VirtualDocument {
    readonly fileName: string;
    readonly location: SourceFileRange;
    readonly text: string;
    getPartsAtDocumentRange(range?: DocumentRange): VirtualDocumentPart[];
    sfPositionToDocumentOffset(position: SourceFilePosition): DocumentOffset;
    documentOffsetToSFPosition(offset: DocumentOffset): SourceFilePosition;
}

/**
 * Length of an expression part, from its full start up to the closing `}`.
 */
function getPartLength(part: Node): number {
    const end =
        part.parent && isTemplateSpan(part.parent) ? part.parent.literal.getStart() : part.getEnd();

    return end - part.getFullStart();
}

function getPartsFromTaggedTemplate(node: TaggedTemplateExpression): {
    expressionParts: Expression[];
    literalParts: Node[];
} {
    const expressionParts: Expression[] = [];
    const literalParts: Node[] = [];
    const { template } = node;

    if (isTemplateExpression(template)) {
        literalParts.push(template.head);

        for (const span of template.templateSpans) {
            expressionParts.push(span.expression);
            literalParts.push(span.literal);
        }
    } else if (isNoSubstitutionTemplateLiteral(template)) {
        literalParts.push(template);
    }

    return { expressionParts, literalParts };
}

/**
 * A virtual document backed by the parts of a template literal.
 *
 * String parts keep their surrounding `}` and `${` so the document text and the
 * source file stay offset-aligned; {@linkcode VirtualAstDocument.text} replaces
 * each `${expr}` with a placeholder of identical length.
 */
export class VirtualAstDocument implements VirtualDocument {
    public readonly fileName: string;
    public readonly location: SourceFileRange;

    protected readonly parts: VirtualDocumentPart[];

    #text?: string;

    public constructor(parts: VirtualDocumentPart[], location: SourceFileRange, fileName: string);
    public constructor(node: TaggedTemplateExpression);
    public constructor(
        nodeOrParts: TaggedTemplateExpression | VirtualDocumentPart[],
        location?: SourceFileRange,
        fileName?: string,
    ) {
        if (Array.isArray(nodeOrParts)) {
            const last = nodeOrParts.length - 1;

            this.parts = nodeOrParts.map((part, i) =>
                typeof part === "string"
                    ? `${i !== 0 ? "}" : ""}${part}${i !== last ? "${" : ""}`
                    : part,
            );
            this.location = location!;
            this.fileName = fileName!;

            return;
        }

        const { expressionParts, literalParts } = getPartsFromTaggedTemplate(nodeOrParts);

        this.parts = [];

        literalParts.forEach((literal, i) => {
            const expression = expressionParts[i];

            this.parts.push(literal.getText().slice(i === 0 ? 1 : 0, expression ? undefined : -1));

            if (expression) this.parts.push(expression);
        });

        this.location = makeSourceFileRange({
            start: nodeOrParts.template.getStart() + 1,
            end: nodeOrParts.template.getEnd() - 1,
        });

        this.fileName = nodeOrParts.getSourceFile().fileName;
    }

    public get text(): string {
        if (this.#text !== undefined) return this.#text;

        let text = "";
        let previous = "";
        const last = this.parts.length - 1;

        this.parts.forEach((part, i) => {
            if (typeof part === "string") {
                text += part.substring(i === 0 ? 0 : 1, part.length - (i >= last ? 0 : 2));
                previous = part;

                return;
            }

            const length = getPartLength(part) + 3;
            const next = this.parts[i + 1] as string | undefined;

            text += this.substituteExpression(length, part, previous, next, (i - 1) / 2);
        });

        this.#text = text;

        return text;
    }

    public getPartsAtDocumentRange(range?: DocumentRange): VirtualDocumentPart[] {
        if (!range) return this.parts;

        const result: VirtualDocumentPart[] = [];
        const last = this.parts.length - 1;
        let offset = 0;

        this.parts.forEach((part, i) => {
            const startOffset = offset;

            if (typeof part === "string") {
                offset += part.length;

                const literalRange: Range = {
                    start: startOffset + (i === 0 ? 0 : 1),
                    end: offset - (i >= last ? 0 : 2),
                };

                if (
                    (range.start < literalRange.start && range.end > literalRange.end) ||
                    intersects(range.start + 1, literalRange) ||
                    intersects(range.end - 1, literalRange)
                ) {
                    result.push(
                        this.text.substring(
                            Math.max(literalRange.start, range.start),
                            Math.min(literalRange.end, range.end),
                        ),
                    );
                }

                return;
            }

            offset += getPartLength(part);

            if (intersects({ start: startOffset, end: offset }, range)) {
                result.push(part);
            }
        });

        return result;
    }

    public sfPositionToDocumentOffset(position: SourceFilePosition): DocumentOffset {
        return position - this.location.start;
    }

    public documentOffsetToSFPosition(offset: DocumentOffset): SourceFilePosition {
        return this.location.start + offset;
    }

    /**
     * Placeholder for one `${...}` substitution.
     *
     * Element expressions sit in attribute-name position, so the placeholder
     * embeds the expression index to stay unique and must be valid as an
     * unquoted attribute value, attribute name and text content, e.g.
     * html`<a href=${u}>${text}</a>` becomes html`<a href=__0_>_____1_</a>`.
     */
    protected substituteExpression(
        length: number,
        _expression: Expression,
        _previous: string,
        _next: string | undefined,
        index: number,
    ): string {
        if (length < 4) {
            throw new Error(`Internal error: unexpected expression length: ${length}`);
        }

        const indexString = index.toString(36);

        if (indexString.length > length - 2) {
            throw new Error(`Too many expressions in this template: ${indexString}`);
        }

        return `${"_".repeat(length - indexString.length - 1)}${indexString}_`;
    }
}

export class VirtualAstHtmlDocument extends VirtualAstDocument {}

/**
 * CSS-aware placeholders, after typescript-styled-plugin's substituter.
 */
export class VirtualAstCssDocument extends VirtualAstDocument {
    protected override substituteExpression(
        length: number,
        _expression: Expression,
        previous: string,
        next: string | undefined,
    ): string {
        const hasLeftColon = /:[^;{]*\$\{$/.test(previous);
        const hasRightColon = next !== undefined && /^\}\s*:\s+/.test(next);
        const hasRightSemicolon = next !== undefined && /^\}\s*;/.test(next);
        const hasRightPercentage = next !== undefined && next.startsWith("}%");

        // A whole declaration: `${unsafeCSS("color: red")};`
        if (hasRightSemicolon && !hasLeftColon) {
            const prefix = "$_:_";

            return `${prefix}${"_".repeat(Math.max(0, length - prefix.length))}`.slice(0, length);
        }

        // A number before a unit: `${x}%`
        if (hasRightPercentage) return "0".repeat(length);

        // A property name: `${unsafeCSS("color")}: red`
        if (hasRightColon) return `$${"_".repeat(length - 1)}`;

        return "_".repeat(length);
    }
}

/**
 * Ranges of the string parts, treating each expression as `${expr}`.
 */
export function textPartsToRanges(parts: readonly VirtualDocumentPart[]): Range[] {
    const ranges: Range[] = [];
    let offset = 0;

    for (const part of parts) {
        if (typeof part === "string") {
            ranges.push({ start: offset, end: offset + part.length });
            offset += part.length;
        } else {
            offset += part.getText().length + 3;
        }
    }

    return ranges;
}
