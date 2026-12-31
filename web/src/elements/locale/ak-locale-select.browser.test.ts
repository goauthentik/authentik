import "#elements/locale/ak-locale-select";
import { PseudoLanguageTag } from "#common/ui/locale/definitions";

import { AKLocaleSelect } from "#elements/locale/ak-locale-select";
import { AuthentikConfigContext } from "#elements/mixins/config";

import { CapabilitiesEnum, type Config } from "@goauthentik/api";

import { expect, it, onTestFinished } from "vitest";

import { ContextProvider } from "@lit/context";

it("offers the pseudo-locale once the config reports debug mode", async () => {
    const container = document.body.appendChild(document.createElement("div"));
    onTestFinished(() => container.remove());

    const provider = new ContextProvider(container, { context: AuthentikConfigContext });
    const select = container.appendChild(new AKLocaleSelect());
    await select.updateComplete;

    const pseudoOption = () => select.renderRoot.querySelector(`[value="${PseudoLanguageTag}"]`);

    expect(pseudoOption()).toBeNull();

    provider.setValue({ capabilities: [CapabilitiesEnum.CanDebug] } as Config);
    await select.updateComplete;

    expect(pseudoOption()).not.toBeNull();
});
