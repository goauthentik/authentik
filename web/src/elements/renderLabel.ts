import { ElementRest, LitFC } from "#elements/types";
import { ifPresent } from "#elements/utils/attributes";

import { spread } from "@open-wc/lit-helpers";

import { msg } from "@lit/localize";
import { html, nothing } from "lit";

export type FormLabelProps = ElementRest &
    Partial<Pick<HTMLLabelElement, "htmlFor" | "className">> & {
        required?: boolean;
    };

export const renderLabel: LitFC<FormLabelProps> = (
    { required, htmlFor, className, ...labelAttributes } = {},
    children,
) => {
    if (!children) return nothing;

    return html`<label
        class="pf-c-form__label ${className || ""}"
        for=${ifPresent(htmlFor)}
        aria-required=${required ? "true" : "false"}
        ${spread(labelAttributes)}
    >
        <span
            class="pf-c-form__label-text"
            data-required-label=${required ? msg("Required") : nothing}
            >${children}</span
        >
    </label>`;
};
