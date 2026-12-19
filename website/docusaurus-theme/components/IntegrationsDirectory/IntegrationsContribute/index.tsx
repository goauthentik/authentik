import { DOCS_URL } from "../data.ts";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import clsx from "clsx";
import React from "react";

const GUIDE_URL = `${DOCS_URL}/developer-docs/docs/writing-documentation/#write-or-modify-integration-guides`;
const TEMPLATE_URL =
    "https://github.com/goauthentik/authentik/blob/main/website/integrations/template/service.mdx";

export interface IntegrationsContributeProps {
    /** Stacks text and buttons vertically, for narrow containers like the empty state. */
    stacked?: boolean;
}

/** Invitation to write a new integration guide. */
export const IntegrationsContribute: React.FC<IntegrationsContributeProps> = ({
    stacked = false,
}) => (
    <aside className={clsx(styles.contribute, stacked && styles.stacked)}>
        <div className={styles.contributeText}>
            <p className={clsx("text--bold margin-bottom--xs", styles.contributeTitle)}>
                Contribute a guide
            </p>
            <p className="margin--none">
                Most guides are written by people who set up the service themselves. Start from the
                template, then open a pull request.
            </p>
        </div>
        <div className={styles.contributeActions}>
            <Link className="button button--primary" to={GUIDE_URL}>
                Write an integration guide
            </Link>
            <Link className="button button--secondary" to={TEMPLATE_URL}>
                Open the template
            </Link>
        </div>
    </aside>
);

export default IntegrationsContribute;
