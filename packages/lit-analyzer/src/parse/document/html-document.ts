/**
 * @file An HTML template document and lookups over its node tree.
 */

import { TextDocument } from "#parse/document/text-document";
import type { VirtualDocument } from "#parse/document/virtual-document";
import type { HtmlNode, HtmlNodeAttr } from "#types/html-node";
import type { DocumentOffset, DocumentRange } from "#types/range";
import { intersects } from "#util/range";

type OffsetOrRange = DocumentOffset | DocumentRange;

export class HtmlDocument extends TextDocument {
    public rootNodes: HtmlNode[];

    public constructor(virtualDocument: VirtualDocument, rootNodes: HtmlNode[]) {
        super(virtualDocument);
        this.rootNodes = rootNodes;
    }

    /**
     * The node whose start tag contains `offset` outside its name and attributes.
     */
    public htmlAttrAreaAtOffset(offset: OffsetOrRange): HtmlNode | undefined {
        const offsetNum = typeof offset === "number" ? offset : offset.end;

        return this.mapFindOne((node) => {
            if (
                offsetNum <= node.location.name.end ||
                !intersects(offset, node.location.startTag)
            ) {
                return undefined;
            }

            if (node.attributes.some((attr) => intersects(offset, attr.location))) return undefined;

            return node;
        });
    }

    public htmlAttrAssignmentAtOffset(offset: OffsetOrRange): HtmlNodeAttr | undefined {
        return this.findAttr((attr) =>
            attr.assignment?.location ? intersects(offset, attr.assignment.location) : false,
        );
    }

    public htmlAttrNameAtOffset(offset: OffsetOrRange): HtmlNodeAttr | undefined {
        return this.findAttr((attr) => intersects(offset, attr.location.name));
    }

    public htmlNodeNameAtOffset(offset: OffsetOrRange): HtmlNode | undefined {
        return this.findNode(
            (node) =>
                intersects(offset, node.location.name) ||
                (node.location.endTag !== undefined && intersects(offset, node.location.endTag)),
        );
    }

    public htmlNodeOrAttrAtOffset(offset: OffsetOrRange): HtmlNode | HtmlNodeAttr | undefined {
        return this.htmlNodeNameAtOffset(offset) ?? this.htmlAttrNameAtOffset(offset);
    }

    /**
     * The open node closest before `offset`, i.e. the tag a closing tag would close.
     */
    public htmlNodeClosestToOffset(offset: DocumentOffset): HtmlNode | undefined {
        let closest: HtmlNode | undefined;

        for (const node of this.nodes()) {
            if (offset < node.location.startTag.end) break;

            if (!node.location.endTag || offset < node.location.endTag.end) {
                closest = node;
            }
        }

        return closest;
    }

    public findAttr(test: (attr: HtmlNodeAttr) => boolean): HtmlNodeAttr | undefined {
        return this.mapFindOne((node) => node.attributes.find(test));
    }

    public findNode(test: (node: HtmlNode) => boolean): HtmlNode | undefined {
        return this.mapFindOne((node) => (test(node) ? node : undefined));
    }

    public mapNodes<T>(map: (node: HtmlNode) => T): T[] {
        return Array.from(this.nodes(), map);
    }

    public *nodes(roots: readonly HtmlNode[] = this.rootNodes): Generator<HtmlNode> {
        for (const root of roots) {
            yield root;
            yield* this.nodes(root.children);
        }
    }

    protected mapFindOne<T>(map: (node: HtmlNode) => T | undefined): T | undefined {
        for (const node of this.nodes()) {
            const found = map(node);

            if (found !== undefined && found !== null) return found;
        }

        return undefined;
    }
}
