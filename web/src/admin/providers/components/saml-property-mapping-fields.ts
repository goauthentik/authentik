import { aki } from "#common/api/client";

import { SearchSelectSource, withQuery } from "#elements/forms/SearchSelect/shared";
import { LitFC } from "#elements/types";

import { AKSearchSelectField, SearchSelectFieldProps } from "#components/ak-search-select-field";

import { PropertymappingsApi, SAMLPropertyMapping } from "@goauthentik/api";

import { msg } from "@lit/localize";

/**
 * A search select source for SAML provider property mappings.
 */
export const samlPropertyMappingSource: SearchSelectSource<SAMLPropertyMapping> = {
    fetchObjects: (query) =>
        aki(PropertymappingsApi)
            .propertymappingsProviderSamlList(withQuery(query, { ordering: "saml_name" }))
            .then(({ results }) => results),
    keyOf: (mapping) => mapping.pk,
    labelOf: (mapping) => mapping.name,
};

const selectedSources = new Map<string, SearchSelectSource<SAMLPropertyMapping>>();

/**
 * A {@linkcode samlPropertyMappingSource} that always lists the configured mapping, so its name
 * is shown even when it isn't on the first page of results.
 *
 * Sources are cached per mapping, as a new source makes the select fetch again.
 */
function samlPropertyMappingSourceFor(
    selected: string | null | undefined,
): SearchSelectSource<SAMLPropertyMapping> {
    if (!selected) return samlPropertyMappingSource;

    let source = selectedSources.get(selected);

    if (!source) {
        source = {
            ...samlPropertyMappingSource,
            fetchObjects: async (query) => {
                const results = await samlPropertyMappingSource.fetchObjects(query);

                if (query || results.some((mapping) => mapping.pk === selected)) return results;

                // A mapping that can't be loaded, e.g. as it was deleted, shouldn't hide the others
                const mapping = await aki(PropertymappingsApi)
                    .propertymappingsProviderSamlRetrieve({ pmUuid: selected })
                    .catch(() => null);

                return mapping ? [mapping, ...results] : results;
            },
        };

        selectedSources.set(selected, source);
    }

    return source;
}

/**
 * The props a SAML property mapping field accepts. Its name, source, and wording have defaults.
 */
export type SAMLPropertyMappingFieldProps = Omit<
    SearchSelectFieldProps<SAMLPropertyMapping>,
    "name" | "source" | "label"
> &
    Partial<Pick<SearchSelectFieldProps<SAMLPropertyMapping>, "label">>;

/**
 * The property mapping that creates a SAML NameID.
 */
export const AKNameIDMappingField: LitFC<SAMLPropertyMappingFieldProps> = ({
    label = msg("NameID Property Mapping"),
    help = msg(
        "Configure how the NameID value will be created. When left empty, the NameIDPolicy of the incoming request will be respected.",
    ),
    ...props
}) =>
    AKSearchSelectField({
        ...props,
        name: "nameIdMapping",
        source: samlPropertyMappingSourceFor(props.value),
        label,
        help,
    });

/**
 * The property mapping that creates a SAML AuthnContextClassRef.
 */
export const AKAuthnContextClassRefMappingField: LitFC<SAMLPropertyMappingFieldProps> = ({
    label = msg("AuthnContextClassRef Property Mapping"),
    help = msg(
        "Configure how the AuthnContextClassRef value will be created. When left empty, the AuthnContextClassRef will be set based on which authentication methods the user used to authenticate.",
    ),
    ...props
}) =>
    AKSearchSelectField({
        ...props,
        name: "authnContextClassRefMapping",
        source: samlPropertyMappingSourceFor(props.value),
        label,
        help,
    });
