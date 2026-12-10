/**
 * @file LineMap offset and position conversion.
 */

import { LineMap, rangesIntersect } from "#core/positions";

import { describe, expect, it } from "vitest";

describe("LineMap", () => {
    it("maps offsets across lines", () => {
        const text = "first\nsecond line\r\nthird";
        const map = new LineMap(text);

        expect(map.positionAt(0)).toEqual({ line: 0, character: 0 });
        expect(map.positionAt(text.indexOf("line"))).toEqual({ line: 1, character: 7 });
        expect(map.positionAt(text.indexOf("third"))).toEqual({ line: 2, character: 0 });
        expect(map.positionAt(text.length + 10)).toEqual({ line: 2, character: 5 });
        expect(map.offsetAt({ line: 1, character: 7 })).toBe(text.indexOf("line"));
    });

    it("counts UTF-16 code units for non-ASCII text", () => {
        const text = "const a = 'é😀';\nerror";
        const map = new LineMap(text);
        const offset = text.indexOf("';");

        // "😀" is two UTF-16 code units.
        expect(map.positionAt(offset)).toEqual({ line: 0, character: 14 });
        expect(map.positionAt(text.indexOf("error"))).toEqual({ line: 1, character: 0 });
    });

    it("treats touching ranges as intersecting", () => {
        const a = { start: { line: 1, character: 2 }, end: { line: 1, character: 5 } };

        expect(rangesIntersect(a, { start: a.end, end: a.end })).toBe(true);
        expect(
            rangesIntersect(a, {
                start: { line: 1, character: 6 },
                end: { line: 2, character: 0 },
            }),
        ).toBe(false);
    });
});
