/**
 * @file The word around an offset in a document, and the characters next to it.
 */

import type { TextDocument } from "#parse/document/text-document";
import type { DocumentOffset } from "#types/range";

export interface DocumentPositionContext {
    text: string;
    offset: DocumentOffset;
    word: string;
    leftWord: string;
    rightWord: string;
    beforeWord: string;
    afterWord: string;
}

const STOP_CHAR = /[/=<>\s"'${}():]/;

export function getPositionContextInDocument(
    document: TextDocument,
    offset: DocumentOffset,
): DocumentPositionContext {
    const { text } = document.virtualDocument;
    const leftWord = grabWordInDirection({
        direction: "left",
        startOffset: offset,
        stopChar: STOP_CHAR,
        text,
    });
    const rightWord = grabWordInDirection({
        direction: "right",
        startOffset: offset,
        stopChar: STOP_CHAR,
        text,
    });

    return {
        offset,
        text,
        word: leftWord + rightWord,
        leftWord,
        rightWord,
        beforeWord: text[offset - leftWord.length - 1] ?? "",
        afterWord: text[offset + rightWord.length] ?? "",
    };
}

/**
 * Reads from `startOffset` in one direction until `stopChar` or the end of the text.
 */
export function grabWordInDirection({
    startOffset,
    stopChar,
    direction,
    text,
}: {
    stopChar: RegExp;
    direction: "left" | "right";
    text: string;
    startOffset: DocumentOffset;
}): string {
    if (direction === "left") {
        let start = startOffset;

        while (start > 0 && !stopChar.test(text[start - 1]!)) start--;

        return text.slice(start, startOffset);
    }

    let end = startOffset;

    while (end < text.length && !stopChar.test(text[end]!)) end++;

    return text.slice(startOffset, end);
}
