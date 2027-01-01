/**
 * @file Barrel file and default registry ('ak-alert') for the Alert component
 */

import { akAlert, type AlertProps } from "./Alert/Alert.builder";
import { Alert, Level, levelNames, type Levels } from "./Alert/Alert.component";

export { akAlert, Alert, Level, levelNames };
export type { AlertProps, Levels };

window.customElements.define("ak-alert", Alert);

declare global {
    interface HTMLElementTagNameMap {
        "ak-alert": Alert;
    }
}
