/**
 * @file PatternFly constants.
 */

/**
 * Possible dispositions (i.e. color modifiers) for PatternFly components.
 */
export const P4Disposition = {
    Error: "error",
    Warning: "warning",
    Danger: "danger",
    Info: "info",
    Neutral: "neutral",
    Success: "success",
} as const;

export type P4Disposition = (typeof P4Disposition)[keyof typeof P4Disposition];

export const P4BannerDispositionIconClassName = {
    [P4Disposition.Info]: "status.info",
    [P4Disposition.Warning]: "status.warning",
    [P4Disposition.Danger]: "status.warning",
    [P4Disposition.Neutral]: "status.failed",
    [P4Disposition.Error]: "status.error",
    [P4Disposition.Success]: "status.success",
} as const satisfies Record<P4Disposition, string>;

export const P4BannerDispositionClassName = {
    [P4Disposition.Info]: "pf-m-info",
    [P4Disposition.Warning]: "pf-m-warning",
    [P4Disposition.Danger]: "pf-m-danger",
    [P4Disposition.Neutral]: "pf-m-gray",
    [P4Disposition.Error]: "pf-m-error",
    [P4Disposition.Success]: "pf-m-success",
} as const satisfies Record<P4Disposition, string>;
