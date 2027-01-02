import { SidebarEntry } from "./types";

import { msg } from "@lit/localize";

/**
 * @param canEnterprise Whether this build includes the enterprise app, which the Licenses page
 *   needs.
 */
// prettier-ignore
export const createAdminSidebarEntries = (canEnterprise: boolean): readonly SidebarEntry[] => [
    [null, msg("Dashboards"), { key: "dashboards", expanded: true, icon: "fas fa-chart-pie" }, [
        ["/administration/overview", msg("Overview")],
        ["/administration/dashboard/users", msg("User Statistics")]]
    ],
    [null, msg("Applications"), { key: "applications", icon: "pf-icon pf-icon-applications" }, [
        ["/core/applications", msg("Applications"), ["application-view"]],
        ["/core/providers", msg("Providers"), ["provider-view"]],
        ["/outpost/outposts", msg("Outposts"), ["outpost-view"]]]
    ],
    [null, msg("Access Governance", { id: "sidebar.access-governance.label" }), { key: "access-governance", icon: "fas fa-clipboard-check" }, [
        ["/requests/access-requests", msg("Access Requests"), {enterprise:true}],
        ["/requests/rules", msg("Access Request Rules", { id: "sidebar.access-request-rules.label" }), {enterprise:true}],
        ["/events/lifecycle-reviews", msg("Lifecycle Reviews", { id: "sidebar.lifecycle-reviews.label" }), {enterprise:true}],
        ["/events/lifecycle-rules", msg("Lifecycle Review Rules", { id: "sidebar.lifecycle-review-rules.label" }), {enterprise:true}],
        ["/events/expiration-rules", msg("Expiration Rules"), {enterprise:true}],
        ["/events/offboardings", msg("Offboardings"), {enterprise:true}]]
    ],
    [null, msg("Flows and Stages"), { key: "flows-stages", icon: "pf-icon pf-icon-process-automation"  }, [
        ["/flow/flows", msg("Flows"), ["flow-view"]],
        ["/flow/stages", msg("Stages")],
        ["/flow/stages/prompts", msg("Prompts")]]
    ],
    [null, msg("Customization"), { key: "customization", icon: "pf-icon pf-icon-infrastructure"  }, [
        ["/policy/policies", msg("Policies")],
        ["/core/property-mappings", msg("Property Mappings")],
        ["/blueprints/instances", msg("Blueprints")],
        ["/files", msg("Files")],
        ["/core/brands", msg("Brands")]]
    ],
    [null, msg("Endpoint Devices"), { key: "endpoint-devices", icon: "fas fa-laptop"  }, [
        ["/endpoints/devices", msg("Devices"), ["device-view"]],
        ["/endpoints/groups", msg("Device access groups")],
        ["/endpoints/connectors", msg("Connectors"), ["connector-view"]]]
    ],
    [null, msg("Directory"), { key: "directory", icon: "pf-icon pf-icon-users" }, [
        ["/identity/users", msg("Users"), ["user-view"]],
        ["/identity/groups", msg("Groups"), ["group-view"]],
        ["/identity/agents", msg("Agents"), {enterprise:true}],
        ["/identity/object-attributes", msg("Object attributes")],
        ["/core/sources", msg("Federation and Social login"), ["source-view"]],
        ["/core/tokens", msg("Tokens and App passwords")],
        ["/flow/stages/invitations", msg("Invitations")]]
    ],
    [null, msg("Permissions", { id: "sidebar.permissions.label" }), { key: "permissions", icon: "pf-icon pf-icon-locked" }, [
        ["/identity/roles", msg("Roles"), ["role-view"]],
        ["/identity/initial-permissions", msg("Initial Permissions")],
        ["/identity/custom-permissions", msg("Custom Permissions")],
        ["/identity/permission-checks", msg("Permission Checks")]]
    ],
    [null, msg("Events and Monitoring", { id: "sidebar.events-and-monitoring.label" }), { key: "events", icon: "pf-icon pf-icon-catalog" }, [
        ["/events/log", msg("Logs"), ["event-view"]],
        ["/events/rules", msg("Notification Rules")],
        ["/events/transports", msg("Notification Transports")],
        ["/policy/reputation", msg("Reputation scores")],
        ["/events/exports", msg("Data Exports"), {enterprise:true}]]
    ],
    [null, msg("System"), { key: "system", icon: "fas fa-cog" }, [
        ["/crypto/certificates", msg("Certificates")],
        ["/admin/settings", msg("Settings")],
        ["/administration/system-tasks", msg("System Tasks"), ["system-tasks"]],
        ["/outpost/integrations", msg("Outpost Integrations")],
        // Not marked `enterprise`: it is where unlicensed enterprise entries lead, so it needs no notice.
        ...(canEnterprise ? [["/enterprise/licenses", msg("Licenses")] satisfies SidebarEntry] : [])]
    ],
];
