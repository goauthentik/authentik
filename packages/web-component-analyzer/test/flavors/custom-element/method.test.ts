import { analyzeText } from "#index";

import { expect, test } from "vitest";

test("Correctly finds method declarations on a class", () => {
    using analysis = analyzeText(`
    /**
     * @element
     */
    class MyElement extends HTMLElement {
        myMethod () {}
    }
    `);
    const methods = analysis.results[0]!.componentDefinitions[0]?.declaration?.methods ?? [];

    expect(methods.map((method) => method.name)).toEqual(["myMethod"]);
});

test("Doesn't pick up method declarations not on class declaration", () => {
    using analysis = analyzeText(`
    declare const lib: any;
    /**
     * @element
     */
    class MyElement extends HTMLElement {
        myMethod () {
            lib.init({
                fooMethod() {}
            });
        }
    }
    `);
    const methods = analysis.results[0]!.componentDefinitions[0]?.declaration?.methods ?? [];

    expect(methods.map((method) => method.name)).toEqual(["myMethod"]);
});
