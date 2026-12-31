import { AuthentikConfigContext } from "#elements/mixins/config";

import { CapabilitiesEnum, type Config } from "@goauthentik/api";

import { ContextConsumer } from "@lit/context";
import type { ReactiveControllerHost } from "lit";

export interface CapabilitiesConsumerOptions {
    /**
     * Whether to re-render the host when the provided configuration changes.
     *
     * @default true
     */
    subscribe?: boolean;
}

/**
 * Reactive controller that consumes {@linkcode AuthentikConfigContext} and exposes
 * capability checks without class mixin wrapping or definite-assignment assertions.
 *
 * ```ts
 * export class MyElement extends AKElement {
 *     protected capabilities = new CapabilitiesConsumer(this);
 *
 *     protected override render() {
 *         if (this.capabilities.can(CapabilitiesEnum.CanDebug)) {
 *             // ...
 *         }
 *     }
 * }
 * ```
 */
export class CapabilitiesConsumer<
    Host extends ReactiveControllerHost & HTMLElement = ReactiveControllerHost & HTMLElement,
> extends ContextConsumer<typeof AuthentikConfigContext, Host> {
    public constructor(host: Host, options: CapabilitiesConsumerOptions = {}) {
        super(host, {
            context: AuthentikConfigContext,
            subscribe: options.subscribe ?? true,
        });
    }

    /**
     * The current application configuration, or `null` before the context has resolved.
     */
    public get config(): Readonly<Config> | null {
        return this.value ?? null;
    }

    /**
     * Check whether the current instance advertises a given capability.
     *
     * Returns `false` safely if no {@linkcode AuthentikConfigContext} provider is present
     * (for example in standalone pages, Storybook, or isolated tests).
     */
    public can(capability: CapabilitiesEnum): boolean {
        return this.value?.capabilities.includes(capability) ?? false;
    }
}

export { CapabilitiesEnum };
