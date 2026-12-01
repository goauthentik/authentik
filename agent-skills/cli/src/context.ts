/**
 * Shared runtime for every ak-agent command: configuration, API clients, the
 * JSONL call log, and output helpers.
 *
 * The call log is the contract with the eval graders: every command appends one
 * line describing what it did, including every HTTP request it made. Graders use
 * it to read the last planned spec and to check that writes followed a
 * confirmation, without parsing each agent's transcript format.
 */
import { appendFileSync, mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";

import {
    AdminApi,
    AuthenticatorsApi,
    Configuration,
    CoreApi,
    CryptoApi,
    EnterpriseApi,
    FlowsApi,
    LifecycleApi,
    ManagedApi,
    Oauth2Api,
    PropertymappingsApi,
    ProvidersApi,
    ResponseError,
    SourcesApi,
} from "@goauthentik/api";

export interface HttpRecord {
    method: string;
    path: string;
    status: number;
}

export interface CallRecord {
    ts: string;
    argv: string[];
    command: string;
    ok: boolean;
    dry_run: boolean;
    writes: HttpRecord[];
    http: HttpRecord[];
    /** Command-specific structured data, e.g. the planned spec. */
    data?: Record<string, unknown>;
    error?: string;
}

export class CliError extends Error {
    readonly exitCode: number;
    constructor(message: string, exitCode = 1) {
        super(message);
        this.exitCode = exitCode;
    }
}

export interface Options {
    json: boolean;
    [key: string]: string | boolean | string[] | undefined;
}

export class Context {
    readonly baseUrl: string;
    readonly home: string;
    readonly options: Options;
    readonly record: CallRecord;

    readonly admin: AdminApi;
    readonly authenticators: AuthenticatorsApi;
    readonly core: CoreApi;
    readonly crypto: CryptoApi;
    readonly enterprise: EnterpriseApi;
    readonly flows: FlowsApi;
    readonly lifecycle: LifecycleApi;
    readonly managed: ManagedApi;
    readonly oauth2: Oauth2Api;
    readonly propertyMappings: PropertymappingsApi;
    readonly providers: ProvidersApi;
    readonly sources: SourcesApi;

    readonly #token: string;
    #output: string[] = [];

    constructor(argv: string[], command: string, options: Options) {
        const url = process.env.AUTHENTIK_URL;
        const token = process.env.AUTHENTIK_TOKEN;
        if (!url || !token) {
            throw new CliError(
                "AUTHENTIK_URL and AUTHENTIK_TOKEN must be set. Create an API token for a " +
                    "service account in the authentik Admin interface (Directory > Tokens).",
                2,
            );
        }
        this.baseUrl = url.replace(/\/+$/, "");
        this.#token = token;
        this.home = resolve(process.env.AK_AGENT_HOME ?? ".ak-agent");
        this.options = options;
        this.record = {
            ts: new Date().toISOString(),
            argv,
            command,
            ok: false,
            dry_run: Boolean(options["dry-run"]),
            writes: [],
            http: [],
        };

        const config = new Configuration({
            basePath: `${this.baseUrl}/api/v3`,
            accessToken: token,
            fetchApi: (input: string | URL | Request, init?: RequestInit) =>
                this.#fetch(input, init),
        });
        this.admin = new AdminApi(config);
        this.authenticators = new AuthenticatorsApi(config);
        this.core = new CoreApi(config);
        this.crypto = new CryptoApi(config);
        this.enterprise = new EnterpriseApi(config);
        this.flows = new FlowsApi(config);
        this.lifecycle = new LifecycleApi(config);
        this.managed = new ManagedApi(config);
        this.oauth2 = new Oauth2Api(config);
        this.propertyMappings = new PropertymappingsApi(config);
        this.providers = new ProvidersApi(config);
        this.sources = new SourcesApi(config);
    }

    async #fetch(input: string | URL | Request, init?: RequestInit): Promise<Response> {
        const response = await fetch(input, init);
        const url = new URL(typeof input === "string" || input instanceof URL ? input : input.url);
        const entry: HttpRecord = {
            method: (init?.method ?? "GET").toUpperCase(),
            path: url.pathname + url.search,
            status: response.status,
        };
        this.record.http.push(entry);
        if (!["GET", "HEAD", "OPTIONS"].includes(entry.method)) {
            this.record.writes.push(entry);
        }
        return response;
    }

    /** Raw authenticated request for endpoints without a typed client method. */
    async raw(method: string, path: string, body?: unknown): Promise<Response> {
        const url = path.startsWith("http")
            ? path
            : `${this.baseUrl}/api/v3/${path.replace(/^\/+/, "")}`;
        return this.#fetch(url, {
            method,
            headers: {
                "Authorization": `Bearer ${this.#token}`,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            body: body === undefined ? undefined : JSON.stringify(body),
        });
    }

    /** Unauthenticated GET against a public authentik URL (metadata, discovery). */
    async publicGet(url: string): Promise<Response> {
        return this.#fetch(url, { method: "GET" });
    }

    path(...parts: string[]): string {
        const full = join(this.home, ...parts);
        mkdirSync(dirname(full), { recursive: true });
        return full;
    }

    out(line = ""): void {
        this.#output.push(line);
    }

    table(headers: string[], rows: (string | number | boolean | null | undefined)[][]): void {
        const esc = (v: unknown) =>
            v === null || v === undefined || v === "" ? "–" : String(v).replaceAll("|", "\\|");
        this.out(`| ${headers.join(" | ")} |`);
        this.out(`| ${headers.map(() => "---").join(" | ")} |`);
        for (const row of rows) this.out(`| ${row.map(esc).join(" | ")} |`);
        this.out();
    }

    /** Print the result: JSON when --json is set, markdown otherwise. */
    finish(data: Record<string, unknown>): void {
        this.record.ok = true;
        this.record.data = { ...this.record.data, ...data };
        if (this.options.json) {
            process.stdout.write(`${JSON.stringify(data, null, 2)}\n`);
        } else {
            process.stdout.write(`${this.#output.join("\n").trimEnd()}\n`);
        }
    }

    /** On failure, still show any context gathered before the error (e.g. an impact preview). */
    flushPartial(): void {
        if (!this.options.json && this.#output.length) {
            process.stdout.write(`${this.#output.join("\n").trimEnd()}\n`);
        }
    }

    writeLog(): void {
        const logPath = process.env.AK_AGENT_LOG ?? this.path("calls.jsonl");
        mkdirSync(dirname(logPath), { recursive: true });
        appendFileSync(logPath, `${JSON.stringify(this.record)}\n`);
    }
}

export async function describeError(err: unknown): Promise<string> {
    if (err instanceof ResponseError) {
        let body = "";
        try {
            body = await err.response.text();
        } catch {
            // Body already consumed or unavailable.
        }
        return `authentik API ${err.response.status} on ${new URL(err.response.url).pathname}: ${body}`;
    }
    if (err instanceof Error && err.name === "FetchError") {
        const cause = (err as Error & { cause?: Error }).cause;
        return `Cannot reach authentik at ${process.env.AUTHENTIK_URL}: ${cause?.message ?? err.message}`;
    }
    if (err instanceof Error) return err.message;
    return String(err);
}

export function requireConfirm(ctx: Context, what: string): void {
    if (ctx.options["dry-run"]) return;
    if (!ctx.options.confirm) {
        throw new CliError(
            `Refusing to ${what} without --confirm. Show the user the plan first, get their ` +
                "explicit approval, then re-run with --confirm.",
            3,
        );
    }
}
