"""OpenID conformance: basic certification plan with dynamically registered clients (DCR)."""

import json
from os import environ
from pathlib import Path
from time import sleep
from typing import Any

from django.utils import timezone

from authentik.common.oauth.constants import SCOPE_AUTHENTIK_DCR
from authentik.core.models import Application
from authentik.lib.generators import generate_id
from authentik.providers.oauth2.models import (
    AccessToken,
    OAuth2DynamicClientRegistration,
    OAuth2Provider,
    ScopeMapping,
)
from tests.openid_conformance.base import TestOpenIDConformance
from tests.openid_conformance.conformance import Conformance


class TestOpenIDConformanceDCR(TestOpenIDConformance):
    """Run the basic plan with `client_registration=dynamic_client`.

    Unlike the other conformance tests this one records the result of every module and
    fails at the end, so a single run gives the full picture of what DCR gets wrong.
    Set `AUTHENTIK_CONFORMANCE_MODULES` to a comma-separated list of substrings to run a
    subset of the plan's modules."""

    def setUp(self):
        super().setUp()
        self.provider = OAuth2Provider.objects.get(
            client_id="4054d882aff59755f2f279968b97ce8806a926e1"
        )
        self.dcr, _ = OAuth2DynamicClientRegistration.objects.get_or_create(
            provider=self.provider,
            defaults={"override_authorization_flow": self.provider.authorization_flow},
        )
        self.dcr.override_property_mappings.set(
            ScopeMapping.objects.filter(
                scope_name__in=["openid", "profile", "email", "address", "phone", "offline_access"]
            )
        )
        dcr_scope = ScopeMapping.objects.get(managed="goauthentik.io/providers/oauth2/scope-dcr")
        self.provider.property_mappings.add(dcr_scope)
        self.initial_access_token = AccessToken.objects.create(
            user=self.user,
            provider=self.provider,
            token=generate_id(),
            auth_time=timezone.now(),
            _scope=SCOPE_AUTHENTIK_DCR,
            _id_token=json.dumps({}),
        )
        self.test_plan_config["client"] = {
            "client_name": "authentik-dcr",
            "initial_access_token": self.initial_access_token.token,
        }
        self.test_plan_config["client2"] = {
            "client_name": "authentik-dcr-2",
            "initial_access_token": self.initial_access_token.token,
        }
        self.test_plan_config.pop("client_secret_post", None)

    def run_test(
        self,
        test_name: str,
        test_plan_config: dict[str, Any],
        test_variant: dict[str, Any] | None = None,
    ):
        self.conformance = Conformance(f"https://{self.host}:8443", None, verify_ssl=False)
        test_plan = self.conformance.create_test_plan(test_name, test_plan_config, test_variant)
        plan_id = test_plan["id"]
        wanted = [x for x in environ.get("AUTHENTIK_CONFORMANCE_MODULES", "").split(",") if x]
        results: list[tuple[str, str, str]] = []
        for test in test_plan["modules"]:
            module_name = test["testModule"]
            if wanted and not any(w in module_name for w in wanted):
                continue
            module_instance = self.conformance.create_test_from_plan_with_variant(
                plan_id, module_name, test["variant"]
            )
            module_id = module_instance["id"]
            try:
                self.run_single_test(module_id)
                module = self.conformance.wait_for_state(
                    module_id, ["FINISHED"], timeout=self.wait_timeout
                )
                result = module["result"]
            except Exception as exc:  # noqa: BLE001
                result = f"EXCEPTION {exc}"
            failures = [
                x.get("msg", "")
                for x in self.conformance.get_test_log(module_id)
                if x.get("result") in ("FAILURE", "WARNING")
            ]
            results.append((module_name, result, " | ".join(failures)[:600]))
            self.logger.info("conformance module", name=module_name, result=result)
            sleep(2)
        report = Path(__file__).parent / "exports" / f"dcr-results-{plan_id}.txt"
        report.write_text("\n".join(f"{r}\t{n}\t{f}" for n, r, f in results))
        self.conformance.export_html(plan_id, Path(__file__).parent / "exports")
        registered = Application.objects.filter(name__startswith="authentik-dcr").count()
        self.logger.info("dynamically registered apps left behind", count=registered)
        bad = [x for x in results if x[1] not in ("PASSED", "SKIPPED", "WARNING", "REVIEW")]
        summary = "\n".join(f"{r:<10} {n}" for n, r, _ in results)
        self.assertEqual(bad, [], f"\n{summary}\nfull report: {report}")

    def test_oidcc_basic_certification_test_dynamic_client(self):
        self.run_test(
            "oidcc-basic-certification-test-plan",
            self.test_plan_config,
            {
                "server_metadata": "discovery",
                "client_registration": "dynamic_client",
            },
        )
