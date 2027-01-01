/**
 * @file Effective language decorator for LitElement.
 */

import { SourceLanguageTag } from "#common/ui/locale/definitions";

import type { LocaleMatcher } from "@goauthentik/core/locale";
import { resolveElementLanguage } from "@goauthentik/core/locale/browser";

import type { LitElement } from "lit";
import { property } from "lit/decorators.js";

/**
 * Options for {@linkcode localeCode} when resolving against a closed {@linkcode LocaleMatcher}.
 */
export interface LocaleCodeMatcherOptions<T extends string> {
    /**
     * Matcher constraining the resolved language tag to a specific supported catalog.
     *
     * When provided, the decorated field's type must accept `T`, and `matcher.sourceLocale`
     * is used as the initial and fallback value.
     */
    matcher: LocaleMatcher<T>;
}

/**
 * Options for {@linkcode localeCode} when resolving an `Intl`-supported BCP 47 tag.
 */
export interface LocaleCodeFallbackOptions {
    /**
     * Fallback language tag used when an explicit empty `lang=""` stops inheritance
     * or no usable language can be determined.
     *
     * @default "en"
     */
    fallback?: Intl.UnicodeBCP47LocaleIdentifier;
}

/**
 * Options for the {@linkcode localeCode} decorator.
 */
export type LocaleCodeDecoratorOptions<T extends string = Intl.UnicodeBCP47LocaleIdentifier> =
    | LocaleCodeMatcherOptions<T>
    | LocaleCodeFallbackOptions;

/**
 * Type for the {@linkcode localeCode} property decorator, enforcing that the decorated field
 * accepts the resolved language tag type `T`.
 */
export type LocaleCodeDecorator<T extends string = Intl.UnicodeBCP47LocaleIdentifier> = <
    K extends PropertyKey,
    Host extends LitElement & Record<K, T>,
>(
    target: Host,
    key: K,
) => void;

/**
 * Populates a reactive property with the element's effective language tag matched against
 * `options.matcher` when the element connects or reconnects to the DOM.
 *
 * ```ts
 * class MyElement extends LitElement {
 *     \@localeCode({ matcher: MyLocaleMatcher })
 *     public activeLanguageTag!: MyLanguageTag;
 * }
 * ```
 */
export function localeCode<T extends string>(
    options: LocaleCodeMatcherOptions<T>,
): LocaleCodeDecorator<T>;

/**
 * Populates a reactive property with the element's effective `Intl`-supported BCP 47 language tag
 * when the element connects or reconnects to the DOM.
 *
 * Walks shadow-crossing ancestor `lang` attributes without writing back to `HTMLElement.lang`,
 * skipping malformed or runtime-unsupported tags and falling back to browser preferences.
 * An explicit empty `lang=""` stops inheritance and resolves to `options.fallback`.
 *
 * ```ts
 * class MyElement extends LitElement {
 *     \@localeCode()
 *     public activeLanguageTag!: Intl.UnicodeBCP47LocaleIdentifier;
 * }
 * ```
 */
export function localeCode(
    options?: LocaleCodeFallbackOptions,
): LocaleCodeDecorator<Intl.UnicodeBCP47LocaleIdentifier>;

export function localeCode<T extends string>(
    options: LocaleCodeDecoratorOptions<T> = {},
): LocaleCodeDecorator<T> | LocaleCodeDecorator<Intl.UnicodeBCP47LocaleIdentifier> {
    const matcher = "matcher" in options ? options.matcher : undefined;

    const initial =
        "matcher" in options
            ? options.matcher.sourceLocale
            : (options.fallback ?? SourceLanguageTag);

    return <K extends PropertyKey, Host extends LitElement & Record<K, T>>(
        target: Host,
        key: K,
    ): void => {
        property({ attribute: false })(target, key);

        const Constructor = target.constructor as typeof LitElement;

        Constructor.addInitializer((instance) => {
            const host = instance as LitElement;

            if (Reflect.get(host, key) === undefined) {
                Reflect.set(host, key, initial);
            }

            host.addController({
                hostConnected() {
                    const resolved = matcher
                        ? resolveElementLanguage(host, matcher)
                        : resolveElementLanguage(host, initial);

                    Reflect.set(host, key, resolved);
                },
            });
        });
    };
}
