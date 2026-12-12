import { CSRFHeaderName, readCSRFToken } from "#common/api/csrf";
import { AKRequestPostEvent, APIRequestInfo } from "#common/api/events";
import { AKEnterpriseRefreshEvent, AKRefreshEvent } from "#common/events";
import { MessageLevel } from "#common/messages";
import { formatAcceptLanguageHeader } from "#common/ui/locale/utils";

import { showMessage } from "#elements/messages/MessageContainer";
import { RouterNavigateEvent } from "#elements/router/core/navigation";

import { ConsoleLogger, Logger } from "#logger/browser";

import {
    CurrentBrand,
    FetchParams,
    Middleware,
    RequestContext,
    ResponseContext,
} from "@goauthentik/api";

import { html } from "lit";

export const AcceptLanguage = "Accept-Language";

export class LoggingMiddleware implements Middleware {
    #logger: Logger;

    constructor(brand: CurrentBrand) {
        const prefix =
            brand.matchedDomain && brand.matchedDomain !== "authentik-default"
                ? `api/${brand.matchedDomain}`
                : "api";

        this.#logger = ConsoleLogger.prefix(prefix);
    }

    post({ response, init, url }: ResponseContext): Promise<Response> {
        const parsedURL = URL.canParse(url) ? new URL(url) : null;
        const path = parsedURL ? parsedURL.pathname + parsedURL.search : url;

        if (response.ok) {
            this.#logger.debug(`${init.method} ${path}`);
        } else {
            this.#logger.warn(`${response.status} ${init.method} ${path}`);
        }

        return Promise.resolve(response);
    }
}

export class CSRFMiddleware implements Middleware {
    pre?(context: RequestContext): Promise<FetchParams | void> {
        context.init.headers = {
            ...context.init.headers,
            [CSRFHeaderName]: readCSRFToken(),
        };

        return Promise.resolve(context);
    }
}

export class EventMiddleware implements Middleware {
    post?(context: ResponseContext): Promise<Response | void> {
        const requestInfo: APIRequestInfo = {
            time: new Date().getTime(),
            method: (context.init.method || "GET").toUpperCase(),
            path: context.url,
            status: context.response.status,
        };

        window.dispatchEvent(new AKRequestPostEvent(requestInfo));

        return Promise.resolve(context.response);
    }
}

export class LocaleMiddleware implements Middleware {
    #locale: string;

    /**
     * The page's `?locale=` override, forwarded so the server doesn't answer
     * in the user's saved locale instead.
     */
    #override: string | null;

    constructor(languageTag: Intl.UnicodeBCP47LocaleIdentifier) {
        this.#locale = formatAcceptLanguageHeader(languageTag);
        this.#override = new URLSearchParams(self.location?.search).get("locale");
    }

    pre(context: RequestContext): Promise<FetchParams | void> {
        context.init.headers = {
            ...context.init.headers,
            [AcceptLanguage]: this.#locale,
        };

        if (this.#override) {
            const url = new URL(context.url, self.location.origin);
            url.searchParams.set("locale", this.#override);
            context.url = url.toString();
        }

        return Promise.resolve(context);
    }
}

export class DevRepeatedRequestsMiddleware implements Middleware, Disposable {
    #requests: string[] = [];
    #counts = new Map<string, number>();
    #warnings = new Set<string>();

    public clear = () => {
        this.#requests = [];
        this.#counts.clear();
        this.#warnings.clear();
    };

    #timeoutID = -1;

    public clearAfterIdle = () => {
        clearTimeout(this.#timeoutID);
        this.#timeoutID = setTimeout(this.clear, 1000);
    };

    constructor(protected readonly maxRequests: number = 10) {
        window.addEventListener(RouterNavigateEvent.eventName, this.clear, { passive: true });
        window.addEventListener("popstate", this.clear, { passive: true });

        window.addEventListener(AKRefreshEvent.eventName, this.clear, { passive: true });
        window.addEventListener(AKEnterpriseRefreshEvent.eventName, this.clear, { passive: true });

        window.addEventListener("click", this.clearAfterIdle, { passive: true });
    }

    public [Symbol.dispose]() {
        window.removeEventListener(RouterNavigateEvent.eventName, this.clear);
        window.removeEventListener("popstate", this.clear);

        window.removeEventListener(AKRefreshEvent.eventName, this.clear);
        window.removeEventListener(AKEnterpriseRefreshEvent.eventName, this.clear);

        window.removeEventListener("click", this.clearAfterIdle);
    }

    public async pre(context: RequestContext): Promise<FetchParams | void> {
        if (context.init.method?.toUpperCase() !== "GET" || !context.url) {
            return context;
        }

        const reqSig = context.url;
        const count = (this.#counts.get(reqSig) ?? 0) + 1;

        this.#counts.set(reqSig, count);
        this.#requests.push(reqSig);

        if (count > 2 && !this.#warnings.has(reqSig)) {
            this.#warnings.add(reqSig);

            const formattedURL = URL.canParse(reqSig) ? new URL(reqSig).pathname : reqSig;

            requestAnimationFrame(() => {
                showMessage(
                    {
                        level: MessageLevel.warning,
                        message: "[Dev] Consecutive requests detected",
                        description: html`${count} identical requests to
                            <pre style="text-wrap: auto">${formattedURL}</pre>`,
                    },
                    true,
                );
            });
        }

        if (this.#requests.length > this.maxRequests) {
            const removed = this.#requests.shift()!;
            const removedCount = this.#counts.get(removed)!;

            if (removedCount === 1) {
                this.#counts.delete(removed);
                this.#warnings.delete(removed);
            } else {
                this.#counts.set(removed, removedCount - 1);
            }
        }

        return context;
    }
}
