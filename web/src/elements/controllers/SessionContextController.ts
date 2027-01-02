import { aki } from "#common/api/client";
import { type APIResult, isAPIResultReady } from "#common/api/responses";
import { applyThemeChoice, formatColorScheme } from "#common/theme";
import { createUIConfig, DefaultUIConfig } from "#common/ui/config";
import { applyLocaleChange } from "#common/ui/locale/persist";
import { autoDetectLanguage } from "#common/ui/locale/utils";
import { isGuest, me } from "#common/users";
import { WebsocketClient } from "#common/ws/WebSocketClient";

import {
    CommandPaletteState,
    PaletteCommandDefinitionInit,
    PaletteCommandNamespace,
} from "#elements/commands/shared";
import { ReactiveContextController } from "#elements/controllers/ReactiveContextController";
import { AKConfigMixin, kAKConfig } from "#elements/mixins/config";
import { kAKLocale, type LocaleMixin } from "#elements/mixins/locale";
import {
    canAccessAdmin,
    SessionContext,
    SessionMixin,
    UIConfigContext,
} from "#elements/mixins/session";
import { toAdminInterface, toUserInterface } from "#elements/router/core/interfaces";
import type { ReactiveElementHost } from "#elements/types";

import { AKDrawerChangeEvent } from "#components/notifications/events";

import { CoreApi, SessionUser } from "@goauthentik/api";

import { setUser } from "@sentry/browser";

import { ContextProvider } from "@lit/context";
import { msg } from "@lit/localize";

/**
 * A controller that provides the session information to the element.
 *
 * @see {@linkcode SessionMixin}
 */
export class SessionContextController extends ReactiveContextController<APIResult<SessionUser>> {
    protected static override logPrefix = "session";

    public host: ReactiveElementHost<LocaleMixin & SessionMixin & AKConfigMixin>;
    public context: ContextProvider<SessionContext>;

    protected uiConfigContext: ContextProvider<UIConfigContext>;

    constructor(
        host: ReactiveElementHost<SessionMixin & AKConfigMixin>,
        initialValue?: APIResult<SessionUser>,
    ) {
        super();

        this.host = host;

        this.context = new ContextProvider(this.host, {
            context: SessionContext,
            initialValue: initialValue ?? { loading: true, error: null },
        });

        this.uiConfigContext = new ContextProvider(this.host, {
            context: UIConfigContext,
            initialValue: DefaultUIConfig,
        });
    }

    protected apiEndpoint(requestInit?: RequestInit) {
        return me(requestInit);
    }

    #refreshCommandsFrameID = -1;

    #commands = new CommandPaletteState({
        target: this.host,
    });

    protected doRefresh(session: APIResult<SessionUser>): void {
        this.context.setValue(session);
        this.host.session = session;

        if (
            this.host.isConnected &&
            isAPIResultReady(session) &&
            session.user &&
            !isGuest(session.user)
        ) {
            WebsocketClient.connect();
        } else {
            WebsocketClient.close();
        }

        if (!isAPIResultReady(session)) return;

        const localeHint: string | undefined = session.user.settings.locale;

        if (localeHint) {
            const locale = autoDetectLanguage(localeHint);
            const activeLocale = this.host[kAKLocale]?.getLocale();

            // Locale is fixed per page load. On a normal load the server has already
            // resolved the user's saved locale into this page, so this is a no-op.
            // It only differs right after the user changes their language in settings:
            // persist the new preference and reload so the whole UI — including
            // server-rendered strings — comes back translated.
            if (activeLocale && locale !== activeLocale) {
                this.logger.info(`Applying user's configured locale '${locale}' via reload`);
                applyLocaleChange(locale);

                return;
            }
        }

        const { settings = {} } = session.user || {};

        const nextUIConfig = createUIConfig(settings);
        this.uiConfigContext.setValue(nextUIConfig);
        this.host.uiConfig = nextUIConfig;
        const colorScheme = formatColorScheme(nextUIConfig.theme.base);

        applyThemeChoice(colorScheme, this.host.ownerDocument);

        const config = this.host[kAKConfig];

        if (config?.errorReporting.sendPii) {
            this.logger.info("Sentry with PII enabled.");

            setUser({ email: session.user.email });
        }

        this.#refreshCommandsFrameID = requestAnimationFrame(this.#refreshCommands);
    }

    #refreshCommands = (): void => {
        const session = this.context.value;

        if (!isAPIResultReady(session)) {
            this.#commands.clear();

            return;
        }

        const group = msg("Session");
        const weight = 0.5;

        const commands: PaletteCommandDefinitionInit[] = [
            {
                namespace: PaletteCommandNamespace.Navigation,

                label: msg("User settings"),
                prefix: msg("Navigate to", { id: "command-palette.prefix.navigate" }),
                group,
                weight,
                action: () => {
                    window.location.assign(toUserInterface("settings"));
                },
            },
        ];

        const { notificationDrawer, apiDrawer } = this.host.uiConfig?.enabledFeatures ?? {};
        const drawerGroup = msg("Interface");

        if (apiDrawer) {
            commands.push({
                label: msg("API requests drawer", {
                    id: "command-palette.label.api-requests-drawer",
                }),
                prefix: msg("Toggle", { id: "command-palette.prefix.toggle" }),
                group: drawerGroup,
                weight,
                action: AKDrawerChangeEvent.dispatchAPIToggle,
            });
        }

        if (notificationDrawer) {
            commands.push({
                label: msg("Notifications drawer", {
                    id: "command-palette.label.notifications-drawer",
                }),
                prefix: msg("Toggle", { id: "command-palette.prefix.toggle" }),
                group: drawerGroup,
                weight,

                action: AKDrawerChangeEvent.dispatchNotificationsToggle,
            });
        }

        if (canAccessAdmin(session.user)) {
            commands.push({
                label: msg("Admin interface"),
                prefix: msg("Navigate to", { id: "command-palette.prefix.navigate" }),
                group,
                weight,
                action: () => {
                    window.location.assign(toAdminInterface());
                },
            });
        }

        if (session.original) {
            commands.push({
                label: msg("Stop impersonation"),
                suffix: msg("Reloads page", { id: "command-palette.prefix.reloads-page" }),
                group,
                weight,
                action: async () => {
                    await aki(CoreApi).coreUsersImpersonateEndRetrieve();
                    window.location.reload();
                },
            });
        }

        this.#commands.set(commands);
    };

    public override hostConnected() {
        this.logger.debug("Host connected, refreshing session");
        this.refresh();
    }

    public override hostDisconnected() {
        WebsocketClient.close();
        this.context.clearCallbacks();
        cancelAnimationFrame(this.#refreshCommandsFrameID);

        super.hostDisconnected();
    }
}
