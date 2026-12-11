import { ResolvedUITheme, resolveThemedUrl } from "#common/theme";

import type { LitFC } from "#elements/types";
import { ifPresent } from "#elements/utils/attributes";

import type { ThemedUrls } from "@goauthentik/api";

import { spread } from "@open-wc/lit-helpers";
import type { ImgHTMLAttributes } from "react";

import { html, nothing } from "lit";

export const FontAwesomeProtocol = "fa://";

/**
 * The default background image for flows, used when no specific background is set.
 *
 * @todo This feels fragile, especially with theme variables and asset management.
 */
export const DefaultFlowBackground = "/static/dist/assets/images/flow_background.jpg";

export interface ThemedImageProps extends ImgHTMLAttributes<HTMLImageElement> {
    /**
     * The image path (base URL, may contain %(theme)s for display purposes only)
     */
    src: string;
    theme: ResolvedUITheme;
    /**
     * Pre-resolved URLs for each theme variant from backend.
     * When provided, these are used instead of src.
     */
    themedUrls?: ThemedUrls | null;
}

export const ThemedImage: LitFC<ThemedImageProps> = ({
    src,
    className,
    theme,
    themedUrls,
    ...props
}) => {
    if (!src) {
        return nothing;
    }

    // Handle Font Awesome icons
    if (src.startsWith(FontAwesomeProtocol)) {
        const classes = [className, "font-awesome", "fas", src.slice(FontAwesomeProtocol.length)]
            .filter(Boolean)
            .join(" ");

        return html`<ak-i
            part="icon font-awesome"
            role="img"
            class=${classes}
            ${spread(props)}
        ></ak-i>`;
    }

    // Use themed URL if available, otherwise use src directly
    const resolvedSrc = resolveThemedUrl(theme, themedUrls, src);

    return html`<img
        src=${ifPresent(resolvedSrc)}
        class=${ifPresent(className)}
        ${spread(props)}
    />`;
};

export function isDefaultAvatar(path?: string | null): boolean {
    return !!path?.endsWith("user_default.png");
}
