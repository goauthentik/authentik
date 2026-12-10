/**
 * @file Base and CSS text documents.
 */

import type { VirtualAstCssDocument, VirtualDocument } from "#parse/document/virtual-document";

export class TextDocument {
    public readonly virtualDocument: VirtualDocument;

    public constructor(virtualDocument: VirtualDocument) {
        this.virtualDocument = virtualDocument;
    }
}

export class CssDocument extends TextDocument {
    public constructor(virtualDocument: VirtualAstCssDocument) {
        super(virtualDocument);
    }
}
