import { akProgress, type ProgressProps } from "./Progress/Progress.builder";
import {
    Progress,
    type ProgressSeverity,
    type ProgressSize,
    type ProgressVariant,
} from "./Progress/Progress.component";

export {
    akProgress,
    Progress,
    type ProgressProps,
    type ProgressSeverity,
    type ProgressSize,
    type ProgressVariant,
};

customElements.define("ak-progress", Progress);

declare global {
    interface HTMLElementTagNameMap {
        "ak-progress": Progress;
    }
}
