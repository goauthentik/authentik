/**
 * @file Effective language decorator for LitElement.
 */

import { SourceLanguageTag } from "#common/ui/locale/definitions";

import { resolveElementLanguage } from "@goauthentik/core/locale/browser";

import type { LitElement } from "lit";
import { property } from "lit/decorators.js";

/**
 * Options for the {@linkcode localeCode} decorator.
 */
export interface LocaleCodeDecoratorOptions {
    /**
     * Fallback language tag used when an explicit empty `lang=""` stops inheritance
     * or no usable language can be determined.
     *
     * @default "en"
     */
    fallback?: string;
}

/**
 * Type for the {@linkcode localeCode} property decorator.
 */
export type LocaleCodeDecorator = <T extends LitElement>(target: T, key: string | symbol) => void;

/**
 * Populates a reactive property with the element's effective BCP 47 language tag
 * when the element connects or reconnects to the DOM.
 *
 * Reads the nearest `lang` attribute on the element or its shadow-crossing ancestors
 * without writing back to `HTMLElement.lang`, falling back to browser preferences
 * when no `lang` attribute is declared. An explicit empty `lang=""` stops inheritance
 * and resolves to `options.fallback`.
 *
 * Declare a default value on the field so it remains valid before first connection:
 *
 * ```ts
 * class MyElement extends LitElement {
 *     \@localeCode()
 *     public activeLanguageTag: string = SourceLanguageTag;
 * }
 * ```
 */
export function localeCode(options: LocaleCodeDecoratorOptions = {}): LocaleCodeDecorator {
    const { fallback = SourceLanguageTag } = options;

    return <T extends LitElement>(target: T, key: string | symbol): void => {
        property({ attribute: false })(target, key);

        const Constructor = target.constructor as typeof LitElement;

        Constructor.addInitializer((instance) => {
            const host = instance as LitElement;

            if (Reflect.get(host, key) === undefined) {
                Reflect.set(host, key, fallback);
            }

            host.addController({
                hostConnected() {
                    Reflect.set(host, key, resolveElementLanguage(host, fallback));
                },
            });
        });
    };
}
