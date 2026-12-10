/**
 * @file JSDoc extraction and tag parsing.
 *   TypeScript strips parts of tags it understands, so tags are re-parsed from text.
 */

import type { JsDoc, JsDocTag, JsDocTagParsed } from "#model";
import { getLeadingCommentForNode } from "#util/ast";
import { lazy } from "#util/lazy";

import { getTextOfJSDocComment, type JSDoc, type JSDocTag, type Node } from "typescript/ast";
import { isJSDoc } from "typescript/ast/is";

function getJSDocNode(node: Node): JSDoc | undefined {
    const docs = node.jsDoc?.filter(isJSDoc);

    return docs?.find((doc) => doc.tags?.length) ?? docs?.[0];
}

/**
 * JSDoc for a node, optionally limited to tags with the given (lowercase) names.
 */
export function getJsDoc(node: Node, tagNames?: readonly string[]): JsDoc | undefined {
    const filter = tagNames?.length
        ? (tag: string) => tagNames.includes(tag.toLowerCase())
        : undefined;
    const jsDocNode = getJSDocNode(node);

    if (!jsDocNode) {
        const comment = getLeadingCommentForNode(node);
        const jsDoc = comment ? parseJsDocString(comment) : undefined;

        if (!jsDoc || !filter) return jsDoc;

        return { ...jsDoc, tags: jsDoc.tags?.filter((tag) => filter(tag.tag)) };
    }

    const description = getTextOfJSDocComment(jsDocNode.comment);
    const tags: JsDocTag[] = [];

    for (const tagNode of jsDocNode.tags ?? []) {
        const tag = tagNode.tagName.text;

        if (filter && !filter(tag)) continue;

        const comment = getTextOfJSDocComment(tagNode.comment) ?? "";
        const text = getTagText(tag, tagNode, comment);

        tags.push({
            node: tagNode,
            tag,
            comment: comment.replace(/^\s*-\s*/, "").trim(),
            parsed: lazy(() => parseJsDocTagString(text)),
        });
    }

    return {
        description: description === undefined ? undefined : unescapeJSDoc(description),
        node: jsDocNode,
        tags,
    };
}

/**
 * Rebuild `@tag {type} name comment` from a tag node.
 */
function getTagText(tag: string, node: JSDocTag, comment: string): string {
    const typeExpression = (node as { typeExpression?: Node }).typeExpression?.getText();
    const name = (node as { name?: Node }).name?.getText();

    // An unparseable tag may swallow the following tags into its type expression.
    if (typeExpression?.startsWith("@")) {
        return typeExpression.split(/\n\s*\*\s?@/)[0] ?? "";
    }

    return `@${tag}${typeExpression ? ` ${typeExpression} ` : ""}${name ? ` ${name} ` : ""} ${comment}`;
}

/**
 * The type text of the first `@type` tag.
 */
export function getJsDocTypeText(jsDoc: JsDoc): string | undefined {
    return jsDoc.tags?.find((tag) => tag.tag === "type")?.parsed().type;
}

const JSDOC_TAGS_WITH_REQUIRED_NAME = new Set(["param", "fires"]);

/**
 * Turn a JSDoc value into a JavaScript value.
 */
function parseJsDocValue(value: string | undefined): unknown {
    if (value === undefined) return value;

    const quoted = value.match(/^["'`](.*)["'`]$/);

    if (quoted) return quoted[1];

    switch (value) {
        case "false":
            return false;
        case "true":
            return true;
        case "undefined":
            return undefined;
        case "null":
            return null;
    }

    return Number.isNaN(Number(value)) ? value : Number(value);
}

const unquote = (value: string) => value.replace(/^['"](.+)["']$/, "$1");

/**
 * Parse `@tag {type} name description` or `@tag name {type} description`.
 */
export function parseJsDocTagString(input: string): JsDocTagParsed {
    const result: JsDocTagParsed = { tag: "" };
    let rest = input;

    if (rest[0] !== "@") return result;

    const consume = (match: string) => {
        rest = rest.slice(match.length);
    };

    const matchType = () => {
        const type = rest.match(/^(\s*{([\s\S]*)})/);

        if (type) {
            consume(type[1]!);
            result.type = type[2];
        }
    };

    const tag = rest.match(/^(\s*@(\S+))/);

    if (!tag) return result;

    consume(tag[1]!);
    result.tag = tag[2]!;

    matchType();

    const optionalName = rest.match(/^(\s*\[([\s\S]+)\])/);

    if (optionalName) {
        consume(optionalName[1]!);
        result.optional = true;

        const [name, def, ...extra] = optionalName[2]!.split("=");

        result.name = unquote(name!);
        if (def !== undefined && extra.length === 0) result.default = parseJsDocValue(def);
    } else {
        // Tags that require a name take the first word; others need a line end or `-` after it.
        const pattern = JSDOC_TAGS_WITH_REQUIRED_NAME.has(result.tag)
            ? /^(\s*(\S+))/
            : /^(\s*(\S+))((\s*-[\s\S]+)|\s*)($|[\r\n])/;
        const name = rest.match(pattern);

        if (name) {
            consume(name[1]!);
            result.name = unquote(name[2]!.trim());
        }
    }

    if (result.type === undefined) matchType();

    if (rest.length) {
        result.description = rest.replace(/^\s*-\s*/, "").trim() || undefined;
    }

    // `InputSwitch#[CustomEvent]input-switch-check-changed`
    const qualified = result.name?.match(/(.*)#(\[.*\])?(.*)/);

    if (qualified) {
        result.className = qualified[1];
        result.namespace = qualified[2];
        result.name = qualified[3];
    }

    return result;
}

/**
 * Parse a raw `/** ... *\/` comment.
 */
export function parseJsDocString(doc: string): JsDoc | undefined {
    let description = "";
    let readDescription = true;
    let currentTag = "";
    const tags: JsDocTag[] = [];

    const commitCurrentTag = () => {
        const text = currentTag;
        const match = text.match(/^@(\S+)\s*/);

        if (match) {
            tags.push({
                tag: match[1]!,
                comment: text.slice(match[0].length),
                parsed: lazy(() => parseJsDocTagString(text)),
            });
        }

        currentTag = "";
    };

    for (const line of doc.split("\n").map((line) => line.trim())) {
        if (/\*\//.test(line)) continue;

        const tagLine = line.match(/(^\s*\*\s*)@\s*/);

        if (tagLine) {
            commitCurrentTag();
            currentTag += line.slice(tagLine[1]!.length);
            readDescription = false;
            continue;
        }

        const commentLine = line.match(/^\s*\*\s*/);

        if (!readDescription) {
            if (commentLine) currentTag += `\n${line.slice(commentLine[0].length)}`;
            continue;
        }

        const startLine = line.match(/^\s*\/\*\*/);

        if (startLine) description += line.slice(startLine[0].length);

        if (commentLine) {
            if (description.length) description += "\n";
            description += line.slice(commentLine[0].length);
        }
    }

    commitCurrentTag();

    if (!description.length && !tags.length) return undefined;

    return { description: unescapeJSDoc(description), tags };
}

/**
 * Unescape `\@`, which authors use to keep TypeScript from reading a tag.
 */
function unescapeJSDoc(value: string): string {
    return value.replace(/\\@/, "@");
}
