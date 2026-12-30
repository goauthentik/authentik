/**
 * @remarks
 *   Replaces `lit-localize extract`. See `xliff-plurals.ts` for the plural
 *   group format.
 * @file Extract messages into the XLIFF files, grouping plural forms.
 */

import path from "node:path";

import { PluralRuntimeLitLocalizer } from "./xliff-plurals.ts";

import { ConsoleLogger } from "#logger/node";
import { PackageRoot } from "#paths/node";

import { readConfigFileAndWriteSchema } from "@lit/localize-tools/lib/config.js";

const logger = ConsoleLogger.child({ name: "Locales" });

const config = readConfigFileAndWriteSchema(path.join(PackageRoot, "lit-localize.json"));

if (config.interchange.format !== "xliff" || config.output.mode !== "runtime") {
    logger.error("Expected XLIFF interchange and runtime output");
    process.exit(1);
}

const localizer = new PluralRuntimeLitLocalizer({
    ...config,
    interchange: config.interchange,
    output: config.output,
});

const { messages, errors } = localizer.extractSourceMessages();

if (errors.length) {
    for (const error of errors) {
        logger.error(error.messageText);
    }

    process.exit(1);
}

logger.info(`Extracted ${messages.length.toLocaleString()} messages`);

await localizer.writeInterchangeFiles();
