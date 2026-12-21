import {
    clearNavigationGuards,
    hasNavigationGuards,
    mayNavigate,
    registerNavigationGuard,
} from "./guards.js";

import { afterEach, describe, expect, it, vi } from "vitest";

const destination = () => new URL("https://id.example.com/if/admin/core/providers");

describe("navigation guards", () => {
    afterEach(() => clearNavigationGuards());

    it("allows navigation when nothing is registered", () => {
        expect(mayNavigate(destination())).toBe(true);
        expect(hasNavigationGuards()).toBe(false);
    });

    it("allows navigation when every guard agrees", () => {
        registerNavigationGuard(() => true);
        registerNavigationGuard(() => true);

        expect(mayNavigate(destination())).toBe(true);
    });

    it("refuses navigation when one guard refuses", () => {
        registerNavigationGuard(() => true);
        registerNavigationGuard(() => false);

        expect(mayNavigate(destination())).toBe(false);
    });

    it("consults every guard even after one refuses", () => {
        const second = vi.fn(() => true);

        registerNavigationGuard(() => false);
        registerNavigationGuard(second);

        mayNavigate(destination());

        expect(second).toHaveBeenCalledOnce();
    });

    it("passes the destination to each guard, so a guard can allow its own subtree", () => {
        const guard = vi.fn((url: URL) => url.pathname.startsWith("/if/admin/core/"));

        registerNavigationGuard(guard);

        expect(mayNavigate(destination())).toBe(true);
        expect(mayNavigate(new URL("https://id.example.com/if/admin/flow/stages"))).toBe(false);
        expect(guard).toHaveBeenCalledTimes(2);
    });

    it("stops guarding once disposed", () => {
        const dispose = registerNavigationGuard(() => false);

        expect(mayNavigate(destination())).toBe(false);

        dispose();

        expect(mayNavigate(destination())).toBe(true);
        expect(hasNavigationGuards()).toBe(false);
    });

    it("ignores a disposer called twice", () => {
        const dispose = registerNavigationGuard(() => false);
        const stillGuarding = registerNavigationGuard(() => false);

        dispose();
        dispose();

        expect(hasNavigationGuards()).toBe(true);

        stillGuarding();
    });

    it("warns before a full page load while guarded", () => {
        const addEventListener = vi.spyOn(window, "addEventListener");
        const removeEventListener = vi.spyOn(window, "removeEventListener");

        const dispose = registerNavigationGuard(() => false);

        expect(addEventListener).toHaveBeenCalledWith("beforeunload", expect.any(Function));

        dispose();

        expect(removeEventListener).toHaveBeenCalledWith("beforeunload", expect.any(Function));

        addEventListener.mockRestore();
        removeEventListener.mockRestore();
    });
});
