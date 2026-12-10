/**
 * @file Appends lit diagnostics to the language server's pull diagnostic reports.
 */

import type { Diagnostic, DocumentDiagnosticReport } from "typescript/vscode";

interface CachedReport {
    resultId: string | undefined;
    items: Diagnostic[];
}

/**
 * Remembers the server's own items per document so an `unchanged` report can
 * be answered with a full one carrying fresh lit diagnostics.
 */
export class DiagnosticMerger {
    #reports = new Map<string, CachedReport>();

    public async merge(
        uri: string,
        report: DocumentDiagnosticReport,
        litDiagnostics: () => Promise<Diagnostic[]>,
    ): Promise<DocumentDiagnosticReport> {
        let items: Diagnostic[];

        if (report.kind === "full") {
            items = report.items;
            this.#reports.set(uri, { resultId: report.resultId, items });
        } else {
            const cached = this.#reports.get(uri);

            if (!cached || cached.resultId !== report.resultId) return report;

            items = cached.items;
        }

        const lit = await litDiagnostics();

        return {
            kind: "full",
            resultId: report.resultId,
            items: [...items, ...lit],
            ...(report.relatedDocuments && { relatedDocuments: report.relatedDocuments }),
        };
    }

    public forget(uri: string): void {
        this.#reports.delete(uri);
    }

    public clear(): void {
        this.#reports.clear();
    }
}
