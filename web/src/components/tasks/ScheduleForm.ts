import "#components/ak-switch-input";
import "#components/ak-cron-input";
import "#elements/forms/FormGroup";
import "#elements/forms/HorizontalFormElement";
import { aki } from "#common/api/client";
import { PFSize } from "#common/enums";

import { ModelForm } from "#elements/forms/ModelForm";
import { SlottedTemplateResult } from "#elements/types";

import { Schedule, TasksApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";

@customElement("ak-schedule-form")
export class ScheduleForm extends ModelForm<Schedule, string> {
    public static override verboseName = msg("Schedule");
    public static override verboseNamePlural = msg("Schedules");

    public override size: PFSize = PFSize.Small;

    protected override async loadInstance(pk: string): Promise<Schedule> {
        return aki(TasksApi).tasksSchedulesRetrieve({
            id: pk,
        });
    }

    public override getSuccessMessage(): string {
        if (!this.instance) {
            return "";
        }

        return msg("Successfully updated schedule.");
    }

    protected override async send(data: Schedule): Promise<Schedule | void> {
        if (!this.instance) {
            return;
        }

        return aki(TasksApi).tasksSchedulesUpdate({
            id: this.instance.id,
            scheduleRequest: data,
        });
    }

    protected override renderForm(): SlottedTemplateResult {
        return html`<ak-cron-input
                name="crontab"
                value=${ifDefined(this.instance?.crontab)}
                label=${msg("Crontab")}
                required
            ></ak-cron-input>
            <ak-switch-input
                name="paused"
                label=${msg("Paused")}
                ?checked=${this.instance?.paused ?? false}
                help=${msg(
                    "Prevent this schedule from running automatically. Tasks can still be run manually.",
                )}
            ></ak-switch-input>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-schedule-form": ScheduleForm;
    }
}
