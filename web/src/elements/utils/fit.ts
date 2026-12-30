import type { ReactiveController, ReactiveControllerHost } from "lit";

export interface FitCountOptions {
    /**
     * The fewest items to report, even when none fit.
     */
    min?: number;

    /**
     * The most items to report, e.g. the API's page size limit.
     */
    max?: number;
}

/**
 * Estimate how many items of a given size fit in the available space.
 *
 * @param available The space to fill, in pixels.
 * @param itemSize The size of one item along the same axis, in pixels.
 */
export function estimateFitCount(
    available: number,
    itemSize: number,
    { min = 1, max = Number.POSITIVE_INFINITY }: FitCountOptions = {},
): number {
    if (!(available > 0) || !(itemSize > 0)) return min;

    return Math.min(max, Math.max(min, Math.floor(available / itemSize)));
}

export interface FitCountControllerInit extends FitCountOptions {
    /**
     * The element whose height bounds the items.
     */
    container: () => Element | null | undefined;

    /**
     * The height of the tallest rendered item, in pixels, or an estimate before the
     * first render.
     */
    itemSize: () => number;

    /**
     * Space inside the container that items can't use, such as a sticky header.
     */
    reserved?: () => number;

    /**
     * Called when the number of items that fit changes.
     */
    onChange: (count: number) => void;
}

/**
 * Track how many items fit in a container's height as it resizes.
 *
 * Sizes items by the tallest one seen since the last resize, so items of uneven height
 * aren't cut off. The count only drops while the items overflow, so a container that
 * sizes to its own content keeps the count it already shows.
 */
export class FitCountController implements ReactiveController {
    public count: number | null = null;

    #observer: ResizeObserver | null = null;
    #observed: Element | null = null;
    #itemSize = 0;

    constructor(
        protected host: ReactiveControllerHost,
        protected init: FitCountControllerInit,
    ) {
        host.addController(this);
    }

    public hostUpdated(): void {
        const container = this.init.container() ?? null;

        if (container !== this.#observed) {
            this.#observer?.disconnect();
            this.#observed = container;
            this.#itemSize = 0;

            if (container) {
                this.#observer ??= new ResizeObserver(() => {
                    this.#itemSize = 0;
                    this.measure();
                });

                this.#observer.observe(container);
            }
        }

        this.measure();
    }

    public hostDisconnected(): void {
        this.#observer?.disconnect();
        this.#observer = null;
        this.#observed = null;
    }

    public measure(): void {
        const container = this.#observed;

        if (!container) return;

        this.#itemSize = Math.max(this.#itemSize, this.init.itemSize());

        const available = container.clientHeight - (this.init.reserved?.() ?? 0);
        const next = estimateFitCount(available, this.#itemSize, this.init);

        if (next === this.count) return;

        const overflowing = container.scrollHeight > container.clientHeight;

        if (this.count !== null && next < this.count && !overflowing) return;

        this.count = next;
        this.init.onChange(next);
    }
}
