import "#admin/providers/oauth2/OAuth2ProviderRedirectURI";
import { afterEach, expect, it } from "vitest";

afterEach(() => {
    document.body.replaceChildren();
});

it("keeps the URL field usable in a narrow row", async () => {
    // The wizard's redirect URI row at a 1024px wide window.
    document.body.innerHTML = `<ak-provider-oauth2-redirect-uri
        style="display: block; width: 404px"
    ></ak-provider-oauth2-redirect-uri>`;

    const row = document.querySelector("ak-provider-oauth2-redirect-uri")!;
    await row.updateComplete;

    const url = row.renderRoot.querySelector<HTMLInputElement>("input[name=url]")!;
    const em = parseFloat(getComputedStyle(url).fontSize);

    expect(url.getBoundingClientRect().width).toBeGreaterThanOrEqual(16 * em);
});
