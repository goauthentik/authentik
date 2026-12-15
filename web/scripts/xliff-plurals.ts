/**
 * @remarks
 *   `plural()` gives each form its own message id, `<base>.<category>`. Transifex
 *   only offers translators the strings in `en.xlf`, so the forms are grouped
 *   into its plural format:
 *
 *   ```xml
 *   <group id="<base>" restype="x-gettext-plurals">
 *   <trans-unit id="<base>[0]">…</trans-unit>
 *   <trans-unit id="<base>[1]">…</trans-unit>
 *   </group>
 *   ```
 *
 *   Transifex then asks each translator for exactly the forms their language
 *   has. Index `n` is the n-th category of the file's locale, in CLDR order,
 *   which is the order of `Intl.PluralRules#resolvedOptions().pluralCategories`.
 * @file Plural message support for lit-localize's XLIFF interchange.
 */

import { DOMParser, XMLSerializer } from "@xmldom/xmldom";

import type { Formatter } from "@lit/localize-tools/lib/formatters/index.js";
import { XliffFormatter } from "@lit/localize-tools/lib/formatters/xliff.js";
import type { ProgramMessage } from "@lit/localize-tools/lib/messages.js";
import { RuntimeLitLocalizer } from "@lit/localize-tools/lib/modes/runtime.js";
import type { Locale } from "@lit/localize-tools/lib/types/locale.js";

/**
 * Every CLDR plural category, in CLDR order.
 */
export const PluralCategories = ["zero", "one", "two", "few", "many", "other"] as const;

export type PluralCategory = (typeof PluralCategories)[number];

const CategoryIDPattern = /^(.+)\.(zero|one|two|few|many|other)$/;
const IndexedIDPattern = /^(.+)\[(\d+)\]$/;

/**
 * The plural categories of a locale, in the order Transifex indexes them.
 */
export function pluralCategoriesOf(locale: string): PluralCategory[] {
    return new Intl.PluralRules(locale).resolvedOptions().pluralCategories as PluralCategory[];
}

/**
 * Split a plural form's message id into its base id and category.
 */
export function parsePluralID(id: string): [base: string, category: PluralCategory] | null {
    const match = CategoryIDPattern.exec(id);

    return match ? [match[1], match[2] as PluralCategory] : null;
}

/**
 * Collect the base ids of plural messages, i.e. those with an "other" form.
 */
function collectPluralBases(ids: Iterable<string>): Set<string> {
    const bases = new Set<string>();

    for (const id of ids) {
        const parsed = parsePluralID(id);

        if (parsed?.[1] === "other") {
            bases.add(parsed[0]);
        }
    }

    return bases;
}

type SourceMessages = ReturnType<RuntimeLitLocalizer["extractSourceMessages"]>;

/**
 * The XliffFormatter methods that plural groups hook into. Private in its
 * typings, so typed here.
 */
interface XliffFormatterInternals {
    readTranslationFile(locale: Locale): string | undefined;
    encodeLocale(...args: unknown[]): string;
}

/**
 * A runtime-mode localizer aware of plural groups.
 *
 * - Every plural message gets a source message for every category. Categories the source code doesn't
 *   write use the "other" form's text, and fall back to it at runtime when untranslated.
 * - Plural groups are read as `<base>.<category>` units and written back as groups.
 */
export class PluralRuntimeLitLocalizer extends RuntimeLitLocalizer {
    #sourceMessages?: SourceMessages;
    #formatter?: Formatter;

    public override extractSourceMessages(): SourceMessages {
        if (this.#sourceMessages) return this.#sourceMessages;

        const extracted = super.extractSourceMessages();
        const sourceCategories = new Set<string>(pluralCategoriesOf(this.config.sourceLocale));

        for (const { name } of extracted.messages) {
            const category = parsePluralID(name)?.[1];

            if (category && !sourceCategories.has(category)) {
                throw new Error(
                    `Message "${name}" is a "${category}" form, which ${this.config.sourceLocale} doesn't have. ` +
                        "Translators supply it; use a numeric key for an exact count.",
                );
            }
        }

        const byName = new Map(extracted.messages.map((message) => [message.name, message]));
        const messages: ProgramMessage[] = [...extracted.messages];

        for (const base of collectPluralBases(byName.keys())) {
            const other = byName.get(`${base}.other`)!;

            for (const category of PluralCategories) {
                const name = `${base}.${category}`;

                if (!byName.has(name)) {
                    messages.push({ ...other, name });
                }
            }
        }

        this.#sourceMessages = { ...extracted, messages };

        return this.#sourceMessages;
    }

    /**
     * lit-localize's XLIFF formatter, seeing per-form units on read and
     * writing plural groups.
     */
    protected override get formatter(): Formatter {
        if (this.#formatter) return this.#formatter;

        const formatter = new XliffFormatter(this.config);
        const internals = formatter as unknown as XliffFormatterInternals;

        if (
            typeof internals.readTranslationFile !== "function" ||
            typeof internals.encodeLocale !== "function"
        ) {
            throw new TypeError("@lit/localize-tools changed its XliffFormatter internals");
        }

        const read = internals.readTranslationFile.bind(formatter);
        const encode = internals.encodeLocale.bind(formatter);

        internals.readTranslationFile = (locale) => {
            const xml = read(locale);

            return xml && flattenPluralGroups(xml);
        };

        internals.encodeLocale = (...args) => groupPluralUnits(encode(...args));

        this.#formatter = formatter;

        return formatter;
    }
}

//#region XLIFF files

const PluralGroupType = "x-gettext-plurals";

/**
 * Re-indent the whitespace between a unit's child elements.
 */
function shiftIndent(unit: Element, shift: (whitespace: string) => string): void {
    for (const child of Array.from(unit.childNodes)) {
        if (child.nodeType === child.TEXT_NODE && !(child as Text).data.trim()) {
            (child as Text).data = shift((child as Text).data);
        }
    }
}

/**
 * Remove a node and the whitespace before it.
 */
function detach(node: Node): void {
    const previous = node.previousSibling;

    if (previous?.nodeType === previous?.TEXT_NODE && !previous?.nodeValue?.trim()) {
        previous!.parentNode!.removeChild(previous!);
    }

    node.parentNode!.removeChild(node);
}

function parseXLIFF(xml: string): { doc: Document; body: Element; locale: string } {
    const doc = new DOMParser().parseFromString(xml, "text/xml");
    const file = doc.getElementsByTagName("file")[0];
    const body = doc.getElementsByTagName("body")[0];
    const locale = file?.getAttribute("target-language");

    if (!file || !body || !locale) {
        throw new TypeError("XLIFF file has no <file target-language> or <body>");
    }

    return { doc, body, locale };
}

/**
 * Unwrap each plural group into one unit per form, `<base>.<category>`, where the group was.
 *
 * lit-localize only knows per-form units. Given the grouped file, it treats the indexed units
 * as obsolete, removes them and leaves the empty `<group>` behind. Flattened, it updates each
 * unit in place.
 *
 * @param xml An XLIFF file with plural groups.
 *
 * @returns The file with every group replaced by its forms.
 */
export function flattenPluralGroups(xml: string): string {
    const { doc, body, locale } = parseXLIFF(xml);
    const categories = pluralCategoriesOf(locale);

    const groups = Array.from(body.getElementsByTagName("group")).filter(
        (group) => group.getAttribute("restype") === PluralGroupType,
    );

    if (!groups.length) return xml;

    for (const group of groups) {
        const units = Array.from(group.getElementsByTagName("trans-unit"));

        units.forEach((unit, position) => {
            const match = IndexedIDPattern.exec(unit.getAttribute("id") ?? "");
            const category = match && categories[Number(match[2])];

            if (!category) return;

            unit.setAttribute("id", `${match[1]}.${category}`);
            unit.removeAttribute("xml:space");
            shiftIndent(unit, (whitespace) => whitespace.replace(/\n {2}/g, "\n"));

            if (position) {
                body.insertBefore(doc.createTextNode("\n"), group);
            }

            body.insertBefore(unit, group);
        });

        detach(group);
    }

    return new XMLSerializer().serializeToString(doc);
}

/**
 * Group the per-form units lit-localize writes into one Transifex plural group
 * per message, in place of its "other" form, with the forms of the file's own locale.
 *
 * @param xml An XLIFF file as written by lit-localize.
 *
 * @returns The file with plural groups.
 */
export function groupPluralUnits(xml: string): string {
    const { doc, body, locale } = parseXLIFF(xml);
    const units = new Map<string, Element>();

    for (const unit of Array.from(body.childNodes)) {
        if (unit.nodeType === unit.ELEMENT_NODE && unit.nodeName === "trans-unit") {
            units.set((unit as Element).getAttribute("id") ?? "", unit as Element);
        }
    }

    const bases = collectPluralBases(units.keys());

    if (!bases.size) return xml;

    const categories = pluralCategoriesOf(locale);
    const formsOf = new Map<string, Map<PluralCategory, Element>>();

    for (const [id, unit] of units) {
        const parsed = parsePluralID(id);

        if (!parsed || !bases.has(parsed[0])) continue;

        const [base, category] = parsed;

        if (!formsOf.has(base)) formsOf.set(base, new Map());

        formsOf.get(base)!.set(category, unit);

        // The group takes the place of the "other" form, which every plural message has.
        if (category !== "other") detach(unit);
    }

    for (const [base, forms] of formsOf) {
        const other = forms.get("other")!;
        const group = doc.createElement("group");

        group.setAttribute("id", base);
        group.setAttribute("restype", PluralGroupType);

        categories.forEach((category, index) => {
            const unit = forms.get(category) ?? (other.cloneNode(true) as Element);

            if (unit === other) body.insertBefore(group, other);

            unit.setAttribute("id", `${base}[${index}]`);
            unit.setAttribute("xml:space", "preserve");
            shiftIndent(unit, (whitespace) => whitespace.replace(/\n/g, "\n  "));
            group.appendChild(doc.createTextNode("\n  "));
            group.appendChild(unit);
        });

        group.appendChild(doc.createTextNode("\n"));
    }

    return new XMLSerializer().serializeToString(doc);
}

//#endregion
