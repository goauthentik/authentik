/**
 * @file LitAnalyzer.update() across snapshots of one program.
 */

import { resolve } from "node:path";

import { LitAnalyzer } from "#analyzer";
import { fixtures } from "#test/helpers/compile";
import type { LitDiagnostic } from "#types/diagnostic";

import { createFileSystemLayer } from "typescript/fs";
import {
    API,
    ModuleKind,
    ModuleResolutionKind,
    type Project,
    type Snapshot,
} from "typescript/sync";
import { expect, onTestFinished, test } from "vitest";

const FILES = {
    "base.ts": `export class Base extends HTMLElement { value: number = 0; }`,
    "a.ts": `
        import { Base } from "./base";
        export class AElement extends Base { count: number = 0; }
        customElements.define("a-el", AElement);
        declare global { interface HTMLElementTagNameMap { "a-el": AElement } }
    `,
    "c.ts": `
        export class CElement extends HTMLElement { label: string = ""; }
        customElements.define("c-el", CElement);
        declare global { interface HTMLElementTagNameMap { "c-el": CElement } }
    `,
    "b.ts": `
        import "./a";
        import "./c";
        html\`<a-el .count=\${1} .value=\${2}></a-el><c-el .label=\${"x"}></c-el>\`;
    `,
};

type FileName = keyof typeof FILES;

const path = (fileName: string) => resolve(fixtures, fileName);

/**
 * A snapshot of {@linkcode FILES} that can be edited, and an analyzer following it.
 */
function open() {
    const api = new API({ cwd: fixtures });
    let snapshot: Snapshot = api.createSnapshot({
        fileSystem: createFileSystemLayer(
            Object.entries(FILES).map(([name, text]) => [path(name as FileName), text] as const),
        ),
        createPrograms: [
            {
                rootFiles: Object.keys(FILES).map((name) => path(name as FileName)),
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

    const project = (): Project => snapshot.getProjects()[0]!;
    const analyzer = new LitAnalyzer({
        program: project().program,
        checker: project().checker,
        config: { rules: { "no-missing-import": true } },
    });

    return {
        analyzer,
        diagnostics(fileName: FileName): string[] {
            const sourceFile = project().program.getSourceFile(path(fileName))!;

            return analyzer
                .getDiagnosticsInFile(sourceFile)
                .map((diagnostic: LitDiagnostic) => `${diagnostic.source}: ${diagnostic.message}`);
        },
        edit(fileName: string, text: string, kind: "changed" | "created" = "changed"): void {
            const next = snapshot.update({
                fileSystem: createFileSystemLayer([[path(fileName), text]]),
                fileNotifications: { [kind]: [path(fileName)] },
                ensurePrograms: true,
            });
            const { program, checker } = next.getProjects()[0]!;

            analyzer.update({ program, checker });
            snapshot.dispose();
            snapshot = next;
        },
    };
}

test("a property type change in one file reaches bindings in another", () => {
    const session = open();

    expect(session.diagnostics("b.ts")).toEqual([]);

    session.edit("a.ts", FILES["a.ts"].replace("count: number = 0", 'count: string = ""'));

    const diagnostics = session.diagnostics("b.ts");

    expect(diagnostics).toHaveLength(1);
    expect(diagnostics[0]).toBe(
        "no-incompatible-type-binding: Type '1' is not assignable to 'string'",
    );
});

test("a base class change reaches subclasses in unchanged files", () => {
    const session = open();

    expect(session.diagnostics("b.ts")).toEqual([]);

    session.edit("base.ts", FILES["base.ts"].replace("value: number = 0", 'value: string = ""'));

    const diagnostics = session.diagnostics("b.ts");

    expect(diagnostics).toHaveLength(1);
    expect(diagnostics[0]).toBe(
        "no-incompatible-type-binding: Type '2' is not assignable to 'string'",
    );

    session.edit("base.ts", `${FILES["base.ts"]} export class Unrelated {}`);

    expect(session.diagnostics("b.ts")).toEqual([]);
});

test("unchanged declarations are reused while changed ones are not", () => {
    const session = open();
    const declarationOf = (tagName: string) =>
        session.analyzer.definitionStore.getDefinitionForTagName(tagName)?.declaration;

    session.diagnostics("b.ts");

    const a = declarationOf("a-el");
    const c = declarationOf("c-el");

    expect(a).toBeDefined();
    expect(c).toBeDefined();

    session.edit("a.ts", `${FILES["a.ts"]}\n// edited`);
    session.diagnostics("b.ts");

    expect(declarationOf("c-el")).toBe(c);
    expect(declarationOf("a-el")).not.toBe(a);
    expect(declarationOf("a-el")?.members.map((member) => member.propName)).toEqual(
        expect.arrayContaining(["count", "value"]),
    );
});

test("an import that starts resolving to a new file brings its definitions into scope", () => {
    const session = open();

    session.edit(
        "c.ts",
        FILES["c.ts"] +
            `\nexport class EElement extends HTMLElement {}\ncustomElements.define("e-el", EElement);`,
    );
    session.edit("b.ts", `import "./d";\nhtml\`<e-el></e-el>\`;`);

    expect(session.diagnostics("b.ts")).toEqual(["no-missing-import: Missing import for <e-el>"]);

    session.edit("d.ts", `import "./c";`, "created");

    expect(session.diagnostics("b.ts")).toEqual([]);
});
