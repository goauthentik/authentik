import { analyzeText, isHintType, type MemberType } from "#index";
import { isAssignableToHint } from "#test/helpers/util";

import { SymbolFlags, type Type } from "typescript/sync";
import { expect, test } from "vitest";

function eventsOf(text: string) {
    const analysis = analyzeText(text);

    return { analysis, events: analysis.results[0]!.componentDefinitions[0]!.declaration!.events };
}

test("jsdoc: Discovers custom events with @fires", () => {
    const { analysis, events } = eventsOf(
        `/**\n * @element\n * @fires my-event - This is a comment\n */\nclass MyElement extends HTMLElement {}`,
    );
    using _ = analysis;

    expect(events).toHaveLength(1);
    expect(events[0]!.name).toBe("my-event");
    expect(events[0]!.jsDoc?.description).toBe("This is a comment");
});

test("jsdoc: Discovers the detail type of custom events with @fires", () => {
    const { analysis, events } = eventsOf(
        `/**\n * @element\n * @fires {string} my-event\n * @fires my-second-event {number}\n */\nclass MyElement extends HTMLElement {}`,
    );
    using _ = analysis;
    const typeOf = (name: string) => events.find((event) => event.name === name)!.type!();

    expect(isAssignableToHint(analysis.checker, typeOf("my-event"), { kind: "string" })).toBe(true);
    expect(
        isAssignableToHint(analysis.checker, typeOf("my-second-event"), { kind: "number" }),
    ).toBe(true);
});

test("jsdoc: Discovers events declared with @fires that includes extra jsdoc information", () => {
    const { analysis, events } = eventsOf(
        `/**\n * @element\n * @fires InputSwitch#[CustomEvent]input-switch-check-changed Fires when check property changes\n */\nclass MyElement extends HTMLElement {}`,
    );
    using _ = analysis;

    expect(events).toHaveLength(1);
    expect(events[0]!.name).toBe("input-switch-check-changed");
    expect(events[0]!.jsDoc?.description).toBe("Fires when check property changes");
});

const LIB_EVENTS = `
/**
 * @element
 * @fires {MouseEvent} mouse-move
 * @fires {CustomEvent} custom-event-1
 * @fires {CustomEvent<string>} custom-event-2
 * @fires {Event} my-event
 */
class MyElement extends HTMLElement {}
`;

function libEventTypes() {
    const { analysis, events } = eventsOf(LIB_EVENTS);
    const { checker } = analysis;
    const libType = (name: string) =>
        checker.getDeclaredTypeOfSymbol(
            checker.resolveName(name, SymbolFlags.Interface, undefined, false)!,
        );
    const assertEvent = (name: string, typeName: string, libName: string) => {
        const type: MemberType | undefined = events.find((event) => event.name === name)?.type?.();

        expect(type && !isHintType(type), name).toBe(true);
        expect(checker.typeToString(type as Type)).toBe(typeName);
        expect(checker.isTypeAssignableTo(libType(libName), type as Type)).toBe(true);
    };

    return { analysis, events, assertEvent };
}

test("jsdoc: Discovers and correctly parses event types", () => {
    const { analysis, events, assertEvent } = libEventTypes();
    using _ = analysis;

    expect(events).toHaveLength(4);
    assertEvent("mouse-move", "MouseEvent", "MouseEvent");
    assertEvent("my-event", "Event", "Event");
});

// The TS 7 API cannot apply type arguments to a type parsed from text.
test.skip("jsdoc: Discovers generic event types with their type arguments", () => {
    const { analysis, assertEvent } = libEventTypes();
    using _ = analysis;

    assertEvent("custom-event-1", "CustomEvent", "CustomEvent");
    assertEvent("custom-event-2", "CustomEvent<string>", "CustomEvent");
});
