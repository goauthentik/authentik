/**
 * @file Implementation code for the StatusLabel component
 */

import Styles from "./StatusLabel.styles";

import { Label, type LabelColor } from "#elements/Label/Label.component";

import { P4Disposition } from "#styles/patternfly/constants";

import { msg } from "@lit/localize";
import { PropertyValues } from "lit";
import { property } from "lit/decorators.js";

type StatusDetail = [LabelColor, string];

const goodDetail: StatusDetail = ["green", "fa-check"];

// prettier-ignore
const badDetails = new Map<P4Disposition, StatusDetail>([
    [P4Disposition.Error,   ["red", "fa-times"]],
    [P4Disposition.Warning, ["orange", "fa-exclamation-triangle"]],
    [P4Disposition.Danger,  ["red", "fa-exclamation-triangle"]],
    [P4Disposition.Info,    ["gray", "fa-info-circle"]],
    [P4Disposition.Neutral, ["gray", "fa-times"]],
]);

/**
 * A boolean status indicator
 *
 * A `Label` whose text, color and icon are derived from one boolean. When `good` is present the
 * label is a green ✓. Otherwise the `type` picks how the negative state looks:
 *
 * - type="error" (default): a red ✖
 * - type="warning": an orange ⚠
 * - type="danger": a red ⚠
 * - type="info": a gray ⓘ
 * - type="neutral": a gray ✖
 *
 * The text defaults to "Yes" and "No"; set `good-label` and `bad-label` to change it. Any other
 * `type` logs a warning and renders the text alone.
 */
export class StatusLabel extends Label {
    static readonly styles = [...Label.styles, Styles];

    @property({ type: Boolean, reflect: true })
    public good = false;

    @property({ type: String, attribute: "good-label" })
    public goodLabel = msg("Yes");

    @property({ type: String, attribute: "bad-label" })
    public badLabel = msg("No");

    @property({ type: String })
    public type: P4Disposition = P4Disposition.Error;

    protected override willUpdate(changed: PropertyValues<this>) {
        super.willUpdate(changed);

        const detail = this.good ? goodDetail : badDetails.get(this.type);

        if (!detail && changed.has("type")) {
            console.warn(`ak-status-label: '${this.type}' is not a valid status type.`);
        }

        [this.color, this.icon] = detail ?? [undefined, undefined];
        this.label = this.good ? this.goodLabel : this.badLabel;
    }
}
