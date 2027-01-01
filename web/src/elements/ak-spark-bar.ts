/**
 * @file Barrel file and default registry ('ak-spark-bar') for the SparkBar component
 */

import { akSparkBar, type SparkBarProps } from "./SparkBar/SparkBar.builder";
import {
    SparkBar,
    type SparkBarColor,
    sparkColors,
    type SparkBarSize,
    sparkSizes,
} from "./SparkBar/SparkBar.component";

export { akSparkBar, SparkBar, sparkColors, sparkSizes };
export type { SparkBarColor, SparkBarProps, SparkBarSize };

window.customElements.define("ak-spark-bar", SparkBar);

declare global {
    interface HTMLElementTagNameMap {
        "ak-spark-bar": SparkBar;
    }
}
