/**
 * @file Owns the TypeScript 7 API connection and the snapshot analyzers read from.
 */

import { resolve } from "node:path";

import type { SourceFile } from "typescript/ast";
import { createFileSystemLayer } from "typescript/fs";
import {
    API,
    type Checker,
    ModuleKind,
    type Program,
    type Project,
    type RawCompilerOptions,
    ScriptTarget,
    type Snapshot,
} from "typescript/sync";

interface SessionInitBase {
    /**
     * Directory the compiler resolves relative paths against.
     */
    cwd?: string;
}

export interface ProjectSessionInit extends SessionInitBase {
    /**
     * `tsconfig.json` files to open as projects.
     */
    projects: readonly string[];
}

export interface VirtualSessionInit extends SessionInitBase {
    /**
     * In-memory files, keyed by path relative to `cwd`, layered over the host
     * filesystem so imports still resolve from `node_modules`.
     */
    files: Readonly<Record<string, string>>;
    compilerOptions?: RawCompilerOptions;
}

export type AnalyzerSessionInit = ProjectSessionInit | VirtualSessionInit;

export const DEFAULT_COMPILER_OPTIONS = {
    target: ScriptTarget.ES2022,
    module: ModuleKind.NodeNext,
    strict: true,
    experimentalDecorators: true,
    useDefineForClassFields: false,
    skipLibCheck: true,
    allowJs: true,
    checkJs: true,
} as const satisfies RawCompilerOptions;

/**
 * A disposable view of one or more TypeScript projects.
 *
 * Program, checker and node handles are only valid for the snapshot that
 * produced them. Call {@linkcode AnalyzerSession.refresh} after files change
 * and drop anything read from the previous snapshot.
 */
export class AnalyzerSession implements Disposable {
    public readonly cwd: string;

    #api: API;
    #snapshot: Snapshot;

    public constructor(init: AnalyzerSessionInit) {
        const cwd = init.cwd ?? process.cwd();

        this.cwd = cwd;
        this.#api = new API({ cwd });

        if ("projects" in init) {
            this.#snapshot = this.#api.createSnapshot({
                openProjects: init.projects.map((file) => resolve(cwd, file)),
            });

            return;
        }

        const entries = Object.entries(init.files).map(
            ([fileName, content]) => [resolve(cwd, fileName), content] as const,
        );

        this.#snapshot = this.#api.createSnapshot({
            fileSystem: createFileSystemLayer(entries),
            createPrograms: [
                {
                    rootFiles: entries.map(([fileName]) => fileName),
                    compilerOptions: { ...DEFAULT_COMPILER_OPTIONS, ...init.compilerOptions },
                },
            ],
        });
    }

    public get projects(): readonly Project[] {
        return this.#snapshot.getProjects();
    }

    /**
     * The project whose program contains the given file, if any.
     */
    public projectFor(fileName: string): Project | undefined {
        const path = resolve(this.cwd, fileName);

        return this.projects.find((project) => project.program.getSourceFile(path));
    }

    public sourceFile(
        fileName: string,
    ): { sourceFile: SourceFile; program: Program; checker: Checker } | undefined {
        const project = this.projectFor(fileName);
        const sourceFile = project?.program.getSourceFile(resolve(this.cwd, fileName));

        if (!project || !sourceFile) return undefined;

        return { sourceFile, program: project.program, checker: project.checker };
    }

    /**
     * Replace the snapshot after files change on disk.
     */
    public refresh(changedFiles: readonly string[] = []): void {
        const next = this.#snapshot.update({
            fileNotifications: {
                changed: changedFiles.map((file) => resolve(this.cwd, file)),
            },
            ensurePrograms: true,
        });

        this.#snapshot[Symbol.dispose]();
        this.#snapshot = next;
    }

    public [Symbol.dispose](): void {
        this.#snapshot[Symbol.dispose]();
        this.#api.close();
    }
}
