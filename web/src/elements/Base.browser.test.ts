import { injectBrand } from "#common/brand";
import { ThemeChangeEvent } from "#common/theme";

import { AKElement } from "#elements/Base";

import { afterEach, describe, expect, it } from "vitest";

import { html } from "lit";

class TestChild extends AKElement {}

class TestParent extends AKElement {
    render() {
        return html`<ak-test-base-child></ak-test-base-child>`;
    }
}

class LightThemeTestElement extends AKElement {
    protected override createRenderRoot() {
        return this;
    }

    protected override render() {
        return html`<span>${this.activeTheme}</span>`;
    }
}

customElements.define("ak-test-base-child", TestChild);
customElements.define("ak-test-base-parent", TestParent);
customElements.define("ak-test-light-theme-element", LightThemeTestElement);

declare global {
    interface HTMLElementTagNameMap {
        "ak-test-base-child": TestChild;
        "ak-test-base-parent": TestParent;
        "ak-test-light-theme-element": LightThemeTestElement;
    }
}

const mounted: HTMLElement[] = [];

afterEach(() => {
    for (const element of mounted.splice(0)) {
        element.remove();
    }

    delete document.documentElement.dataset.theme;
});

async function mountParent(): Promise<TestParent> {
    const parent = document.createElement("ak-test-base-parent");

    document.body.append(parent);
    mounted.push(parent);

    await parent.updateComplete;

    return parent;
}

function childOf(parent: TestParent): TestChild {
    const child = parent.shadowRoot?.querySelector("ak-test-base-child");

    expect(child, "the parent must render its child").toBeInstanceOf(TestChild);

    return child!;
}

/**
 * The adopted sheet holding a rule for the given selector.
 */
function sheetWithSelector(element: AKElement, selector: string): CSSStyleSheet | undefined {
    return element.shadowRoot?.adoptedStyleSheets.find((sheet) =>
        Array.from(sheet.cssRules).some(
            (rule) => rule instanceof CSSStyleRule && rule.selectorText === selector,
        ),
    );
}

describe("AKElement brand CSS", () => {
    it("adopts one shared style sheet in every element and nested shadow root", async () => {
        injectBrand({ brandingCustomCss: ".brand-shared { color: red; }" });

        const first = await mountParent();
        const second = await mountParent();

        const sheet = sheetWithSelector(first, ".brand-shared");

        expect(sheet).toBeInstanceOf(CSSStyleSheet);
        expect(sheetWithSelector(second, ".brand-shared")).toBe(sheet);
        expect(sheetWithSelector(childOf(first), ".brand-shared")).toBe(sheet);
        expect(sheetWithSelector(childOf(second), ".brand-shared")).toBe(sheet);
    });

    it("builds a new style sheet when the brand CSS changes", async () => {
        injectBrand({ brandingCustomCss: ".brand-before { color: red; }" });
        const before = await mountParent();

        injectBrand({ brandingCustomCss: ".brand-after { color: blue; }" });
        const after = await mountParent();

        expect(sheetWithSelector(after, ".brand-before")).toBeUndefined();
        expect(sheetWithSelector(after, ".brand-after")).toBeInstanceOf(CSSStyleSheet);
        expect(sheetWithSelector(before, ".brand-before")).toBeInstanceOf(CSSStyleSheet);
    });
});

describe("AKElement light-DOM activeTheme", () => {
    it("tracks activeTheme reactively without reflecting the theme attribute", async () => {
        document.documentElement.dataset.theme = "light";

        const element = document.createElement("ak-test-light-theme-element");
        document.body.append(element);
        mounted.push(element);
        await element.updateComplete;

        expect(element.activeTheme).toBe("light");
        expect(element.hasAttribute("theme")).toBe(false);
        expect(element.textContent).toBe("light");

        document.dispatchEvent(new ThemeChangeEvent("dark"));
        await element.updateComplete;

        expect(element.activeTheme).toBe("dark");
        expect(element.hasAttribute("theme")).toBe(false);
        expect(element.textContent).toBe("dark");
    });
});
