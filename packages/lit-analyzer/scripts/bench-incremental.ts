/**
 * @file Times LitAnalyzer.update() against a fresh analyzer on the authentik web project.
 *   Usage: node scripts/bench-incremental.ts [path/to/web]
 */

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { LitAnalyzer } from "#analyzer";

import { createFileSystemLayer } from "typescript/fs";
import { API, type Project, type Snapshot } from "typescript/sync";

const webRoot = resolve(process.argv[2] ?? fileURLToPath(new URL("../../../web", import.meta.url)));
const EVENT_LIST = resolve(webRoot, "src/admin/events/EventListPage.ts");
const BOUND_POLICIES = resolve(webRoot, "src/admin/policies/BoundPoliciesList.ts");
const LABEL = resolve(webRoot, "src/elements/Label_impl/Label.ts");

function time<T>(label: string, callback: () => T): T {
    const start = performance.now();
    const result = callback();

    const elapsed = (performance.now() - start).toFixed(0).padStart(6);
    const suffix = typeof result === "number" ? `  (${result} diagnostics)` : "";

    console.log(`${label.padEnd(56)} ${elapsed}ms${suffix}`);

    return result;
}

const api = new API({ cwd: webRoot });
const overlay = new Map<string, string>();
let snapshot: Snapshot = time("open snapshot", () =>
    api.createSnapshot({ openProjects: [resolve(webRoot, "tsconfig.json")] }),
);

const projectOf = (current: Snapshot): Project => current.getProjects()[0]!;
const diagnose = (analyzer: LitAnalyzer, project: Project, fileName: string) =>
    analyzer.getDiagnosticsInFile(project.program.getSourceFile(fileName)!).length;

let project = projectOf(snapshot);
const analyzer = new LitAnalyzer({ program: project.program, checker: project.checker });

time("first diagnostics: EventListPage", () => diagnose(analyzer, project, EVENT_LIST));
time("repeat diagnostics: EventListPage", () => diagnose(analyzer, project, EVENT_LIST));

function edit(fileName: string, round: number): void {
    overlay.set(fileName, `${readFileSync(fileName, "utf8")}\n// bench edit ${round}\n`);

    const next = time(`snapshot.update (${fileName.slice(webRoot.length + 1)})`, () =>
        snapshot.update({
            fileSystem: createFileSystemLayer([...overlay]),
            fileNotifications: { changed: [fileName] },
            ensurePrograms: true,
        }),
    );
    const nextProject = projectOf(next);

    time("  update() + diagnostics: EventListPage", () => {
        analyzer.update({ program: nextProject.program, checker: nextProject.checker });

        return diagnose(analyzer, nextProject, EVENT_LIST);
    });
    time("  diagnostics: BoundPoliciesList", () => diagnose(analyzer, nextProject, BOUND_POLICIES));
    time("  fresh analyzer diagnostics: EventListPage (old path)", () =>
        diagnose(
            new LitAnalyzer({ program: nextProject.program, checker: nextProject.checker }),
            nextProject,
            EVENT_LIST,
        ),
    );

    snapshot.dispose();
    snapshot = next;
    project = nextProject;
}

edit(EVENT_LIST, 1);
edit(EVENT_LIST, 2);
edit(LABEL, 3);

snapshot.dispose();
api.close();
