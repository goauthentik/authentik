import {
    GenericError,
    GenericErrorFromJSON,
    ResponseError,
    ValidationError,
    ValidationErrorFromJSON,
} from "@goauthentik/api";

import { sentenceCase } from "change-case";

//#region HTTP

/**
 * Common HTTP status names used in the API and their corresponding codes.
 */
export const HTTPStatusCode = {
    BadRequest: 400,
    Forbidden: 403,
    InternalServiceError: 500,
} as const satisfies Record<string, number>;

export type HTTPStatusCode = (typeof HTTPStatusCode)[keyof typeof HTTPStatusCode];

export type HTTPErrorJSONTransformer<T = unknown> = (json: T) => APIError;

export const HTTPStatusCodeTransformer: Record<number, HTTPErrorJSONTransformer> = {
    [HTTPStatusCode.BadRequest]: ValidationErrorFromJSON,
    [HTTPStatusCode.Forbidden]: GenericErrorFromJSON,
} as const;

//#endregion

//#region Type Predicates

/**
 * A function that determines the specific type of error.
 */
export type ErrorPredicate<T> = (error: unknown) => error is T;

/**
 * Recursively checks if an error or any of its causes satisfies a given predicate.
 *
 * This is useful for unwrapping errors that may be wrapped in multiple layers of `Error` objects
 * with causes.
 *
 * @param error The error to check.
 * @param predicate The type predicate to apply to the error and its causes.
 *
 * @returns The first error in the chain that satisfies the predicate, or `null` if none do.
 */
export function findCause<T>(error: unknown, predicate: ErrorPredicate<T>): T | null {
    if (predicate(error)) {
        return error;
    }

    if (error instanceof Error && error.cause) {
        return findCause(error.cause, predicate);
    }

    return null;
}

/**
 * Type predicate to check if a response contains a JSON body.
 *
 * This is useful to guard against parsing errors when attempting to read the response body.
 */
export function isJSONResponse(response: Response): boolean {
    return Boolean(response.headers.get("content-type")?.includes("application/json"));
}

/**
 * An error originating from an aborted request.
 *
 * @see {@linkcode isAbortError} to check if an error originates from an aborted request.
 */
export interface AbortErrorLike extends DOMException {
    name: "AbortError";
}

/**
 * Type predicate to check if an error originates from an aborted request.
 *
 * @see {@link https://developer.mozilla.org/en-US/docs/Web/API/AbortController/abort | MDN}
 */
export function isAbortError(error: unknown): error is AbortErrorLike {
    return error instanceof DOMException && error.name === "AbortError";
}

/**
 * Type predicate to check if an error originates from an aborted request.
 *
 * @see {@linkcode isAbortError} for the underlying implementation.
 */
export function isCausedByAbortError(error: unknown): error is AbortErrorLike {
    return (
        error instanceof Error &&
        // ---
        (isAbortError(error) || isAbortError(error.cause))
    );
}

/**
 * An error originating from a request aborted by {@linkcode AbortSignal.timeout}.
 *
 * @see {@linkcode isTimeoutError} to check if an error originates from a timed-out request.
 */
export interface TimeoutErrorLike extends DOMException {
    name: "TimeoutError";
}

/**
 * Type predicate to check if an error originates from a timed-out request.
 *
 * @see {@link https://developer.mozilla.org/en-US/docs/Web/API/AbortSignal/timeout_static | MDN}
 */
export function isTimeoutError(error: unknown): error is TimeoutErrorLike {
    return error instanceof DOMException && error.name === "TimeoutError";
}

/**
 * Type predicate to check if an error originates from a timed-out request.
 *
 * @see {@linkcode isTimeoutError} for the underlying implementation.
 */
export function isCausedByTimeoutError(error: unknown): error is TimeoutErrorLike {
    return (
        error instanceof Error &&
        // ---
        (isTimeoutError(error) || isTimeoutError(error.cause))
    );
}

//#endregion

//#region API

/**
 * A descriptor to provide a human readable error message for a given HTTP status code.
 *
 * @see {@linkcode ResponseErrorMessages} for a list of fallback error messages.
 */
interface ResponseErrorDescriptor {
    headline: string;
    reason: string;
}

/**
 * Fallback error messages for HTTP status codes used when a more specific error message is not
 * available in the response.
 */
export const ResponseErrorMessages: Record<number, ResponseErrorDescriptor> = {
    [HTTPStatusCode.BadRequest]: {
        headline: "Bad request",
        reason: "The server did not understand the request",
    },
    [HTTPStatusCode.InternalServiceError]: {
        headline: "Internal server error",
        reason: "An unexpected error occurred",
    },
} as const;

/**
 * An API response error, typically derived from a {@linkcode Response} body.
 *
 * @see {@linkcode parseAPIResponseError}
 */
export type APIError = ValidationError | GenericError;

/**
 * Given an error-like object, attempts to normalize it into a {@linkcode GenericError}
 * suitable for display to the user.
 */
export function createSyntheticGenericError(detail?: string): GenericError {
    const syntheticGenericError: GenericError = {
        detail: detail || ResponseErrorMessages[HTTPStatusCode.InternalServiceError].reason,
    };

    return syntheticGenericError;
}

/**
 * An error that contains a native response object.
 *
 * @see {@linkcode isResponseErrorLike} to determine if an error contains a response object.
 */
export type APIErrorWithResponse = Pick<ResponseError, "response" | "message">;

/**
 * Type guard to check if an error contains a HTTP {@linkcode Response} object.
 *
 * @see {@linkcode parseAPIResponseError} to parse the response body into a {@linkcode APIError}.
 */
export function isResponseErrorLike(errorLike: unknown): errorLike is APIErrorWithResponse {
    if (!errorLike || typeof errorLike !== "object") {
        return false;
    }

    return "response" in errorLike && errorLike.response instanceof Response;
}

/**
 * Composes a human readable error message from a {@linkcode ResponseErrorDescriptor}.
 *
 * Note that this is kept separate from localization to lower the complexity of the error handling
 * code.
 */
export function composeResponseErrorDescriptor(descriptor: ResponseErrorDescriptor): string {
    return `${descriptor.headline}: ${descriptor.reason}`;
}

export const ErrorFieldFallbackKeys = [
    // ---
    "detail", // OpenAPI
    "nonFieldErrors", // ValidationError, from gen-ts
    "non_field_errors", // ValidationError, raw (often nested) response
    "message", // Error.prototype.message
    "string", // OpenAPI
] as const;

export type FallbackError = Record<
    (typeof ErrorFieldFallbackKeys)[number],
    string | readonly unknown[] | undefined
>;

/**
 * Attempts to pluck a human readable error message from a {@linkcode ValidationError}.
 */
export function pluckErrorDetail(validationError: ValidationError, fallback?: string): string;
/**
 * Attempts to pluck a human readable error message from a {@linkcode GenericError}.
 */
export function pluckErrorDetail(genericError: GenericError, fallback?: string): string;
/**
 * Attempts to pluck a human readable error message from an `Error` object.
 */
export function pluckErrorDetail(error: Error, fallback?: string): string;
/**
 * Attempts to pluck a human readable error message from an error-like object.
 *
 * Prioritizes the `detail` key, then the `message` key.
 */
export function pluckErrorDetail(errorLike: unknown, fallback?: string): string;

export function pluckErrorDetail(errorLike: unknown, fallback?: string): string {
    if (typeof errorLike === "string" && errorLike) {
        return errorLike;
    }

    fallback ||= composeResponseErrorDescriptor(
        ResponseErrorMessages[HTTPStatusCode.InternalServiceError],
    );

    if (!errorLike || typeof errorLike !== "object") {
        return fallback;
    }

    for (const fieldKey of ErrorFieldFallbackKeys) {
        if (!(fieldKey in errorLike)) {
            continue;
        }

        const value = (errorLike as FallbackError)[fieldKey];

        if (typeof value === "string" && value) {
            return value;
        }

        // DRF sends non-field errors as a list
        if (Array.isArray(value)) {
            const messages = value.filter(
                (item): item is string => typeof item === "string" && !!item,
            );

            if (messages.length > 1) {
                return messages.join(", ");
            }
        }
    }

    return fallback;
}

/**
 * Given API error, parses the response body and transforms it into a {@linkcode APIError}.
 */
export async function parseAPIResponseError<T extends APIError = APIError>(
    source: unknown,
): Promise<T> {
    const apiError = findCause(source, isResponseErrorLike);

    if (!apiError) {
        const message = source instanceof Error ? source.message : String(apiError);

        return createSyntheticGenericError(message) as T;
    }

    const { response } = apiError;
    let message: string | undefined;

    if (apiError && apiError !== source) {
        // The API error is wrapped in another error.
        const wrapperMessage = pluckErrorDetail(source);
        message = wrapperMessage ? `${wrapperMessage}: ${message}` : message;
    } else {
        message = apiError.message;
    }

    if (!isJSONResponse(response)) {
        return createSyntheticGenericError(message || response.statusText) as T;
    }

    return response
        .json()
        .then((body) => {
            const transformer = HTTPStatusCodeTransformer[response.status];
            const transformedBody = transformer ? transformer(body) : body;

            return transformedBody as unknown as T;
        })
        .catch((transformerError: unknown) => {
            console.error("Failed to parse response error body", transformerError);

            return createSyntheticGenericError(message || response.statusText) as T;
        });
}

//#endregion

//#region Validation errors

/**
 * Pluck a field error from a validation error.
 *
 * This is used to create a fallback error message when the API returns
 * a validation error that isn't associated with field within the form.
 *
 * We can still show the error message, to at least give the user some feedback.
 */
export function pluckFallbackFieldErrors(parsedError: APIError): string[] {
    let fallback: string[] = [];

    for (const [fieldName, fieldErrors] of Object.entries(parsedError)) {
        if (Array.isArray(fieldErrors)) {
            return [`${sentenceCase(fieldName)}: ${fieldErrors.join(", ")}`];
        }

        if (typeof fieldErrors === "string") {
            fallback = [`${sentenceCase(fieldName)}: ${fieldErrors}`];
        }
    }

    return fallback;
}

//#endregion
