/**
 * @file Reads the `ts-lit-plugin` entry from a project's tsconfig `plugins`.
 */

import type { LitAnalyzerUserConfig } from "#config";

import type { Expression, Node } from "typescript/ast";
import { SyntaxKind } from "typescript/ast";
import {
    isArrayLiteralExpression,
    isExpressionStatement,
    isNumericLiteral,
    isObjectLiteralExpression,
    isPrefixUnaryExpression,
    isPropertyAssignment,
    isStringLiteral,
} from "typescript/ast/is";
import type { Program } from "typescript/sync";

export const PLUGIN_NAMES: readonly string[] = ["ts-lit-plugin", "@goauthentik/lit-analyzer"];

/**
 * Converts a parsed JSON node to a value.
 */
function jsonValue(node: Node): unknown {
    if (isObjectLiteralExpression(node)) {
        const result: Record<string, unknown> = {};

        for (const property of node.properties) {
            if (!isPropertyAssignment(property)) continue;

            const { name } = property;
            const key = isStringLiteral(name) ? name.text : name.getText();

            result[key] = jsonValue(property.initializer);
        }

        return result;
    }

    if (isArrayLiteralExpression(node)) return node.elements.map(jsonValue);
    if (isStringLiteral(node)) return node.text;
    if (isNumericLiteral(node)) return Number(node.text);

    if (isPrefixUnaryExpression(node) && node.operator === SyntaxKind.MinusToken) {
        return -Number(jsonValue(node.operand));
    }

    switch (node.kind) {
        case SyntaxKind.TrueKeyword:
            return true;
        case SyntaxKind.FalseKeyword:
            return false;
        default:
            return null;
    }
}

function rootExpression(node: Node): Expression | undefined {
    let found: Expression | undefined;

    node.forEachChild((child) => {
        if (!found && isExpressionStatement(child)) found = child.expression;
    });

    return found;
}

/**
 * The analyzer options in the first config, root before `extends`, that declares the plugin.
 */
export function readPluginConfig(program: Program): LitAnalyzerUserConfig | undefined {
    for (const fileName of program.getConfigFileNames()) {
        const sourceFile = program.getConfigSourceFile(fileName);
        const root = sourceFile && rootExpression(sourceFile);

        if (!root) continue;

        const config = jsonValue(root) as {
            compilerOptions?: { plugins?: ({ name?: string } & LitAnalyzerUserConfig)[] };
        } | null;
        const plugin = config?.compilerOptions?.plugins?.find(
            (entry) => entry.name !== undefined && PLUGIN_NAMES.includes(entry.name),
        );

        if (plugin) {
            const { name: _name, ...options } = plugin;

            return options;
        }
    }

    return undefined;
}
