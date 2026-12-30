/**
 * @file Provider form modules, by the `component` tag name the API reports.
 *   The server decides which form edits a provider, so the client cannot know before it has the
 *   object. Rather than import all eleven forms to be ready for whichever one arrives, each is
 *   named here behind a dynamic import and loaded once its type is known.
 */

/**
 * The tag name of a provider's form, as `Provider.component` reports it.
 */
export type ProviderFormComponent = keyof typeof ProviderFormLoaders;

export const ProviderFormLoaders = {
    "ak-provider-google-workspace-form": () =>
        import("#admin/providers/google_workspace/GoogleWorkspaceProviderForm"),
    "ak-provider-ldap-form": () => import("#admin/providers/ldap/LDAPProviderForm"),
    "ak-provider-microsoft-entra-form": () =>
        import("#admin/providers/microsoft_entra/MicrosoftEntraProviderForm"),
    "ak-provider-oauth2-form": () => import("#admin/providers/oauth2/OAuth2ProviderForm"),
    "ak-provider-proxy-form": () => import("#admin/providers/proxy/ProxyProviderForm"),
    "ak-provider-rac-form": () => import("#admin/providers/rac/RACProviderForm"),
    "ak-provider-radius-form": () => import("#admin/providers/radius/RadiusProviderForm"),
    "ak-provider-saml-form": () => import("#admin/providers/saml/SAMLProviderForm"),
    "ak-provider-scim-form": () => import("#admin/providers/scim/SCIMProviderForm"),
    "ak-provider-ssf-form": () => import("#admin/providers/ssf/SSFProviderFormPage"),
    "ak-provider-wsfed-form": () => import("#admin/providers/wsfed/WSFederationProviderForm"),
} as const satisfies Record<string, () => Promise<unknown>>;

/**
 * Whether a tag name names a provider form this build can load.
 */
export function isProviderFormComponent(
    component: string | null | undefined,
): component is ProviderFormComponent {
    return !!component && component in ProviderFormLoaders;
}

/**
 * Load the module that defines a provider's form element.
 *
 * @param component The form's tag name, from `Provider.component`.
 * @throws {TypeError} When no form is registered for the component, which means the server
 *   offers a provider type this build does not know how to edit.
 */
export async function loadProviderForm(component: string): Promise<ProviderFormComponent> {
    if (!isProviderFormComponent(component)) {
        throw new TypeError(`No provider form is registered for "${component}".`);
    }

    await ProviderFormLoaders[component]();

    return component;
}
