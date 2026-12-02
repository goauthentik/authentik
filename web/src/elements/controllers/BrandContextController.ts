import { aki } from "#common/api/client";
import { brandIconAliases, brandIconCatalogs, IconVocabularyPrefix } from "#common/brand";

import { ReactiveContextController } from "#elements/controllers/ReactiveContextController";
import { aliasProvider } from "#elements/Icon/lib/aliases";
import { registerIconCatalogs } from "#elements/Icon/lib/catalog";
import { registerIconProvider } from "#elements/Icon/lib/provider";
import { BrandingContext, BrandingMixin } from "#elements/mixins/branding";
import type { ReactiveElementHost } from "#elements/types";

import { CoreApi, CurrentBrand } from "@goauthentik/api";

import { ContextProvider } from "@lit/context";

export class BrandingContextController extends ReactiveContextController<CurrentBrand> {
    protected static override logPrefix = "branding";

    public host: ReactiveElementHost<BrandingMixin>;
    public context: ContextProvider<BrandingContext>;

    constructor(host: ReactiveElementHost<BrandingMixin>, initialValue: CurrentBrand) {
        super();

        this.host = host;

        this.context = new ContextProvider(this.host, {
            context: BrandingContext,
            initialValue,
        });

        this.host.brand = initialValue;

        // Before the first render, so no `ak-icon` looks up a brand prefix before it exists.
        this.registerIcons(initialValue);
    }

    /**
     * Point `ak-icon` at the brand's icon catalogs and its semantic icon vocabulary.
     */
    protected registerIcons(brand: CurrentBrand) {
        registerIconCatalogs(brandIconCatalogs(brand));
        registerIconProvider(IconVocabularyPrefix, aliasProvider(brandIconAliases(brand)));
    }

    protected apiEndpoint(requestInit?: RequestInit) {
        return aki(CoreApi).coreBrandsCurrentRetrieve(requestInit);
    }

    protected doRefresh(brand: CurrentBrand) {
        this.registerIcons(brand);
        this.context.setValue(brand);
        this.host.brand = brand;
    }

    public hostUpdate() {
        // If the Interface changes its brand information for some reason,
        // we should notify all users of the context of that change. doesn't
        if (this.host.brand && this.host.brand !== this.context.value) {
            this.registerIcons(this.host.brand);
            this.context.setValue(this.host.brand);
        }
    }
}
