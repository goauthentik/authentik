/**
 * @file Messages between the synchronous pipe transport and its I/O thread.
 */

export interface BridgeRequest {
    method: string;
    payload: string | Uint8Array;
    binary: boolean;
}

export type BridgeResponse =
    | { ok: true; value: string | Uint8Array }
    | { ok: false; message: string };

export interface BridgeWorkerData {
    pipe: string;
    signal: SharedArrayBuffer;
    port: MessagePort;
}

/**
 * Index in the signal array the I/O thread sets to wake the waiting thread.
 */
export const SIGNAL_INDEX = 0;
