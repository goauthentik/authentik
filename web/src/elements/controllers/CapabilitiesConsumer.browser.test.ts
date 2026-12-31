import "#elements/locale/ak-locale-select";
import { PseudoLanguageTag } from "#common/ui/locale/definitions";

import { CapabilitiesConsumer } from "#elements/controllers/CapabilitiesConsumer";
import { AKLocaleSelect } from "#elements/locale/ak-locale-select";
import { AuthentikConfigContext } from "#elements/mixins/config";

import { CapabilitiesEnum, type Config } from "@goauthentik/api";

import { afterEach, describe, expect, it } from "vitest";

import { ContextProvider } from "@lit/context";
import { html, LitElement } from "lit";

function makeConfig(capabilities: CapabilitiesEnum[]): Config {
    return { capabilities } as Config;
}

class CapabilitiesHostElement extends LitElement {
    public capabilities = new CapabilitiesConsumer(this);

    public override render() {
        return html`<span part="debug"
            >${this.capabilities.can(CapabilitiesEnum.CanDebug) ? "debug" : "normal"}</span
        >`;
    }
}

customElements.define("ak-test-capabilities-host", CapabilitiesHostElement);

class ConfigProviderElement extends LitElement {
    public provider = new ContextProvider(this, {
        context: AuthentikConfigContext,
        initialValue: makeConfig([]),
    });

    public override render() {
        return html`<slot></slot>`;
    }
}

customElements.define("ak-test-config-provider", ConfigProviderElement);

const mounted = new Set<HTMLElement>();

function mount<T extends HTMLElement>(element: T): T {
    document.body.append(element);
    mounted.add(element);

    return element;
}

afterEach(() => {
    for (const element of mounted) {
        element.remove();
    }

    mounted.clear();
});

describe("CapabilitiesConsumer", () => {
    it("defaults safely to false and null config when no provider is present", async () => {
        const host = mount(new CapabilitiesHostElement());
        await host.updateComplete;

        expect(host.capabilities.config).toBeNull();
        expect(host.capabilities.can(CapabilitiesEnum.CanDebug)).toBe(false);
        expect(host.renderRoot.querySelector("[part='debug']")?.textContent?.trim()).toBe("normal");
    });

    it("consumes capabilities from AuthentikConfigContext and reacts to updates", async () => {
        const providerHost = mount(new ConfigProviderElement());
        const consumer = new CapabilitiesHostElement();
        providerHost.append(consumer);
        await providerHost.updateComplete;
        await consumer.updateComplete;

        expect(consumer.capabilities.can(CapabilitiesEnum.CanDebug)).toBe(false);

        providerHost.provider.setValue(makeConfig([CapabilitiesEnum.CanDebug]));
        await consumer.updateComplete;

        expect(consumer.capabilities.can(CapabilitiesEnum.CanDebug)).toBe(true);

        expect(consumer.renderRoot.querySelector("[part='debug']")?.textContent?.trim()).toBe(
            "debug",
        );
    });

    it("allows AKLocaleSelect to render standalone and toggle pseudo-locale reactively", async () => {
        const providerHost = mount(new ConfigProviderElement());
        const select = new AKLocaleSelect();
        providerHost.append(select);
        await providerHost.updateComplete;
        await select.updateComplete;

        const hasPseudoOption = () =>
            Boolean(select.renderRoot.querySelector(`option[value="${PseudoLanguageTag}"]`));

        expect(hasPseudoOption()).toBe(false);

        providerHost.provider.setValue(makeConfig([CapabilitiesEnum.CanDebug]));
        await select.updateComplete;

        expect(hasPseudoOption()).toBe(true);
    });
});
