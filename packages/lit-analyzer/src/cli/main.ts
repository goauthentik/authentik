#!/usr/bin/env node
/**
 * @file Command line entry point.
 */

import { cli } from "#cli/cli";

process.exitCode = cli(process.argv.slice(2), {
    cwd: process.cwd(),
    stdout: (text) => process.stdout.write(`${text}\n`),
    stderr: (text) => process.stderr.write(`${text}\n`),
    color: process.stdout.isTTY && !process.env.NO_COLOR,
});
