/**
 * @file Records which source files a cached computation read nodes from.
 */

import type { Node, SourceFile } from "typescript/ast";

/**
 * Files a computation depended on, and whether a reference failed to resolve
 * (which a newly added file could change).
 */
export interface Dependencies {
    readonly files: Set<SourceFile>;
    unresolved: boolean;
    /**
     * The program file list when an unresolved reference was seen.
     */
    fileListKey?: string;
}

const active: Dependencies[] = [];

/**
 * Runs `compute`, collecting the files of every node resolved through
 * {@linkcode recordNode} while it runs. Nested trackers also report to their parents.
 */
export function trackDependencies<T>(compute: () => T): { value: T; dependencies: Dependencies } {
    const dependencies: Dependencies = { files: new Set(), unresolved: false };

    active.push(dependencies);

    try {
        return { value: compute(), dependencies };
    } finally {
        active.pop();
    }
}

export function recordNode(node: Node | undefined): void {
    if (!node || active.length === 0) return;

    const file = node.getSourceFile();

    for (const dependencies of active) dependencies.files.add(file);
}

export function recordUnresolved(): void {
    for (const dependencies of active) dependencies.unresolved = true;
}

/**
 * Adds a finished computation's dependencies to the ones being collected, for cache hits
 * inside a tracked computation.
 */
export function recordDependencies(dependencies: Dependencies): void {
    for (const outer of active) {
        for (const file of dependencies.files) outer.files.add(file);
        if (dependencies.unresolved) outer.unresolved = true;
    }
}
