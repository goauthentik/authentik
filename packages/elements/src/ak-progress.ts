import { akProgress, type ProgressProps } from "./Progress/Progress.builder.js";
import {
    Progress,
    type ProgressSeverity,
    type ProgressSize,
    type ProgressVariant,
} from "./Progress/Progress.component.js";

export { akProgress, Progress };
export type { ProgressProps, ProgressSeverity, ProgressSize, ProgressVariant };

window.customElements.define("ak-progress", Progress);

declare global {
    interface HTMLElementTagNameMap {
        "ak-progress": Progress;
    }
}
