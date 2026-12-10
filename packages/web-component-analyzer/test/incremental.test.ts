/**
 * @file Cached analysis across snapshots follows edits to files it read indirectly.
 */

import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { analyzeSourceFile, createAnalyzerCache } from "#index";

import { createFileSystemLayer } from "typescript/fs";
import {
    API,
    ModuleKind,
    ModuleResolutionKind,
    type FileNotifications,
    type Snapshot,
} from "typescript/sync";
import { expect, onTestFinished, test } from "vitest";

const cwd = fileURLToPath(new URL("./fixtures/", import.meta.url));
const path = (fileName: string) => resolve(cwd, fileName);

/**
 * In-memory files with one analyzer cache that outlives each snapshot.
 */
function open(files: Record<string, string>, rootFiles: string[]) {
    const api = new API({ cwd });
    const cache = createAnalyzerCache();
    let snapshot: Snapshot = api.createSnapshot({
        fileSystem: createFileSystemLayer(
            Object.entries(files).map(([name, text]) => [path(name), text] as const),
        ),
        createPrograms: [
            {
                rootFiles: rootFiles.map(path),
                compilerOptions: {
                    module: ModuleKind.Preserve,
                    moduleResolution: ModuleResolutionKind.Bundler,
                    strict: true,
                },
            },
        ],
    });

    onTestFinished(() => {
        snapshot.dispose();
        api.close();
    });

    return {
        cache,
        analyze(fileName: string) {
            const { program, checker } = snapshot.getProjects()[0]!;
            const sourceFile = program.getSourceFile(path(fileName))!;

            return analyzeSourceFile(sourceFile, { program, checker, cache }).componentDefinitions;
        },
        edit(fileName: string, text: string, kind: keyof FileNotifications = "changed"): void {
            const next = snapshot.update({
                fileSystem: createFileSystemLayer([[path(fileName), text]]),
                fileNotifications: { [kind]: [path(fileName)] },
                ensurePrograms: true,
            });

            snapshot.dispose();
            snapshot = next;
        },
    };
}

const memberNames = (definition: { declaration?: { members: { propName?: string }[] } }) =>
    definition.declaration?.members.map((member) => member.propName).sort();

test("a tag name read from an imported constant follows edits to that constant", () => {
    const session = open(
        {
            "tag.ts": `export const TAG = "x-first";`,
            "el.ts": `
                import { TAG } from "./tag";
                class XElement extends HTMLElement {}
                customElements.define(TAG, XElement);
            `,
        },
        ["el.ts"],
    );

    expect(session.analyze("el.ts").map((definition) => definition.tagName)).toEqual(["x-first"]);

    session.edit("tag.ts", `export const TAG = "x-second";`);

    expect(session.analyze("el.ts").map((definition) => definition.tagName)).toEqual(["x-second"]);
});

test("a definition imported through a barrel follows the barrel's re-export", () => {
    const session = open(
        {
            "one.ts": `export class XElement extends HTMLElement { one: number = 1; }`,
            "two.ts": `export class XElement extends HTMLElement { two: string = ""; }`,
            "barrel.ts": `export { XElement } from "./one";`,
            "el.ts": `
                import { XElement } from "./barrel";
                customElements.define("x-el", XElement);
            `,
        },
        ["el.ts", "one.ts", "two.ts"],
    );

    expect(memberNames(session.analyze("el.ts")[0]!)).toEqual(["one"]);

    session.edit("barrel.ts", `export { XElement } from "./two";`);

    expect(memberNames(session.analyze("el.ts")[0]!)).toEqual(["two"]);
});

test("a base class that was missing is picked up once its file appears", () => {
    const session = open(
        {
            "el.ts": `
                import { Base } from "./base";
                class XElement extends Base { own: number = 1; }
                customElements.define("x-el", XElement);
            `,
        },
        ["el.ts"],
    );

    expect(memberNames(session.analyze("el.ts")[0]!)).toEqual(["own"]);

    session.edit(
        "base.ts",
        `export class Base extends HTMLElement { inherited: string = ""; }`,
        "created",
    );

    expect(memberNames(session.analyze("el.ts")[0]!)).toEqual(["inherited", "own"]);
});

test("unrelated edits keep cached declarations", () => {
    const session = open(
        {
            "other.ts": `export const unrelated = 1;`,
            "el.ts": `
                class XElement extends HTMLElement { own: number = 1; }
                customElements.define("x-el", XElement);
            `,
        },
        ["el.ts", "other.ts"],
    );

    const before = session.analyze("el.ts")[0]!.declaration;

    session.edit("other.ts", `export const unrelated = 2;`);

    expect(session.analyze("el.ts")[0]!.declaration).toBe(before);
});
