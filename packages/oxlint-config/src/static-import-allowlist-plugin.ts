/**
 * @file The `goauthentik/static-import-allowlist` rule: in the files it is scoped to, a _static_
 *   import may only name an allowed specifier. Dynamic `import()` and `import type` are always
 *   allowed, which is the whole point — the rule exists for modules whose job is to name other
 *   modules lazily, such as a route table's `*.routes.ts`. `no-restricted-imports` cannot express
 *   this: it reports a dynamic `import()` the same as a static one.
 */

import type { AstNode, Rule, RuleContext } from "./plugin-types.js";

interface AllowlistOptions {
    /**
     * Specifier prefixes a static import may name. A trailing `*` matches any suffix.
     */
    allow?: string[];
    /**
     * Appended to the report, to say what the file should do instead.
     */
    message?: string;
}

function readOptions(context: RuleContext): Required<AllowlistOptions> {
    const [options] = context.options as [AllowlistOptions | undefined];

    return {
        allow: options?.allow ?? [],
        message: options?.message ?? "",
    };
}

/**
 * Does `specifier` match one of the allowed prefixes?
 *
 * @param specifier The imported module specifier.
 * @param allow The allowed specifiers; a trailing `*` makes one a prefix.
 */
export function isAllowedSpecifier(specifier: string, allow: readonly string[]): boolean {
    return allow.some((pattern) => {
        if (!pattern.endsWith("*")) return specifier === pattern;

        return specifier.startsWith(pattern.slice(0, -1));
    });
}

export const staticImportAllowlistRule: Rule = {
    meta: {
        name: "static-import-allowlist",
        type: "problem",
        schema: [
            {
                type: "object",
                properties: {
                    allow: { type: "array", items: { type: "string" } },
                    message: { type: "string" },
                },
                additionalProperties: false,
            },
        ],
    },
    create(context) {
        const { allow, message } = readOptions(context);

        return {
            ImportDeclaration(node: AstNode) {
                // `import type` is erased at build time, so it cannot pull a module into a bundle.
                if (node.importKind === "type") return;

                const specifier = node.source?.value;

                if (typeof specifier !== "string") return;

                // A side-effect-only import still executes the module.
                if (isAllowedSpecifier(specifier, allow)) return;

                context.report({
                    node,
                    message: message
                        ? `"${specifier}" cannot be imported statically here. ${message}`
                        : `"${specifier}" cannot be imported statically here.`,
                });
            },
        };
    },
};

export default staticImportAllowlistRule;
