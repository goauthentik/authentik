/**
 * @file Renders a stage's form in the document tree.
 */

import { documentTreeHost } from "#elements/utils/render-roots";

import { ReactiveController, ReactiveControllerHost, render } from "lit";

/**
 * The slot a stage's {@linkcode DocumentFormController} form is projected through.
 *
 * Password managers such as KeePassXC-Browser look for inputs in `document.body` and descend
 * at most one shadow root by default. A stage renders two shadow roots deep (the flow
 * executor's, then its own), so fields rendered there are never offered for autofill. The
 * form therefore lives in the flow executor's light DOM, in the document tree, and the
 * executor forwards this slot to the stage, which shows it in the card. CAPTCHA widgets take
 * the same route through `CAPTCHA_SLOT`.
 */
export const DOCUMENT_FORM_SLOT = "document-form";

/**
 * Keeps a stage's `<form>` in the document tree and renders the stage's form template into it
 * after each update, so refs are set before the stage's own `firstUpdated` and `updated` run.
 *
 * The stage shows the form by rendering `<slot name=${DOCUMENT_FORM_SLOT}>` where the form
 * belongs. Since the form lives in the document, only document styles reach it; see
 * `#styles/if/flow/document-form.css`.
 */
export class DocumentFormController implements ReactiveController {
    public readonly form: HTMLFormElement;

    #host: ReactiveControllerHost & HTMLElement;
    #renderForm: () => unknown;

    constructor(
        host: ReactiveControllerHost & HTMLElement,
        renderForm: () => unknown,
        onSubmit: (event: SubmitEvent) => unknown,
    ) {
        this.#host = host;
        this.#renderForm = renderForm;

        this.form = host.ownerDocument.createElement("form");
        this.form.slot = DOCUMENT_FORM_SLOT;
        this.form.className = "pf-c-form";
        this.form.addEventListener("submit", onSubmit);

        host.addController(this);
    }

    public hostConnected(): void {
        documentTreeHost(this.#host)?.append(this.form);
    }

    public hostUpdated(): void {
        render(this.#renderForm(), this.form, { host: this.#host });
    }

    // The form lives outside the stage's subtree, so removing the stage does not take it along.
    public hostDisconnected(): void {
        this.form.remove();
    }
}
