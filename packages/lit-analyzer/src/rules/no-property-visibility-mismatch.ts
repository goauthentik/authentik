/**
 * @file Flags `@property` on non-public members and `@internalProperty` on public ones.
 */

import type { RuleModule } from "#rules/rule";
import type { RuleFix, RuleFixAction } from "#types/diagnostic";
import { findChild, getNodeIdentifier } from "#util/ast";
import { makeSourceFileRange, rangeFromNode } from "#util/range";

import type { ComponentMember } from "@goauthentik/web-component-analyzer";

import { SyntaxKind } from "typescript/ast";
import {
    isObjectLiteralExpression,
    isPropertyDeclaration,
    isSpreadAssignment,
} from "typescript/ast/is";

const MODIFIERS = ["protected", "private"];

function makeNonPublic(member: ComponentMember): RuleFix[] {
    const declaration = member.node;

    if (!isPropertyDeclaration(declaration)) return [];

    const publicModifier = declaration.modifiers?.find(
        (modifier) => modifier.kind === SyntaxKind.PublicKeyword,
    );

    if (publicModifier) {
        return MODIFIERS.map((keyword) => ({
            message: `Change to '${keyword}'`,
            actions: [
                { kind: "changeRange", range: rangeFromNode(publicModifier), newText: keyword },
            ],
        }));
    }

    const start = declaration.name.getStart();

    return MODIFIERS.map((keyword) => ({
        message: `Add '${keyword}' modifier`,
        actions: [
            {
                kind: "changeRange",
                range: makeSourceFileRange({ start, end: start }),
                newText: `${keyword} `,
            },
        ],
    }));
}

const rule: RuleModule = {
    id: "no-property-visibility-mismatch",
    meta: { priority: "medium" },
    visitComponentMember(member, context) {
        if (member.kind !== "property") return;

        const decorator = member.meta?.node?.decorator;
        const identifier = decorator ? getNodeIdentifier(decorator) : undefined;

        if (!identifier || identifier.getSourceFile().fileName !== context.file.fileName) return;

        const decoratorName = identifier.text;

        if (
            decoratorName === "internalProperty" &&
            (member.visibility === "public" || member.visibility === undefined)
        ) {
            const inJsFile = context.file.fileName.endsWith(".js");

            context.report({
                location: rangeFromNode(identifier),
                message: `'${member.propName}' is marked as an internal property (@internalProperty) but is publicly accessible.`,
                ...(inJsFile
                    ? {}
                    : {
                          fixMessage: "Change the property access to 'private' or 'protected'?",
                          fix: () => makeNonPublic(member),
                      }),
            });
        } else if (decoratorName === "property" && member.visibility !== "public") {
            context.report({
                location: rangeFromNode(identifier),
                message: `'${member.propName}' is not publicly accessible but is marked as a public property (@property).`,
                fixMessage: "Use the '@internalProperty' decorator instead?",
                fix: () => {
                    const newText = "internalProperty";
                    const actions: RuleFixAction[] = [
                        { kind: "changeIdentifier", identifier, newText },
                    ];
                    const config = findChild(identifier.parent, isObjectLiteralExpression);

                    // `hasChanged` is the only option both decorators share.
                    if (
                        config &&
                        isObjectLiteralExpression(config) &&
                        !config.properties.some(
                            (property) =>
                                !isSpreadAssignment(property) &&
                                property.name.getText() === "hasChanged",
                        )
                    ) {
                        actions.push({
                            kind: "changeRange",
                            range: rangeFromNode(config),
                            newText: "",
                        });
                    }

                    return { message: `Change to '${newText}'`, actions };
                },
            });
        }
    },
};

export default rule;
