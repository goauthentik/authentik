/**
 * @file Merging lit diagnostics into full and unchanged reports.
 */

import { DiagnosticMerger } from "#diagnostic-merger";
import { isSupportedVersion } from "#version";

import type { Diagnostic } from "typescript/vscode";
import { describe, expect, it } from "vitest";

const range = { start: { line: 0, character: 0 }, end: { line: 0, character: 1 } };
const tsItem: Diagnostic = { range, message: "ts", source: "ts" };
const litItem: Diagnostic = { range, message: "lit", source: "lit-plugin" };
const lit = () => Promise.resolve([litItem]);

describe("DiagnosticMerger", () => {
    it("appends to full reports", async () => {
        const merger = new DiagnosticMerger();
        const report = await merger.merge(
            "file:///a.ts",
            { kind: "full", resultId: "1", items: [tsItem] },
            lit,
        );

        expect(report).toEqual({ kind: "full", resultId: "1", items: [tsItem, litItem] });
    });

    it("answers unchanged reports with the cached server items and fresh lit items", async () => {
        const merger = new DiagnosticMerger();

        await merger.merge("file:///a.ts", { kind: "full", resultId: "1", items: [tsItem] }, lit);

        const report = await merger.merge(
            "file:///a.ts",
            { kind: "unchanged", resultId: "1" },
            () => Promise.resolve([]),
        );

        expect(report).toEqual({ kind: "full", resultId: "1", items: [tsItem] });
    });

    it("passes unchanged reports through without a matching cache entry", async () => {
        const merger = new DiagnosticMerger();
        const unchanged = { kind: "unchanged", resultId: "2" } as const;

        expect(await merger.merge("file:///a.ts", unchanged, lit)).toBe(unchanged);
    });
});

describe("isSupportedVersion", () => {
    it("requires 7.1 or later", () => {
        expect(isSupportedVersion("7.1.1-rc")).toBe(true);
        expect(isSupportedVersion("8.0.0")).toBe(true);
        expect(isSupportedVersion("7.0.0")).toBe(false);
        expect(isSupportedVersion("local")).toBe(false);
    });
});
