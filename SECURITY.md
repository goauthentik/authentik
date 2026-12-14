authentik takes security very seriously. We follow the rules of [responsible disclosure](https://en.wikipedia.org/wiki/Responsible_disclosure), and we urge our community to do so as well, instead of reporting vulnerabilities publicly. This allows us to patch the issue quickly, announce its existence and release the fixed version.

## Independent audits and pentests

We are committed to engaging in regular pentesting and security audits of authentik. Defining and adhering to a cadence of external testing ensures a stronger probability that our code base, our features, and our architecture is as secure and non-exploitable as possible. For more details about specific audits and pentests, refer to [Audits and Certificates](https://docs.goauthentik.io/security/audits-and-certs/).

## What authentik classifies as a CVE

CVE (Common Vulnerability and Exposure) is a system designed to aggregate all vulnerabilities. As such, a CVE will be issued when there is either a vulnerability or exposure. Per NIST, A vulnerability is:

“Weakness in an information system, system security procedures, internal controls, or implementation that could be exploited or triggered by a threat source.”

If it is determined that the issue does qualify as a CVE, a CVE number will be issued to the reporter from GitHub.

Even if the issue is not a CVE, we still greatly appreciate your help in hardening authentik.

## Our CNA

GitHub is the CNA (CVE Numbering Authority) for authentik. We request every authentik CVE ID from GitHub through the [repository security advisory](https://docs.github.com/en/code-security/security-advisories/working-with-repository-security-advisories/about-repository-security-advisories) that the report was filed under. This places authentik vulnerabilities in the scope of [GitHub, Inc. (CNA-2019-0009)](https://www.cve.org/PartnerInformation/ListofPartners/partner/GitHub_M).

Please do not reserve or assign a CVE ID for authentik from any other CNA, including your own. A second ID creates a duplicate record for the same vulnerability. If you have already reserved an ID, please withdraw it and use the ID that GitHub assigns.

GitHub reviews each request, so assignment can take several weeks. We publish the advisory without waiting for the ID, and the ID is added to the advisory once GitHub assigns it.

## Supported Versions

(.x being the latest patch release for each version)

| Version   | Supported |
| --------- | --------- |
| 2026.8.x  | ✅        |
| 2026.11.x | ✅        |

## Reporting a Vulnerability

If you discover a potential vulnerability, please report it responsibly by submitting a private security advisory via our [repository’s advisory portal](https://github.com/goauthentik/authentik/security/advisories/new).

When submitting a report, please include as much detail as possible, such as:

- **Affected version(s)**: The version of authentik where the issue was identified.
- **Steps to reproduce**: A clear description or proof of concept to help us verify the issue.
- **Impact assessment**: How the vulnerability could be exploited and its potential effect.
- **Additional information**: Logs, configuration details (if relevant), or any suggested mitigations.

We kindly ask that you do not disclose the vulnerability publicly until we have confirmed and addressed the issue.

### Confirming receipt

When you submit a report, GitHub shows a message that we have been notified. That message is your confirmation of receipt, and we do not send a separate one. Please do not email us to ask whether a report arrived.

We reply in the comments on your advisory, not by email. To add information or ask a question, comment there. Until we close or publish the advisory, your report is in our queue, even if we have not replied yet.

### How we prioritize reports

We read every report when it arrives. We then work on reports in order of their real-world impact on authentik deployments, as we judge it. Reminders and the severity that you pick in the report do not change this order. Neither does the CVSS score, which only sets the severity of the published advisory (see [Severity levels](#severity-levels)).

:::info
CVSS measures how severe a vulnerability is on its own, not its risk to real deployments ([CVSS v3.1 User Guide](https://www.first.org/cvss/v3.1/user-guide#2-1-CVSS-Measures-Severity-not-Risk)).
:::

## Researcher Recognition

We value contributions from the security community. For each valid report, we will publish a dedicated entry on our Security Advisory page that optionally includes the reporter’s name (or preferred alias). Please note that while we do not currently offer monetary bounties, we are committed to giving researchers appropriate credit for their efforts in keeping authentik secure.

## Severity levels

authentik reserves the right to reclassify CVSS as necessary. To determine severity, we will use the CVSS calculator from NVD (https://nvd.nist.gov/vuln-metrics/cvss/v3-calculator). The calculated CVSS score will then be translated into one of the following categories:

| Score      | Severity |
| ---------- | -------- |
| 0.0        | None     |
| 0.1 – 3.9  | Low      |
| 4.0 – 6.9  | Medium   |
| 7.0 – 8.9  | High     |
| 9.0 – 10.0 | Critical |

## Intended functionality

The following capabilities are part of intentional system design and should not be reported as security vulnerabilities:

- Expressions (property mappings/policies/prompts) can execute arbitrary Python code without safeguards.

This is expected behavior. Any user with permission to create or modify objects containing expression fields can write code that is executed within authentik. If a vulnerability allows a user without the required permissions to write or modify code and have it executed, that would be a valid security report.

However, the fact that expressions are executed as part of normal operations is not considered a privilege escalation or security vulnerability.

- Blueprints can access all files on the filesystem.

This access is intentional to allow legitimate configuration and deployment tasks. It does not represent a security problem by itself.

- Importing blueprints allows arbitrary modification of application objects.

This is intended functionality. This behavior reflects the privileged design of blueprint imports. It is "exploitable" when importing blueprints from untrusted sources without reviewing the blueprint beforehand. However, any method to create, modify or execute blueprints without the required permissions would be a valid security report.

- Flow imports may contain objects other than flows (such as policies, users, groups, etc.)

This is expected behavior as flow imports are blueprint files.

- Prompt HTML is not escaped.

Prompts intentionally allow raw HTML, including script tags, so they can be used to create interactive or customized user interface elements. Because of this, scripts within prompts may affect or interact with the surrounding page as designed.

- Open redirects that do not include tokens or other sensitive information are not considered a security vulnerability.

Redirects that only change navigation flow and do not expose session tokens, API keys, or other confidential data are considered acceptable and do not require reporting.

- Outgoing network requests are not filtered.

The destinations of outgoing network requests (HTTP, TCP, etc.) made by authentik to configurable endpoints through objects such as OAuth Sources, SSO Providers, and others are not validated. Depending on your threat model, these requests should be restricted at the network level using appropriate firewall or network policies.

## Disclosure process

1. Vulnerability is reported via a GitHub Security Advisory, as listed above.
2. The authentik Security team will try to reproduce the issue and ask for more information if required.
3. A severity level is assigned.
4. If the issue qualifies as a CVE, a CVE ID is requested from GitHub, our CNA. See [Our CNA](#our-cna).
5. A fix is created, and if possible tested by the issue reporter.
6. The fix is backported to other supported versions, and if possible a workaround for other versions is created.
7. An announcement is sent out with a fixed release date and severity level of the issue. The announcement will be sent at least 24 hours before the release of the security fix.
8. The fixed version is released for the supported versions.
9. The security advisory is published. If GitHub has not assigned the CVE ID by then, the ID is added to the advisory once it arrives.

## Getting security notifications

To get security notifications, subscribe to the mailing list [here](https://groups.google.com/g/authentik-security-announcements) or join the [discord](https://goauthentik.io/discord) server.

## Contact

For general inquiries, you can reach the authentik Security team at [security@goauthentik.io](mailto:security@goauthentik.io).

_Please do not use email for vulnerability reports, instead use our [repository’s advisory portal](https://github.com/goauthentik/authentik/security/advisories/new)._

_For questions about a report that you have already submitted, comment on its advisory instead._
