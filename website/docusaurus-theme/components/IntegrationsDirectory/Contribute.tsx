import { DOCS_URL } from "./data.ts";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import React from "react";

const GUIDE_URL = `${DOCS_URL}/developer-docs/docs/writing-documentation/#write-or-modify-integration-guides`;

/** Link to the instructions for writing a new integration guide. */
export const Contribute: React.FC = () => (
    <div className={styles.contribute}>
        <Link className="button button--primary button--lg" to={GUIDE_URL}>
            Write an integration guide
        </Link>
    </div>
);

export default Contribute;
