import {
    akStructuredView,
    type StructuredViewProps,
} from "./StructuredView/StructuredView.builder.js";
import { type JsonValue, StructuredView } from "./StructuredView/StructuredView.component.js";

export { akStructuredView, StructuredView };
export type { JsonValue, StructuredViewProps };

window.customElements.define("ak-structured-view", StructuredView);

declare global {
    interface HTMLElementTagNameMap {
        "ak-structured-view": StructuredView;
    }
}
