/**
 * @file Barrel file and default registry ('ak-crontab') for the Crontab component
 */

import { akCrontab, type CrontabProps } from "./Crontab/Crontab.builder";
import { Crontab } from "./Crontab/Crontab.component";

export { akCrontab, Crontab };
export type { CrontabProps };

window.customElements.define("ak-crontab", Crontab);

declare global {
    interface HTMLElementTagNameMap {
        "ak-crontab": Crontab;
    }
}
