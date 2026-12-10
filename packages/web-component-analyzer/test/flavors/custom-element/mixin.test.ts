import { analyzeText, type VirtualSourceFile } from "#index";
import {
    assertHasMembers,
    getAttributeNames,
    getComponentProp,
    getPropertyNames,
} from "#test/helpers/util";

import { expect, test } from "vitest";

const membersOf = (analysis: ReturnType<typeof analyzeText>) =>
    analysis.results[0]!.componentDefinitions[0]?.declaration?.members ?? [];

function attributeNames(input: string | VirtualSourceFile[]): string[] {
    using analysis = analyzeText(input);

    return getAttributeNames(membersOf(analysis));
}

test("Handles circular inheritance", () => {
    expect(
        attributeNames(`
        class MyElement extends MyElement {}

        /**
         * @element
         */
        class MyElement extends MyElement {
            static get observedAttributes() {
                return ["a", "b"];
            }
        }
    `),
    ).toEqual(["a", "b"]);
});

test("Handles circular inheritance using mixins", () => {
    expect(
        attributeNames(`
        const Mixin1 = (Base) => {
            return class Mixin1 extends Mixin2(Base) {}
        }

        const Mixin2 = (Base) => {
            return class Mixin2 extends Mixin1(Base) {}
        }

        /**
         * @element
         */
        class MyElement extends Mixin1(Mixin2(HTMLElement)) {
            static get observedAttributes() {
                return ["a", "b"];
            }
        }
    `),
    ).toEqual(["a", "b"]);
});

test("Handles mixin with variable declaration in TS declaration file", () => {
    using analysis = analyzeText([
        {
            fileName: "main.ts",
            text: `
            import { Mixin1 } from "./mixins.js";
            /**
             * @element
             */
            class MyElement extends Mixin1(HTMLElement) {
                c!: number;
            }
            `,
        },
        {
            fileName: "mixins.d.ts",
            analyze: false,
            text: `
            declare type Constructor<T = object> = new (...args: any[]) => T;
            export interface MyInterface {
                a: number;
            }
            export declare abstract class MyClass {
                b: number;
            }
            export declare const Mixin1: <T extends Constructor<MyInterface & MyClass>>(base: T) => Constructor<MyClass & MyInterface> & T;
            `,
        },
    ]);

    assertHasMembers(membersOf(analysis), [
        { kind: "property", propName: "a" },
        { kind: "property", propName: "b" },
        { kind: "property", propName: "c" },
    ]);
});

test("Handles simple mixin", () => {
    expect(
        attributeNames(`
        const MyMixin = (Base) => {
            return class Mixin extends Base {
                static get observedAttributes() {
                    return ["c", "d"];
                }
            }
        }

        class MyElement extends MyMixin(HTMLElement) {
            static get observedAttributes() {
                return ["a", "b", ...super.observedAttributes];
            }
        }

        customElements.define("my-element", MyElement);
    `),
    ).toEqual(["a", "b", "c", "d"]);
});

test("Handles mixin with local variable subclass", () => {
    expect(
        attributeNames(`
        const ExtraMixin = (Base) => {
            return class ExtraMixinClass extends Base {
                static get observedAttributes() {
                    return ["d", ...super.observedAttributes];
                }
            }
        }

        const MyMixin = (base) => {
            const Base = ExtraMixin(base);

            class MixinClass extends Base {
                static get observedAttributes() {
                    return ["c", ...super.observedAttributes];
                }
            }
        }

        class MyElement extends MyMixin(HTMLElement) {
            static get observedAttributes() {
                return ["a", "b", ...super.observedAttributes];
            }
        }

        customElements.define("my-element", MyElement);
    `),
    ).toEqual(["a", "b", "c", "d"]);
});

test("Handles 2 levels of mixins", () => {
    expect(
        attributeNames(`
        const MyMixin1 = (Base) => {
            return class Mixin extends Base {
                static get observedAttributes() {
                    return ["d", ...super.observedAttributes];
                }
            }
        }

        const MyMixin2 = (Base) => {
            return class Mixin extends MyMixin1(Base) {
                static get observedAttributes() {
                    return ["c", ...super.observedAttributes];
                }
            }
        }

        class MyElement extends MyMixin2(HTMLElement) {
            static get observedAttributes() {
                return ["a", ...super.observedAttributes];
            }
        }

        customElements.define("my-element", MyElement);
    `),
    ).toEqual(["a", "c", "d"]);
});

test("Handles mixins with properties", () => {
    using analysis = analyzeText(`
        declare function property(options?: unknown): PropertyDecorator;
        declare function customElement(name: string): ClassDecorator;
        declare class LitElement extends HTMLElement {}
        type Constructor<T = {}> = new (...args: any[]) => T;
        const SomeMixin = <C extends Constructor<HTMLElement>>(Base: C) => {
            class Mixin extends Base {
                @property({ type: String }) mixinProperty!: string;
            }
            return Mixin;
        }

        @customElement("some-element")
        class SomeElement extends SomeMixin(LitElement) {
            @property({ type: String }) elementProperty!: string;
        }
    `);
    const members = membersOf(analysis);

    expect(members).toHaveLength(2);
    expect(getComponentProp(members, "elementProperty")).toBeTruthy();
    expect(getComponentProp(members, "mixinProperty")).toBeTruthy();
});

test("Handles mixins generated with factory functions", () => {
    expect(
        attributeNames(`
        declare const dedupeMixin: any;
        export const FieldCustomMixin = dedupeMixin(superclass =>
            class FieldCustomMixin extends superclass {
                static get observedAttributes() {
                    return ["c", "d"];
                }
            },
        );

        class SomeElement extends FieldCustomMixin(HTMLElement) {
            static get observedAttributes() {
                return ["a", "b", ...super.observedAttributes];
            }
        }

        customElements.define("my-element", SomeElement);
    `),
    ).toEqual(["a", "b", "c", "d"]);
});

test("Handles nested mixin extends", () => {
    expect(
        attributeNames(`
        const MyMixin1 = (Base) => {
            return class Mixin1 extends Base {
                static get observedAttributes() {
                    return ["c", ...super.observedAttributes];
                }
            }
        }

        const MyMixin2 = (Base) => {
            return class Mixin2 extends Base {
                static get observedAttributes() {
                    return ["b", ...super.observedAttributes];
                }
            }
        }

        class MyElement extends MyMixin2(MyMixin1(HTMLElement)) {
            static get observedAttributes() {
                return ["a", ...super.observedAttributes];
            }
        }

        customElements.define("my-element", MyElement);
    `),
    ).toEqual(["a", "b", "c"]);
});

test("Handles nested mixin wrapper functions", () => {
    using analysis = analyzeText(`
    export function AtFormItemMixin<A>(base: A) {
        abstract class AtFormItemMixinImplementation extends base {
            f = "f";
        }
    }

    function __AtInputOrTextareaFormItemMixin<A>(base: A) {
        abstract class AtInputOrTextareaFormItemMixinImplementation extends base {
            e = "e";
        }
    }

    function AtInputOrTextareaFormItemMixin<A>(base: A) {
        return __AtInputOrTextareaFormItemMixin(AtFormItemMixin(base));
    }

    function __AtInputFormItemMixin<A>(base: A) {
        abstract class AtInputFormItemMixinImplementation extends base {
            d = "d";
        }

        return AtInputFormItemMixinImplementation;
    }

    function AtInputFormItemMixin<A>(base: A) {
        return __AtInputFormItemMixin(AtInputOrTextareaFormItemMixin(base));
    }

    function __AtTextFormItemMixin<A>(base: A) {
        abstract class AtTextFormItemMixinImplementation extends base {
            c = "c";
        }
    }

    function AtTextFormItemMixin<A>(base: A) {
        return __AtTextFormItemMixin(AtInputFormItemMixin(base));
    }

    function __AtTextFieldFormItemMixin<A>(base: A) {
        class AtTextFieldFormItemMixinImplementation extends base {
            b = "b";
        }
    }

    function AtTextFieldFormItemMixin<A>(base: A) {
        return __AtTextFieldFormItemMixin(AtTextFormItemMixin(base));
    }

    class AtFormField extends AtFormFieldMixin(HTMLElement) {
        g = "g";
    }

    export class AtTextField extends AtTextFieldFormItemMixin(AtFormField) {
        a = "a";
    }

    customElements.define("at-text-field", AtTextField);
    `);

    expect(getPropertyNames(membersOf(analysis))).toEqual(["a", "b", "c", "d", "e", "f", "g"]);
});

test("Handles types in declaration files that represent a component with mixins", () => {
    using analysis = analyzeText({
        fileName: "element.d.ts",
        text: `
        import { LitElement } from "lit";
        declare const AtButton_base: {
            new (...args: any[]): import("lit").LitElement & {
                color: "review" | "create" | "act" | undefined;
                size: "small" | "medium" | "large" | undefined;
                updateTabIndex(): void;
            };
            readonly styles: import("lit").CSSResultArray;
        } & {
            new (...args: any[]): import("lit").LitElement & {
                fab: boolean;
                flat: boolean;
                $formItem: HTMLInputElement | HTMLSelectElement | undefined;
            };
            readonly styles: import("lit").CSSResultArray;
        } & {
            new (...args: any[]): import("lit").LitElement & {
                min: number | undefined;
                max: number | undefined;
            };
            readonly styles: import("lit").CSSResultArray;
        } & typeof LitElement;

        export declare class AtButton extends AtButton_base {}

        declare global {
            interface HTMLElementTagNameMap {
                "at-button": AtButton;
            }
        }
        `,
    });

    expect(getPropertyNames(membersOf(analysis))).toEqual([
        "color",
        "size",
        "fab",
        "flat",
        "$formItem",
        "min",
        "max",
    ]);
});
