import { analyzeText, isHintType } from "#index";

import { expect, test } from "vitest";

test("Correctly discovers dispatched events and corresponding event types", () => {
    using analysis = analyzeText({
        fileName: "test.ts",
        text: `
        class MyElement extends HTMLElement {
            myMethod() {
                this.dispatchEvent(new CustomEvent("my-event"));
                this.dispatchEvent(new CustomEvent("my-event-2", { detail: "foobar" }));
                this.dispatchEvent(new CustomEvent<number>("my-event-3"));
                this.dispatchEvent(new MouseEvent("my-event-4"));
                this.dispatchEvent(new Event("my-event-5"));
            }
        }
        customElements.define("my-element", MyElement);
        `,
    });
    const { events } = analysis.results[0]!.componentDefinitions[0]!.declaration!;
    const typeOf = (name: string) => {
        const type = events.find((event) => event.name === name)?.type?.();

        return type && !isHintType(type) ? analysis.checker.typeToString(type) : undefined;
    };

    expect(events).toHaveLength(5);
    expect(typeOf("my-event")).toBe("CustomEvent<unknown>");
    expect(typeOf("my-event-2")).toBe("CustomEvent<string>");
    expect(typeOf("my-event-3")).toBe("CustomEvent<number>");
    expect(typeOf("my-event-4")).toBe("MouseEvent");
    expect(typeOf("my-event-5")).toBe("Event");
});
