/**
 * @file Temporal utilities for working with dates and times.
 */

/**
 * Duration in milliseconds for time units used by the `Intl.RelativeTimeFormat` API.
 */
export const Duration = {
    /**
     * The number of milliseconds in a year.
     */
    year: 1000 * 60 * 60 * 24 * 365,
    /**
     * The number of milliseconds in a month.
     */
    month: (24 * 60 * 60 * 1000 * 365) / 12,
    /**
     * The number of milliseconds in a day.
     */
    day: 1000 * 60 * 60 * 24,
    /**
     * The number of milliseconds in an hour.
     */
    hour: 1000 * 60 * 60,
    /**
     * The number of milliseconds in a minute.
     */
    minute: 1000 * 60,
    /**
     * The number of milliseconds in a second.
     */
    second: 1000,
} as const satisfies Partial<Record<Intl.RelativeTimeFormatUnit, number>>;

export type DurationUnit = keyof typeof Duration;

/**
 * The order of time units used by the `Intl.RelativeTimeFormat` API.
 */
const DurationGranularity = [
    "year",
    "month",
    "day",
    "hour",
    "minute",
    "second",
] as const satisfies DurationUnit[];

/**
 * Given two dates, return a human-readable string describing the time elapsed between them.
 */
export function formatElapsedTime(d1: Date, d2: Date = new Date()): string {
    const elapsed = d1.getTime() - d2.getTime();
    const rtf = new Intl.RelativeTimeFormat("default", { numeric: "auto" });

    for (const unit of DurationGranularity) {
        const duration = Duration[unit];

        if (Math.abs(elapsed) > duration || unit === "second") {
            let rounded = Math.round(elapsed / duration);

            if (!isFinite(rounded)) {
                rounded = 0;
            }

            return rtf.format(rounded, unit);
        }
    }

    return rtf.format(Math.round(elapsed / 1000), "second");
}

/**
 * Convert a Date object to a string in the format required by the datetime-local input field.
 *
 * ```js
 *  html`<input
 *     type="datetime-local"
 *     data-type="datetime-local"
 *     class="pf-c-form-control"
 *     required
 *     value="${dateTimeLocal(new Date())}"
 *   />
 * ```
 *
 * @remarks
 *
 *   The input field takes and returns local wall-clock time with no time zone,
 *   so the value is built from the date's local fields, to the minute.
 * @param input - The Date object to convert.
 *
 * @returns A string in the format "YYYY-MM-DDTHH:MM" (e.g., "2023-10-01T12:00").
 * @see https://developer.mozilla.org/en-US/docs/Web/HTML/Element/input/datetime-local
 */
export function dateTimeLocal(input: Date | number = new Date()): string {
    const date = typeof input === "number" ? new Date(input) : input;

    if (isNaN(date.getTime())) return "";

    // Read the local wall-clock fields directly. They use the offset in effect at the
    // given date, so dates on the other side of a daylight saving change render correctly.
    const pad = (value: number, length = 2) => value.toString().padStart(length, "0");

    return [
        `${pad(date.getFullYear(), 4)}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`,
        `${pad(date.getHours())}:${pad(date.getMinutes())}`,
    ].join("T");
}

/**
 * Parse the value of a datetime-local input field as a local date and time.
 *
 * @remarks
 *
 *   The value has no time zone ("YYYY-MM-DDTHH:MM"), and `Date` parses such strings as
 *   local time, using the offset in effect at that date. The resulting instant is
 *   serialized as UTC by the API client.
 * @param value - The value of the input field.
 *
 * @returns The parsed date, or `undefined` if the value is empty or invalid.
 */
export function parseDateTimeLocal(value: string): Date | undefined {
    if (!value) return undefined;

    const date = new Date(value);

    return isNaN(date.getTime()) ? undefined : date;
}
