/**
 * @file Runs rules over documents and components in priority order.
 */

import { isRuleEnabled, type LitAnalyzerRuleId } from "#config";
import type { HtmlDocument } from "#parse/document/html-document";
import type { RuleModule, RuleModuleContext, RuleModuleImplementation } from "#rules/rule";
import type { RuleDiagnostic } from "#types/diagnostic";
import { type HtmlNode, HtmlNodeKind } from "#types/html-node";

import type {
    ComponentDeclaration,
    ComponentDefinition,
} from "@goauthentik/web-component-analyzer";

export interface ReportedRuleDiagnostic {
    source: LitAnalyzerRuleId;
    diagnostic: RuleDiagnostic;
}

export type RuleBaseContext = Omit<RuleModuleContext, "report" | "break">;

const PRIORITY = { low: 0, medium: 1, high: 2 } as const;

const priorityOf = (rule: RuleModule): number => PRIORITY[rule.meta?.priority ?? "low"];

type VisitName = keyof RuleModuleImplementation;
type VisitArg<K extends VisitName> = Parameters<NonNullable<RuleModuleImplementation[K]>>[0];

export class RuleCollection {
    #rules: RuleModule[];

    public constructor(rules: readonly RuleModule[]) {
        this.#rules = rules.toSorted((a, b) => priorityOf(b) - priorityOf(a));
    }

    /**
     * Invokes `visit` on each enabled rule until one reports or breaks.
     */
    #invoke<K extends VisitName>(
        visit: K,
        argument: VisitArg<K>,
        base: RuleBaseContext,
        out: ReportedRuleDiagnostic[],
    ): void {
        let stop = false;
        let current: LitAnalyzerRuleId | undefined;

        const context: RuleModuleContext = {
            ...base,
            report(diagnostic) {
                if (current) out.push({ diagnostic, source: current });
                stop = true;
            },
            break() {
                stop = true;
            },
        };

        for (const rule of this.#rules) {
            const fn = rule[visit] as
                | ((arg: VisitArg<K>, ctx: RuleModuleContext) => void)
                | undefined;

            if (fn && isRuleEnabled(base.config, rule.id)) {
                current = rule.id;
                fn.call(rule, argument, context);
            }

            if (stop) break;
        }
    }

    public getDiagnosticsFromDeclaration(
        declaration: ComponentDeclaration,
        base: RuleBaseContext,
    ): ReportedRuleDiagnostic[] {
        const out: ReportedRuleDiagnostic[] = [];

        this.#invoke("visitComponentDeclaration", declaration, base, out);

        for (const member of declaration.members) {
            if (member.node.getSourceFile().fileName === base.file.fileName) {
                this.#invoke("visitComponentMember", member, base, out);
            }
        }

        return out;
    }

    public getDiagnosticsFromDefinition(
        definition: ComponentDefinition,
        base: RuleBaseContext,
    ): ReportedRuleDiagnostic[] {
        const out: ReportedRuleDiagnostic[] = [];

        if (definition.sourceFile.fileName === base.file.fileName) {
            this.#invoke("visitComponentDefinition", definition, base, out);
        }

        return out;
    }

    public getDiagnosticsFromDocument(
        document: HtmlDocument,
        base: RuleBaseContext,
    ): ReportedRuleDiagnostic[] {
        const out: ReportedRuleDiagnostic[] = [];

        const visitNodes = (nodes: readonly HtmlNode[]): void => {
            for (const node of nodes) {
                // SVG data is incomplete.
                if (node.kind === HtmlNodeKind.SVG) continue;

                this.#invoke("visitHtmlNode", node, base, out);

                for (const attr of node.attributes) {
                    this.#invoke("visitHtmlAttribute", attr, base, out);

                    if (attr.assignment) {
                        this.#invoke("visitHtmlAssignment", attr.assignment, base, out);
                    }
                }

                visitNodes(node.children);
            }
        };

        visitNodes(document.rootNodes);

        return out;
    }
}
