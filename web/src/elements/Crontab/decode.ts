import {
    type CrontabLanguageTag,
    resolveCronstrueLocaleState,
} from "#elements/Crontab/locale/definitions";

import cronstrue from "cronstrue";

import { msg } from "@lit/localize";

const numericToken = /^(\*|\d+)$/;
const namedToken = /^(\*|\d+|[A-Za-z]{3})$/;

export type CrontabDecodeResult =
    | {
          readonly ok: true;
          readonly description: string;
          readonly languageTag: CrontabLanguageTag;
          readonly fellBack: boolean;
      }
    | {
          readonly ok: false;
          readonly reason: "invalid-cron";
      };

export function isValidDjangoCron(value: string): boolean {
    const fields = value.trim().split(/\s+/);

    if (fields.length !== 5) {
        return false;
    }

    return fields.every((field, index) => {
        const token = index < 3 ? numericToken : namedToken;

        return field.split(/[,/-]/).every((part) => token.test(part));
    });
}

/**
 * Decode a five-field Django cron expression into a structured result without coupling
 * parse-failure handling to a specific localization framework.
 */
export function decodeCrontabResult(value: string, languageTag = "en"): CrontabDecodeResult {
    if (!isValidDjangoCron(value)) {
        return { ok: false, reason: "invalid-cron" };
    }

    const {
        cronstrueLocale,
        languageTag: resolvedTag,
        fellBack,
    } = resolveCronstrueLocaleState(languageTag);

    try {
        const description = cronstrue.toString(value, {
            throwExceptionOnParseError: true,
            use24HourTimeFormat: true,
            locale: cronstrueLocale,
        });

        return {
            ok: true,
            description,
            languageTag: resolvedTag,
            fellBack,
        };
    } catch {
        // Partial input is expected while the user is typing.
        return { ok: false, reason: "invalid-cron" };
    }
}

export function formatCrontabParseError(): string {
    return msg("Cron string does not parse.", { id: "crontab.parse-failed" });
}

export function decodeCrontab(
    value: string,
    languageTag = "en",
    formatError: () => string = formatCrontabParseError,
): string {
    const result = decodeCrontabResult(value, languageTag);

    return result.ok ? result.description : formatError();
}
