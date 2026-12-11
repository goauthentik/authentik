import { type TargetLanguageTag } from "#common/ui/locale/definitions";

import { resolveCronstrueLanguage } from "#elements/Crontab_impl/locale/definitions";

import cronstrue from "cronstrue";

import { msg } from "@lit/localize";

const numericToken = /^(\*|\d+)$/;
const namedToken = /^(\*|\d+|[A-Za-z]{3})$/;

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

export function decodeCrontab(value: string, targetLanguageTag: TargetLanguageTag): string {
    const parseFailed = () => msg("Cron string does not parse.", { id: "crontab.parse-failed" });

    if (!isValidDjangoCron(value)) {
        return parseFailed();
    }

    const locale = resolveCronstrueLanguage(targetLanguageTag);

    try {
        return cronstrue.toString(value, {
            throwExceptionOnParseError: true,
            use24HourTimeFormat: true,
            locale,
        });
    } catch {
        // Partial input is expected while the user is typing.
        return parseFailed();
    }
}
