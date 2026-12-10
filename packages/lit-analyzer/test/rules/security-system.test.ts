import { getDiagnostics, hasDiagnostic, hasNoDiagnostics } from "#test/helpers/analyze";

import { test } from "vitest";

const preface = `
  class TrustedResourceUrl {};
  class SafeUrl {};
  class SafeStyle {};

  const trustedResourceUrl = new TrustedResourceUrl();
  const safeUrl = new SafeUrl();
  const safeStyle = new SafeStyle();

	const anyValue: any = {};
`;

test("May bind string to script src with default config", () => {
    const { diagnostics } = getDiagnostics('html`<script .src=${"/foo.js"}></script>`', {});
    hasNoDiagnostics(diagnostics);
});

test("May not bind string to script src with ClosureSafeTypes config", () => {
    const { diagnostics } = getDiagnostics('html`<script src=${"/foo.js"}></script>`', {
        securitySystem: "ClosureSafeTypes",
    });
    hasDiagnostic(diagnostics, "no-incompatible-type-binding");
});

test("May not bind string to script .src with ClosureSafeTypes config", () => {
    const { diagnostics } = getDiagnostics('html`<script .src=${"/foo.js"}></script>`', {
        securitySystem: "ClosureSafeTypes",
    });
    hasDiagnostic(diagnostics, "no-incompatible-type-binding");
});

test("May pass static string to script src with ClosureSafeTypes config", () => {
    const { diagnostics } = getDiagnostics('html`<script src="/foo.js"></script>`', {
        securitySystem: "ClosureSafeTypes",
    });
    hasNoDiagnostics(diagnostics);
});

let testName = "May not pass a TrustedResourceUrl to script src with default config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(
        preface + "html`<script src=${trustedResourceUrl}></script>`",
    );
    hasDiagnostic(diagnostics, "no-complex-attribute-binding");
});

testName = "May not pass a TrustedResourceUrl to script .src with default config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(
        preface + "html`<script .src=${trustedResourceUrl}></script>`",
    );
    hasDiagnostic(diagnostics, "no-incompatible-type-binding");
});

testName = "May pass a TrustedResourceUrl to script src with ClosureSafeTypes config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(
        preface + "html`<script src=${trustedResourceUrl}></script>`",
        { securitySystem: "ClosureSafeTypes" },
    );
    hasNoDiagnostics(diagnostics);
});

testName = "May pass a TrustedResourceUrl to script .src with ClosureSafeTypes config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(
        preface + "html`<script .src=${trustedResourceUrl}></script>`",
        { securitySystem: "ClosureSafeTypes" },
    );
    hasNoDiagnostics(diagnostics);
});

testName = "May not pass a SafeUrl to script src with ClosureSafeTypes config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(preface + "html`<script src=${safeUrl}></script>`", {
        securitySystem: "ClosureSafeTypes",
    });
    hasDiagnostic(diagnostics, "no-complex-attribute-binding");
});

testName = "May not pass a SafeUrl to script .src with ClosureSafeTypes config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(preface + "html`<script .src=${safeUrl}></script>`", {
        securitySystem: "ClosureSafeTypes",
    });
    hasDiagnostic(diagnostics, "no-incompatible-type-binding");
});

testName = "May pass `any` to script src with ClosureSafeTypes config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(preface + "html`<script src=${anyValue}></script>`", {
        securitySystem: "ClosureSafeTypes",
    });
    hasNoDiagnostics(diagnostics);
});

testName = "May pass `any` to script .src with ClosureSafeTypes config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(preface + "html`<script .src=${anyValue}></script>`", {
        securitySystem: "ClosureSafeTypes",
    });
    hasNoDiagnostics(diagnostics);
});

testName =
    "May pass either a SafeUrl, a TrustedResourceUrl, a string, or `any` to img src with ClosureSafeTypes config";
test(testName, () => {
    hasNoDiagnostics(
        getDiagnostics(preface + "html`<img src=${safeUrl}>`", {
            securitySystem: "ClosureSafeTypes",
        }).diagnostics,
    );

    hasNoDiagnostics(
        getDiagnostics(preface + "html`<img src=${trustedResourceUrl}>`", {
            securitySystem: "ClosureSafeTypes",
        }).diagnostics,
    );

    hasNoDiagnostics(
        getDiagnostics(preface + "html`<img src=${'/img.webp'}>`", {
            securitySystem: "ClosureSafeTypes",
        }).diagnostics,
    );

    hasNoDiagnostics(
        getDiagnostics(preface + "html`<img src=${anyValue}>`", {
            securitySystem: "ClosureSafeTypes",
        }).diagnostics,
    );
});

testName =
    "May pass either a SafeUrl, a TrustedResourceUrl, a string, or `any` to img .src with ClosureSafeTypes config";
test(testName, () => {
    hasNoDiagnostics(
        getDiagnostics(preface + "html`<img .src=${safeUrl}>`", {
            securitySystem: "ClosureSafeTypes",
        }).diagnostics,
    );

    hasNoDiagnostics(
        getDiagnostics(preface + "html`<img .src=${trustedResourceUrl}>`", {
            securitySystem: "ClosureSafeTypes",
        }).diagnostics,
    );

    hasNoDiagnostics(
        getDiagnostics(preface + "html`<img .src=${'/img.webp'}>`", {
            securitySystem: "ClosureSafeTypes",
        }).diagnostics,
    );

    hasNoDiagnostics(
        getDiagnostics(preface + "html`<img .src=${anyValue}>`", {
            securitySystem: "ClosureSafeTypes",
        }).diagnostics,
    );
});

testName = "May pass a string to style with ClosureSafeTypes config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(preface + 'html`<div style=${"color: red"}></div>`', {
        securitySystem: "ClosureSafeTypes",
    });
    hasNoDiagnostics(diagnostics);
});

testName = "May pass a string to .style with ClosureSafeTypes config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(preface + 'html`<div .style=${"color: red"}></div>`', {
        securitySystem: "ClosureSafeTypes",
    });
    hasNoDiagnostics(diagnostics);
});

testName = "May pass a SafeStyle to style with ClosureSafeTypes config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(preface + "html`<div style=${safeStyle}></div>`", {
        securitySystem: "ClosureSafeTypes",
    });
    hasNoDiagnostics(diagnostics);
});

testName = "May pass a SafeStyle to .style with ClosureSafeTypes config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(preface + "html`<div .style=${safeStyle}></div>`", {
        securitySystem: "ClosureSafeTypes",
    });
    hasNoDiagnostics(diagnostics);
});

testName = "May pass a `any` to style with ClosureSafeTypes config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(preface + "html`<div style=${anyValue}></div>`", {
        securitySystem: "ClosureSafeTypes",
    });
    hasNoDiagnostics(diagnostics);
});

testName = "May pass a `any` to .style with ClosureSafeTypes config";
test(testName, () => {
    const { diagnostics } = getDiagnostics(preface + "html`<div .style=${anyValue}></div>`", {
        securitySystem: "ClosureSafeTypes",
    });
    hasNoDiagnostics(diagnostics);
});

testName = "Types renamed by Clutz are properly matched against allowed types.";
test(testName, () => {
    const { diagnostics } = getDiagnostics(
        [
            {
                fileName: "main.ts",
                text: `
					// A type name known to have been output by Clutz.
					class module$contents$goog$html$SafeUrl_SafeUrl {}

					html\`<a href='\${"abc" as module$contents$goog$html$SafeUrl_SafeUrl}'>This is a link.</a>\`;

					// A type name of the same format.
					class module$some$clutz$name_TrustedResourceUrl {}

					html\`<script src='\${"abc" as module$some$clutz$name_TrustedResourceUrl}'></script>\`;
				`,
            },
        ],
        {
            securitySystem: "ClosureSafeTypes",
        },
    );
    hasNoDiagnostics(diagnostics);
});
