#!/usr/bin/env node

/**
 * @file Generate TypeScript types for blueprints from `blueprints/schema.json`.
 */

import { appendFile, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";

import { compile } from "json-schema-to-typescript";

const PackageRoot = resolve(import.meta.dirname, "..");
const SchemaPath = resolve(PackageRoot, "../../blueprints/schema.json");

/**
 * Drop schema titles and IDs, otherwise every field becomes its own exported type alias
 * (`Name`, `Domain`, ...), which clashes with the API models.
 */
function stripNames(value: unknown): unknown {
    if (Array.isArray(value)) return value.map(stripNames);
    if (!value || typeof value !== "object") return value;
    return Object.fromEntries(
        Object.entries(value)
            .filter(([key, v]) => !((key === "title" || key === "$id") && typeof v === "string"))
            .map(([key, v]) => [key, stripNames(v)]),
    );
}

const schema = stripNames(JSON.parse(await readFile(SchemaPath, "utf-8")));

const output = await compile(schema as object, "Blueprint", {
    bannerComment: "",
    format: false,
    unknownAny: true,
});

await writeFile(resolve(PackageRoot, "src/blueprint.ts"), output);
const IndexPath = resolve(PackageRoot, "src/index.ts");
const ExportLine = 'export * from "./blueprint.js";\n';

if (!(await readFile(IndexPath, "utf-8")).includes(ExportLine)) {
    await appendFile(IndexPath, ExportLine);
}
