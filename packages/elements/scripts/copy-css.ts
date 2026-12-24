import { cp, readdir } from "node:fs/promises";
import path, { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const relativeDirname = dirname(fileURLToPath(import.meta.url));
const PackageRoot = resolve(relativeDirname, "..");

async function getAllCssFiles() {
    const srcDir = resolve(PackageRoot, "src");

    const entries = await readdir(srcDir, {
        recursive: true,
        withFileTypes: true,
    });

    return entries
        .filter((entry) => entry.isFile())
        .filter((entry) => entry.name.endsWith(".root.css"))
        .map((entry) =>
            path.join("./src", path.relative(srcDir, path.join(entry.parentPath, entry.name))),
        );
}

const sourceToDist = (c: string) => `dist/${c.split("/").slice(1).join("/")}`;

async function copyAllCssToDist(cssSourceFiles: string[]) {
    return await Promise.allSettled(cssSourceFiles.map((c) => cp(c, sourceToDist(c))));
}

const cssSourceFiles = await getAllCssFiles();
const result = await copyAllCssToDist(cssSourceFiles);
process.exit(result.every((r) => r.status === "fulfilled") ? 0 : 1);
