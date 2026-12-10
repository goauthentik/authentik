/**
 * @file Locates tagged template literals such as html`...` and css`...`.
 */

import {
    getTokenAtPosition,
    type Node,
    type SourceFile,
    type TaggedTemplateExpression,
} from "typescript/ast";
import { isTaggedTemplateExpression } from "typescript/ast/is";

/**
 * Returns every tagged template in a file whose tag text is in `templateTags`.
 */
export function findTaggedTemplates(
    sourceFile: SourceFile,
    templateTags: readonly string[],
): TaggedTemplateExpression[] {
    const found: TaggedTemplateExpression[] = [];

    visitTaggedTemplateNodes(sourceFile, {
        shouldCheckTemplateTag: (tag) => templateTags.includes(tag),
        emitTaggedTemplateNode: (node) => found.push(node),
    });

    return found;
}

/**
 * Returns the innermost matching tagged template containing `position`.
 */
export function findTaggedTemplateAtPosition(
    sourceFile: SourceFile,
    templateTags: readonly string[],
    position: number,
): TaggedTemplateExpression | undefined {
    let node: Node | undefined = getTokenAtPosition(sourceFile, position);

    while (node && !isTaggedTemplateExpression(node)) {
        node = node.parent;
    }

    if (node && templateTags.includes(node.tag.getText())) return node;

    return undefined;
}

export interface TaggedTemplateVisitContext {
    emitTaggedTemplateNode(node: TaggedTemplateExpression): void;
    shouldCheckTemplateTag(templateTag: string): boolean;
}

export function visitTaggedTemplateNodes(node: Node, context: TaggedTemplateVisitContext): void {
    if (isTaggedTemplateExpression(node) && context.shouldCheckTemplateTag(node.tag.getText())) {
        context.emitTaggedTemplateNode(node);
    }

    node.forEachChild((child) => visitTaggedTemplateNodes(child, context));
}
