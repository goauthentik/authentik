/**
 * @file Offsets and ranges in source files and virtual documents.
 */

export interface Range {
    start: number;
    end: number;
}

/**
 * Offset into a virtual document's text.
 */
export type DocumentOffset = number;

/**
 * Position in the containing source file.
 */
export type SourceFilePosition = number;

export type DocumentRange = Range & { readonly _brand: "document" };

export type SourceFileRange = Range & { readonly _brand: "sourcefile" };
