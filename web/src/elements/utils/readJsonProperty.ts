export type Validator = (v: unknown) => string | null;

export type Validators = Record<string, Validator>;

export type JsonPropertyResults = [Record<string, unknown>, string[]];

export function readJsonProperty(
    element: HTMLElement,
    validators: Validators = {},
): JsonPropertyResults {
    const results: Record<string, unknown> = {};
    const warnings: string[] = [];
    const blocks = element.querySelectorAll(':scope > script[type="application/json"][data-prop]');

    for (const block of blocks) {
        const thisBlock = `<${element.localName}> <${block.localName}>`;

        if (!(block instanceof HTMLScriptElement)) {
            warnings.push(`${thisBlock}: cannot parse as a script element`);

            continue;
        }

        const property = block.dataset.prop;

        if (!property) {
            warnings.push(`${thisBlock}: no named property`);

            continue;
        }

        if (!block.textContent) {
            warnings.push(`${thisBlock}: no content to parse found`);

            continue;
        }

        try {
            const value = JSON.parse(block.textContent);

            if (validators[property]) {
                const invalid = validators[property](value);

                if (invalid) {
                    warnings.push(`${thisBlock}: ${invalid}`);

                    continue;
                }
            }

            results[property] = value;
        } catch {
            warnings.push(`${thisBlock}: unable to parse embedded JSON values`);
        }
    }

    return [results, warnings];
}
