/**
 * @file Heritage clause traversal.
 */

import type { ComponentDeclaration, ComponentHeritageClause } from "#model";

/**
 * Visit every heritage clause in the inheritance chain, depth first.
 */
export function visitAllHeritageClauses(
    declaration: ComponentDeclaration,
    visitor: (clause: ComponentHeritageClause) => void,
    seen = new Set<ComponentDeclaration>(),
): void {
    if (seen.has(declaration)) return;
    seen.add(declaration);

    for (const clause of declaration.heritageClauses) {
        visitor(clause);

        if (clause.declaration) visitAllHeritageClauses(clause.declaration, visitor, seen);
    }
}

export function getSuperclassHeritageClause(
    declaration: ComponentDeclaration,
): ComponentHeritageClause | undefined {
    return (
        declaration.heritageClauses.find(
            (clause) => clause.kind === "extends" && clause.declaration?.kind === "class",
        ) ??
        declaration.heritageClauses.find(
            (clause) => clause.kind === "extends" && !clause.declaration,
        )
    );
}

export function getMixinHeritageClauses(
    declaration: ComponentDeclaration,
): ComponentHeritageClause[] {
    return declaration.heritageClauses.filter(
        (clause) => clause.kind === "mixin" || clause.declaration?.kind === "mixin",
    );
}

export function getExtendsHeritageClauses(
    declaration: ComponentDeclaration,
): ComponentHeritageClause[] {
    return declaration.heritageClauses.filter((clause) => clause.kind === "extends");
}

function collectClauses(
    declaration: ComponentDeclaration,
    kind: ComponentHeritageClause["kind"],
): ComponentHeritageClause[] {
    const clauses: ComponentHeritageClause[] = [];

    visitAllHeritageClauses(declaration, (clause) => {
        if (clause.kind === kind) clauses.push(clause);
    });

    return clauses;
}

export function getMixinHeritageClausesInChain(
    declaration: ComponentDeclaration,
): ComponentHeritageClause[] {
    return collectClauses(declaration, "mixin");
}

export function getExtendsHeritageClausesInChain(
    declaration: ComponentDeclaration,
): ComponentHeritageClause[] {
    return collectClauses(declaration, "extends");
}
