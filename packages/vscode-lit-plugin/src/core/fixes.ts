/**
 * @file Converts analyzer rule fixes into source file text edits.
 */

import {
    documentRangeToSFRange,
    type LitDiagnostic,
    rangeFromHtmlNodeAttr,
    rangeFromNode,
    type RuleFix,
    type RuleFixAction,
} from "@goauthentik/lit-analyzer";

import type { SourceFile } from "typescript/ast";
import {
    isImportDeclaration,
    isInterfaceDeclaration,
    isModuleBlock,
    isModuleDeclaration,
} from "typescript/ast/is";

/**
 * A replacement of `[start, end)` in a source file.
 */
export interface SourceFileEdit {
    file: SourceFile;
    start: number;
    end: number;
    newText: string;
}

/**
 * The fixes a diagnostic offers, or none.
 */
export function diagnosticFixes(diagnostic: LitDiagnostic): RuleFix[] {
    if (!diagnostic.fix) return [];

    const fixes = diagnostic.fix();

    return Array.isArray(fixes) ? fixes : [fixes];
}

/**
 * Text edits for every action of a fix, possibly in several files.
 */
export function fixEdits(fix: RuleFix, diagnostic: LitDiagnostic): SourceFileEdit[] {
    return fix.actions.flatMap((action) => actionEdits(action, diagnostic.file));
}

function quoteValue(value: string): string {
    return /^(["']).*\1$/s.test(value) ? value : `"${value}"`;
}

function lastImportEnd(file: SourceFile): number {
    let end = 0;

    for (const statement of file.statements) {
        if (isImportDeclaration(statement)) end = statement.end;
    }

    return end;
}

export function actionEdits(action: RuleFixAction, file: SourceFile): SourceFileEdit[] {
    switch (action.kind) {
        case "changeTagName": {
            const { document, location } = action.htmlNode;
            const edits = [
                {
                    file,
                    ...documentRangeToSFRange(document, location.name),
                    newText: action.newName,
                },
            ];

            if (location.endTag) {
                edits.push({
                    file,
                    ...documentRangeToSFRange(document, {
                        start: location.endTag.start + 2,
                        end: location.endTag.end - 1,
                    }),
                    newText: action.newName,
                });
            }

            return edits;
        }

        case "addAttribute": {
            const { document, location } = action.htmlNode;
            const range = documentRangeToSFRange(document, {
                start: location.name.end,
                end: location.name.end,
            });
            const value = action.value === undefined ? "" : `=${quoteValue(action.value)}`;

            return [{ file, ...range, newText: ` ${action.name}${value}` }];
        }

        case "changeAttributeName":
            return [{ file, ...rangeFromHtmlNodeAttr(action.htmlAttr), newText: action.newName }];

        case "changeAttributeModifier": {
            const { document, location } = action.htmlAttr;

            return [
                {
                    file,
                    ...documentRangeToSFRange(document, {
                        start: location.start,
                        end: location.name.start,
                    }),
                    newText: action.newModifier,
                },
            ];
        }

        case "changeAssignment": {
            const { assignment } = action;

            if (!assignment.location) return [];

            return [
                {
                    file,
                    // Inside the `${` and `}` of the binding.
                    ...documentRangeToSFRange(assignment.htmlAttr.document, {
                        start: assignment.location.start + 2,
                        end: assignment.location.end - 1,
                    }),
                    newText: action.newValue,
                },
            ];
        }

        case "changeIdentifier":
            return [
                {
                    file: action.identifier.getSourceFile(),
                    ...rangeFromNode(action.identifier),
                    newText: action.newText,
                },
            ];

        case "changeRange":
            return [{ file, ...action.range, newText: action.newText }];

        case "import": {
            const position = lastImportEnd(action.file);
            const prefix = position === 0 ? "" : "\n";
            const suffix = position === 0 ? "\n" : "";

            return [
                {
                    file: action.file,
                    start: position,
                    end: position,
                    newText: `${prefix}import "${action.path}";${suffix}`,
                },
            ];
        }

        case "extendGlobalDeclaration":
            return extendGlobalDeclarationEdits(action);
    }
}

function extendGlobalDeclarationEdits(
    action: Extract<RuleFixAction, { kind: "extendGlobalDeclaration" }>,
): SourceFileEdit[] {
    const { file } = action;

    if (!file) return [];

    const members = action.newMembers.map((member) => `\n        ${member}`).join("");
    const declaration = `\n    interface ${action.name} {${members}\n    }`;

    const globalModule = file.statements.find(
        (statement) => isModuleDeclaration(statement) && statement.name.text === "global",
    );

    if (!globalModule || !isModuleDeclaration(globalModule)) {
        return [
            {
                file,
                start: file.end,
                end: file.end,
                newText: `\n\ndeclare global {${declaration}\n}\n`,
            },
        ];
    }

    const { body } = globalModule;

    if (!body || !isModuleBlock(body)) return [];

    const existing = body.statements.find(
        (statement) => isInterfaceDeclaration(statement) && statement.name.text === action.name,
    );

    if (!existing || !isInterfaceDeclaration(existing)) {
        const afterBrace = body.getStart() + 1;

        return [{ file, start: afterBrace, end: afterBrace, newText: declaration }];
    }

    const openBrace = file.text.indexOf("{", existing.name.end);

    if (openBrace === -1) return [];

    return [{ file, start: openBrace + 1, end: openBrace + 1, newText: members }];
}
