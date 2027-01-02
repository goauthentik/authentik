/**
 * @file Time-based one-time passwords (RFC 6238) for driving TOTP stages.
 */

import { createHmac } from "node:crypto";

const BASE32_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";

function decodeBase32(input: string): Buffer {
    const bytes: number[] = [];
    let buffer = 0;
    let bits = 0;

    for (const char of input.toUpperCase().replace(/=+$/, "")) {
        const value = BASE32_ALPHABET.indexOf(char);

        if (value === -1) throw new TypeError(`Invalid base32 character: ${char}`);

        buffer = (buffer << 5) | value;
        bits += 5;

        if (bits >= 8) {
            bits -= 8;
            bytes.push((buffer >> bits) & 0xff);
        }
    }

    return Buffer.from(bytes);
}

/**
 * An authenticator app for one `otpauth://totp/...` URI.
 *
 * authentik rejects a code from a time step it has already accepted, and accepts one step
 * either side of its clock. Each code comes from the step after the last one used.
 */
export class TOTPAuthenticator {
    readonly #secret: Buffer;
    readonly #digits: number;
    readonly #period: number;
    readonly #algorithm: string;

    #lastStep = -Infinity;

    constructor(uri: string) {
        const params = new URL(uri).searchParams;

        this.#secret = decodeBase32(params.get("secret") ?? "");
        this.#digits = Number(params.get("digits") ?? 6);
        this.#period = Number(params.get("period") ?? 30);
        this.#algorithm = (params.get("algorithm") ?? "SHA1").toLowerCase();
    }

    /**
     * The next unused code. Waits for the next period when the window has none left.
     */
    public async code(): Promise<string> {
        const periodMs = this.#period * 1000;
        let current = Math.floor(Date.now() / periodMs);
        const step = Math.max(current, this.#lastStep + 1);

        while (step > current + 1) {
            await new Promise((resolve) => setTimeout(resolve, periodMs - (Date.now() % periodMs)));
            current = Math.floor(Date.now() / periodMs);
        }

        this.#lastStep = step;

        const counter = Buffer.alloc(8);

        counter.writeBigUInt64BE(BigInt(step));

        const digest = createHmac(this.#algorithm, this.#secret).update(counter).digest();
        const start = digest[digest.length - 1] & 0x0f;
        const code = (digest.readUInt32BE(start) & 0x7fffffff) % 10 ** this.#digits;

        return code.toString().padStart(this.#digits, "0");
    }
}
