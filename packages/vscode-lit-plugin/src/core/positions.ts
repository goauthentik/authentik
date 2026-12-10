/**
 * @file Conversion between UTF-16 string offsets and LSP line/character positions.
 */

import type { Position, Range } from "typescript/vscode";

/**
 * Line start offsets of a text, for offset and position lookups.
 */
export class LineMap {
    readonly #lineStarts: number[];
    readonly #length: number;

    public constructor(text: string) {
        const lineStarts = [0];

        for (let index = 0; index < text.length; index++) {
            const char = text.charCodeAt(index);

            if (char === 13 /* \r */) {
                if (text.charCodeAt(index + 1) === 10 /* \n */) index++;
                lineStarts.push(index + 1);
            } else if (char === 10 /* \n */) {
                lineStarts.push(index + 1);
            }
        }

        this.#lineStarts = lineStarts;
        this.#length = text.length;
    }

    public positionAt(offset: number): Position {
        const clamped = Math.max(0, Math.min(offset, this.#length));
        let low = 0;
        let high = this.#lineStarts.length - 1;

        while (low < high) {
            const middle = (low + high + 1) >> 1;

            if (this.#lineStarts[middle]! <= clamped) low = middle;
            else high = middle - 1;
        }

        return { line: low, character: clamped - this.#lineStarts[low]! };
    }

    public offsetAt({ line, character }: Position): number {
        if (line < 0) return 0;
        if (line >= this.#lineStarts.length) return this.#length;

        const next = this.#lineStarts[line + 1] ?? this.#length;

        return Math.min(this.#lineStarts[line]! + character, next);
    }

    public rangeOf({ start, end }: { start: number; end: number }): Range {
        return { start: this.positionAt(start), end: this.positionAt(end) };
    }
}

/**
 * Whether two LSP ranges overlap or touch.
 */
export function rangesIntersect(a: Range, b: Range): boolean {
    return comparePositions(a.start, b.end) <= 0 && comparePositions(b.start, a.end) <= 0;
}

export function comparePositions(a: Position, b: Position): number {
    return a.line === b.line ? a.character - b.character : a.line - b.line;
}
