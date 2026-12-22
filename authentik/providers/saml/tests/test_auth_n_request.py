"""Test AuthN Request generator and parser"""

import tracemalloc
from base64 import b64encode
from json import loads
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from defusedxml.lxml import fromstring
from django.http.request import QueryDict
from django.test import TestCase
from django.urls import reverse
from guardian.utils import get_anonymous_user
from lxml import etree  # nosec
lazy import xmlsec

from authentik.admin.flags import patch_flag
from authentik.blueprints.tests import apply_blueprint
from authentik.common.saml.constants import (
    AES128_CBC,
    AES128_GCM,
    AES256_CBC,
    AES256_GCM,
    NS_MAP,
    SAML_BINDING_POST,
    SAML_NAME_ID_FORMAT_EMAIL,
    SAML_NAME_ID_FORMAT_UNSPECIFIED,
)
from authentik.common.saml.exceptions import (
    ERROR_ACS_URL_MISMATCH,
    ERROR_CANNOT_DECODE_REQUEST,
    CannotHandleAssertion,
)
from authentik.core.models import Application
from authentik.core.tests.utils import (
    RequestFactory,
    create_test_admin_user,
    create_test_cert,
    create_test_flow,
)
from authentik.crypto.models import CertificateKeyPair
from authentik.events.models import Event, EventAction
from authentik.flows.apps import ContinuousLogin
from authentik.flows.models import FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_APPLICATION
from authentik.flows.views.executor import SESSION_KEY_GET, SESSION_KEY_PLAN
from authentik.lib.generators import generate_id
from authentik.lib.xml import lxml_from_string
from authentik.policies.dummy.models import DummyPolicy
from authentik.policies.models import PolicyBinding
from authentik.providers.saml.models import (
    SAMLBindings,
    SAMLPropertyMapping,
    SAMLProvider,
    SAMLSession,
)
from authentik.providers.saml.processors.assertion import AssertionProcessor
from authentik.providers.saml.processors.authn_request_parser import AuthNRequestParser
from authentik.providers.saml.utils.encoding import deflate_and_base64_encode
from authentik.providers.saml.views.sso import SESSION_KEY_LAST_LOGIN_UID
from authentik.sources.saml.exceptions import MismatchedRequestID, SAMLException
from authentik.sources.saml.models import SAMLBindingTypes, SAMLSource
from authentik.sources.saml.processors.request import SESSION_KEY_REQUEST_ID, RequestProcessor
from authentik.sources.saml.processors.response import ResponseProcessor
from authentik.stages.consent.models import ConsentStage
from authentik.stages.dummy.models import DummyStage

POST_REQUEST = (
    "PD94bWwgdmVyc2lvbj0iMS4wIiBlbmNvZGluZz0iVVRGLTgiPz48c2FtbDJwOkF1dGhuUmVxdWVzdCB4bWxuczpzYW1sMn"
    "A9InVybjpvYXNpczpuYW1lczp0YzpTQU1MOjIuMDpwcm90b2NvbCIgQXNzZXJ0aW9uQ29uc3VtZXJTZXJ2aWNlVVJMPSJo"
    "dHRwczovL2V1LWNlbnRyYWwtMS5zaWduaW4uYXdzLmFtYXpvbi5jb20vcGxhdGZvcm0vc2FtbC9hY3MvMmQ3MzdmOTYtNT"
    "VmYi00MDM1LTk1M2UtNWUyNDEzNGViNzc4IiBEZXN0aW5hdGlvbj0iaHR0cHM6Ly9pZC5iZXJ5anUub3JnL2FwcGxpY2F0"
    "aW9uL3NhbWwvYXdzLXNzby9zc28vYmluZGluZy9wb3N0LyIgSUQ9ImF3c19MRHhMR2V1YnBjNWx4MTJneENnUzZ1UGJpeD"
    "F5ZDVyZSIgSXNzdWVJbnN0YW50PSIyMDIxLTA3LTA2VDE0OjIzOjA2LjM4OFoiIFByb3RvY29sQmluZGluZz0idXJuOm9h"
    "c2lzOm5hbWVzOnRjOlNBTUw6Mi4wOmJpbmRpbmdzOkhUVFAtUE9TVCIgVmVyc2lvbj0iMi4wIj48c2FtbDI6SXNzdWVyIH"
    "htbG5zOnNhbWwyPSJ1cm46b2FzaXM6bmFtZXM6dGM6U0FNTDoyLjA6YXNzZXJ0aW9uIj5odHRwczovL2V1LWNlbnRyYWwt"
    "MS5zaWduaW4uYXdzLmFtYXpvbi5jb20vcGxhdGZvcm0vc2FtbC9kLTk5NjcyZjgyNzg8L3NhbWwyOklzc3Vlcj48c2FtbD"
    "JwOk5hbWVJRFBvbGljeSBGb3JtYXQ9InVybjpvYXNpczpuYW1lczp0YzpTQU1MOjEuMTpuYW1laWQtZm9ybWF0OmVtYWls"
    "QWRkcmVzcyIvPjwvc2FtbDJwOkF1dGhuUmVxdWVzdD4="
)
REDIRECT_REQUEST = (
    "fZLNbsIwEIRfJfIdbKeFgEUipXAoEm0jSHvopTLJplhK7NTr9Oft6yRUKhekPdk73+yOdoWyqVuRdu6k9/DRAbrgu6k1iu"
    "EjJp3VwkhUKLRsAIUrxCF92IlwykRrjTOFqUmQIoJ1yui10dg1YA9gP1UBz/tdTE7OtSgo5WzKQzYditGeP8GW9rSQZk+H"
    "nAQbb6+07EGj7EI1j8SCeaVs21oVQ9dAoRqcf6OIhh6VLpV+pxZKZaFwlATbTUzeyqKazaqiDCO5WEQwZzKCagkwr8obWc"
    "qjb0PsYKvRSe1iErKQTTj3lYdc3HLBl68kyM4L340u19M5j4LiPs+zybjgC1gclvMNJFn104vB2P5L/TpW/kVNkqvBrug/"
    "+mjVikeP224y4/P7CdK6Nl9rC9JBTDihySi5vIbkFw=="
)
REDIRECT_SIGNATURE = (
    "UlOe1BItHVHM+io6rUZAenIqfibm7hM6wr9I1rcP5kPJ4N8cbkyqmAMh5LD2lUq3PDERJfjdO/oOKnvJmbD2y9MOObyR2d"
    "7Udv62KERrA0qM917Q+w8wrLX7w2nHY96EDvkXD4iAomR5EE9dHRuubDy7uRv2syEevc0gfoLi7W/5vp96vJgsaSqxnTp+"
    "QiYq49KyWyMtxRULF2yd+vYDnHCDME73mNSULEHfwCU71dvbKpnFaej78q7wS20gUk6ysOOXXtvDHbiVcpUb/9oyDgNAxU"
    "jVvPdh96AhBFj2HCuGZhP0CGotafTciu6YlsiwUpuBkIYgZmNWYa3FR9LS4Q=="
)
REDIRECT_SIG_ALG = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
REDIRECT_RELAY_STATE = "ss:mem:7a054b4af44f34f89dd2d973f383c250b6b076e7f06cfa8276008a6504eaf3c7"
REDIRECT_CERT = """-----BEGIN CERTIFICATE-----
MIIDCDCCAfCgAwIBAgIRAM5s+bhOHk4ChSpPkGSh0NswDQYJKoZIhvcNAQELBQAw
KzEpMCcGA1UEAwwgcGFzc2Jvb2sgU2VsZi1zaWduZWQgQ2VydGlmaWNhdGUwHhcN
MjAxMTA3MjAzNDIxWhcNMjExMTA4MjAzNDIxWjBUMSkwJwYDVQQDDCBwYXNzYm9v
ayBTZWxmLXNpZ25lZCBDZXJ0aWZpY2F0ZTERMA8GA1UECgwIcGFzc2Jvb2sxFDAS
BgNVBAsMC1NlbGYtc2lnbmVkMIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKC
AQEAuh+Bv6a/ogpic72X/sq86YiLzVjixnGqjc4wpsPPP00GX8jUAZJL4Tjo+sYK
IU2DF2/azlVqjkbLho4rGuuc8YkbFXBEXPYc5h3bseO2vk6sbbbWKV0mro1VFhBh
T59hBORuMMefmQdhFzsRNOGklIptQdg0quD8ET3+/uNfIT98S2ruZdYteFls46Sa
MokZFYVD6pWEYV4P2MKVAFqJX9bqBW0LfCCfFqHAOJjUZj9dtleg86d2WfedUOG2
LK0iLrydjhThbI0GUDhv0jWYkRlv04fdJ1WSRANYA3gBOnyw+Iigh2xNnYbVZMXT
I0BupIJ4UoODMc4QpD2GYJ6oGwIDAQABMA0GCSqGSIb3DQEBCwUAA4IBAQCCEF3e
Y99KxEBSR4H4/TvKbnh4QtHswOf7MaGdjtrld7l4u4Hc4NEklNdDn1XLKhZwnq3Z
LRsRlJutDzZ18SRmAJPXPbka7z7D+LA1mbNQElOgiKyQHD9rIJSBr6X5SM9As3CR
7QUsb8dg7kc+Jn7WuLZIEVxxMtekt0buWEdMJiklF0tCS3LNsP083FaQk/H1K0z6
3PWP26EFdwir3RyTKLY5CBLjKrUAo9O1l/WBVFYbdetnipbGGu5f6nk6nnxbwLLI
Dm52Vkq+xFDDUq9IqIoYvLaE86MDvtpMQEx65tIGU19vUf3fL/+sSfdRZ1HDzP4d
qNAZMq1DqpibfCBg
-----END CERTIFICATE-----"""


class TestAuthNRequest(TestCase):
    """Test AuthN Request generator and parser"""

    @apply_blueprint("system/providers-saml.yaml")
    def setUp(self):
        self.request_factory = RequestFactory()
        self.cert = create_test_cert()
        self.provider: SAMLProvider = SAMLProvider.objects.create(
            authorization_flow=create_test_flow(),
            acs_url="http://testserver/source/saml/provider/acs/",
            signing_kp=self.cert,
            verification_kp=self.cert,
        )
        self.provider.property_mappings.set(SAMLPropertyMapping.objects.all())
        self.provider.save()
        Application.objects.create(
            name="test-app",
            slug="test-app",
            provider=self.provider,
        )
        self.source = SAMLSource.objects.create(
            slug="provider",
            issuer_override="authentik",
            pre_authentication_flow=create_test_flow(),
            signing_kp=self.cert,
            verification_kp=self.cert,
            signed_assertion=True,
            binding_type=SAMLBindingTypes.POST,
        )

    def post_authn_request(self, application_slug: str = "test-app", relay_state="test_state"):
        """Send an SP-initiated AuthnRequest using the HTTP-POST binding."""
        request = RequestProcessor(
            self.source, self.request_factory.get("/"), relay_state
        ).build_auth_n()
        return self.client.post(
            reverse(
                "authentik_providers_saml:sso-post",
                kwargs={"application_slug": application_slug},
            ),
            {
                "SAMLRequest": b64encode(request.encode()).decode(),
                "RelayState": relay_state,
            },
        )

    def bind_excluded_consent_stage(self):
        """Bind a consent stage to the authorization flow whose policy excludes every user
        while the flow is planned."""
        binding = FlowStageBinding.objects.create(
            target=self.provider.authorization_flow,
            stage=ConsentStage.objects.create(name=generate_id()),
            order=0,
            evaluate_on_plan=True,
            re_evaluate_policies=False,
        )
        PolicyBinding.objects.create(
            target=binding,
            policy=DummyPolicy.objects.create(
                name=generate_id(), result=False, wait_min=0, wait_max=1
            ),
            order=0,
        )

    def executor_url(self, provider: SAMLProvider) -> str:
        """Flow executor API URL for a provider's authorization flow."""
        return reverse(
            "authentik_api:flow-executor",
            kwargs={"flow_slug": provider.authorization_flow.slug},
        )

    def assert_direct_post_response(self, response):
        """Assert a direct SAML HTTP-POST response and its side effects."""
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "if/saml_form_post.html")
        self.assertEqual(response.context_data["redirect_uri"], self.provider.acs_url)
        self.assertEqual(response.context_data["attrs"]["RelayState"], "test_state")
        self.assertIn("SAMLResponse", response.context_data["attrs"])
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["Pragma"], "no-cache")
        self.assertNotIn(SESSION_KEY_PLAN, self.client.session)
        self.assertTrue(SAMLSession.objects.filter(provider=self.provider).exists())
        self.assertTrue(Event.objects.filter(action=EventAction.AUTHORIZE_APPLICATION).exists())

    def test_post_response_empty_flow_is_direct(self):
        """An empty authorization flow returns the SAML POST form directly."""
        self.provider.sp_binding = SAMLBindings.POST
        self.provider.save()
        self.client.force_login(create_test_admin_user())

        self.assert_direct_post_response(self.post_authn_request())

    def test_post_response_empty_flow_error_is_error_page(self):
        """A direct SAML error renders an HTML error without exposing internal details."""
        self.provider.sp_binding = SAMLBindings.POST
        self.provider.save()
        self.client.force_login(create_test_admin_user())

        with patch.object(
            AssertionProcessor, "build_response", side_effect=SAMLException("internal test error")
        ):
            response = self.post_authn_request()

        self.assertEqual(response.status_code, 400)
        self.assertTemplateUsed(response, "if/error.html")
        self.assertContains(response, "Failed to process SAML assertion.", status_code=400)
        self.assertNotContains(response, "internal test error", status_code=400)
        self.assertNotIn(SESSION_KEY_PLAN, self.client.session)
        self.assertFalse(SAMLSession.objects.filter(provider=self.provider).exists())
        self.assertTrue(Event.objects.filter(action=EventAction.CONFIGURATION_ERROR).exists())

    @patch_flag(ContinuousLogin, True)
    def test_post_response_empty_flow_is_direct_with_continuous_login(self):
        """Continuous login does not force an empty authorization flow into the executor."""
        self.provider.sp_binding = SAMLBindings.POST
        self.provider.save()
        self.client.force_login(create_test_admin_user())

        self.assert_direct_post_response(self.post_authn_request())

    @patch_flag(ContinuousLogin, True)
    def test_redirect_response_empty_flow_is_direct_with_continuous_login(self):
        """An empty authorization flow returns the SAML Redirect response directly."""
        self.provider.sp_binding = SAMLBindings.REDIRECT
        self.provider.save()
        app = Application.objects.get(slug="test-app")
        params = RequestProcessor(
            self.source, self.request_factory.get("/"), "test_state"
        ).build_auth_n_detached()
        self.client.force_login(create_test_admin_user())

        response = self.client.get(
            reverse(
                "authentik_providers_saml:sso-redirect",
                kwargs={"application_slug": app.slug},
            ),
            params,
        )

        self.assertEqual(response.status_code, 302)
        redirect = urlparse(response["Location"])
        self.assertEqual(
            f"{redirect.scheme}://{redirect.netloc}{redirect.path}", self.provider.acs_url
        )
        redirect_query = parse_qs(redirect.query)
        self.assertEqual(redirect_query["RelayState"], ["test_state"])
        self.assertIn("SAMLResponse", redirect_query)
        self.assertNotIn(SESSION_KEY_PLAN, self.client.session)
        self.assertTrue(SAMLSession.objects.filter(provider=self.provider).exists())
        self.assertTrue(Event.objects.filter(action=EventAction.AUTHORIZE_APPLICATION).exists())

    def test_post_response_nonempty_flow_uses_executor(self):
        """A configured authorization stage keeps using the flow executor."""
        self.provider.sp_binding = SAMLBindings.POST
        self.provider.save()
        FlowStageBinding.objects.create(
            target=self.provider.authorization_flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=0,
        )
        self.client.force_login(create_test_admin_user())

        response = self.post_authn_request()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            urlparse(response["Location"]).path,
            reverse(
                "authentik_core:if-flow",
                kwargs={"flow_slug": self.provider.authorization_flow.slug},
            ),
        )
        self.assertIn(SESSION_KEY_PLAN, self.client.session)

    def test_post_response_excluded_stage_is_direct(self):
        """A configured stage that policies exclude for this user doesn't need the executor."""
        self.provider.sp_binding = SAMLBindings.POST
        self.provider.save()
        self.bind_excluded_consent_stage()
        self.client.force_login(create_test_admin_user())

        self.assert_direct_post_response(self.post_authn_request())

    @patch_flag(ContinuousLogin, True)
    def test_post_response_excluded_stage_uses_executor_with_continuous_login(self):
        """With continuous login, a configured stage keeps the response in the flow executor
        even when policies exclude it, since other tabs were told to wait for this flow."""
        self.provider.sp_binding = SAMLBindings.POST
        self.provider.save()
        self.bind_excluded_consent_stage()
        self.client.force_login(create_test_admin_user())

        response = self.post_authn_request()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            urlparse(response["Location"]).path,
            reverse(
                "authentik_core:if-flow",
                kwargs={"flow_slug": self.provider.authorization_flow.slug},
            ),
        )
        self.assertFalse(Event.objects.filter(action=EventAction.AUTHORIZE_APPLICATION).exists())
        challenge = self.client.get(self.executor_url(self.provider)).json()
        self.assertEqual(challenge["component"], "ak-stage-autosubmit")
        self.assertEqual(challenge["url"], self.provider.acs_url)

    def test_post_to_executor_final_stage_does_not_reissue_assertion(self):
        """A POST to the flow executor at the final stage keeps the challenge-response handling
        instead of issuing another assertion."""
        self.provider.sp_binding = SAMLBindings.POST
        self.provider.save()
        FlowStageBinding.objects.create(
            target=self.provider.authorization_flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=0,
        )
        self.client.force_login(create_test_admin_user())
        self.post_authn_request()
        executor_url = self.executor_url(self.provider)
        self.client.get(executor_url)
        self.client.post(
            executor_url, {"component": "ak-stage-dummy"}, content_type="application/json"
        )
        challenge = self.client.get(executor_url).json()
        self.assertEqual(challenge["component"], "ak-stage-autosubmit")
        authorize_events = Event.objects.filter(action=EventAction.AUTHORIZE_APPLICATION)
        self.assertEqual(authorize_events.count(), 1)

        response = self.client.post(
            executor_url, {"component": "ak-stage-autosubmit"}, content_type="application/json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(authorize_events.count(), 1)
        self.assertEqual(SAMLSession.objects.filter(provider=self.provider).count(), 1)

    def test_direct_post_response_keeps_other_tab_plan(self):
        """A direct SAML response in one tab leaves the flow another tab is running intact."""
        self.provider.sp_binding = SAMLBindings.POST
        self.provider.save()
        FlowStageBinding.objects.create(
            target=self.provider.authorization_flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=0,
        )
        direct_provider = SAMLProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            acs_url=self.provider.acs_url,
            sp_binding=SAMLBindings.POST,
            signing_kp=self.cert,
            verification_kp=self.cert,
        )
        direct_provider.property_mappings.set(SAMLPropertyMapping.objects.all())
        Application.objects.create(name="direct-app", slug="direct-app", provider=direct_provider)
        self.client.force_login(create_test_admin_user())

        # Tab A starts an authorization flow and stops at its first stage.
        self.post_authn_request(relay_state="tab_a")
        executor_url = self.executor_url(self.provider)
        executor_query = {"query": "next=%2Ftab-a%2F"}
        self.assertEqual(
            self.client.get(executor_url, executor_query).json()["component"], "ak-stage-dummy"
        )
        tab_a_plan = self.client.session[SESSION_KEY_PLAN]
        tab_a_get = self.client.session[SESSION_KEY_GET]

        # Tab B signs into an application with an empty authorization flow.
        response = self.post_authn_request("direct-app", relay_state="tab_b")
        self.assertTemplateUsed(response, "if/saml_form_post.html")
        self.assertEqual(response.context_data["attrs"]["RelayState"], "tab_b")
        self.assertTrue(SAMLSession.objects.filter(provider=direct_provider).exists())
        self.assertEqual(self.client.session[SESSION_KEY_PLAN].flow_pk, tab_a_plan.flow_pk)
        self.assertEqual(
            self.client.session[SESSION_KEY_PLAN].context[PLAN_CONTEXT_APPLICATION].slug,
            "test-app",
        )
        self.assertEqual(self.client.session[SESSION_KEY_GET], tab_a_get)

        # Tab A finishes with its own request.
        self.client.post(
            executor_url,
            {"component": "ak-stage-dummy"},
            content_type="application/json",
            query_params=executor_query,
        )
        challenge = self.client.get(executor_url, executor_query).json()
        self.assertEqual(challenge["component"], "ak-stage-autosubmit")
        self.assertEqual(challenge["url"], self.provider.acs_url)
        self.assertEqual(challenge["attrs"]["RelayState"], "tab_a")

    def test_signed_valid(self):
        """Test generated AuthNRequest with valid signature"""
        http_request = self.request_factory.get("/")

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        auth_n = request_proc.get_auth_n()
        self.assertEqual(auth_n.attrib["ProtocolBinding"], SAML_BINDING_POST)

        request = request_proc.build_auth_n()
        # Now we check the ID and signature
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        self.assertEqual(parsed_request.id, request_proc.request_id)
        self.assertEqual(parsed_request.relay_state, "test_state")

    def test_redirect_binding_flow_redirect_includes_resume_url(self):
        """Test SP-initiated Redirect binding keeps the original SAML URL as next."""
        app = Application.objects.get(slug="test-app")
        FlowStageBinding.objects.create(
            target=self.provider.authorization_flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=0,
        )
        http_request = self.request_factory.get("/")
        params = RequestProcessor(self.source, http_request, "test_state").build_auth_n_detached()
        self.client.force_login(create_test_admin_user())
        url = reverse(
            "authentik_providers_saml:sso-redirect",
            kwargs={"application_slug": app.slug},
        )

        response = self.client.get(url, params)

        self.assertEqual(response.status_code, 302)
        redirect_query = parse_qs(urlparse(response["Location"]).query)
        self.assertIn("next", redirect_query)

        next_url = urlparse(redirect_query["next"][0])
        self.assertEqual(next_url.path, url)
        next_query = parse_qs(next_url.query)
        for key, value in params.items():
            self.assertEqual(next_query[key], [value])

    @patch_flag(ContinuousLogin, True)
    def test_redirect_binding_continuous_login_final_redirect(self):
        """Test SP-initiated Redirect binding returns a final redirect challenge under
        continuous login, instead of an un-validated-serializer error."""
        self.provider.sp_binding = SAMLBindings.REDIRECT
        self.provider.save()
        FlowStageBinding.objects.create(
            target=self.provider.authorization_flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=0,
        )
        app = Application.objects.get(slug="test-app")
        http_request = self.request_factory.get("/")
        params = RequestProcessor(self.source, http_request, "test_state").build_auth_n_detached()
        self.client.force_login(create_test_admin_user())

        # Initiate the SP-initiated request, which plans the flow and redirects into the executor.
        initiate = self.client.get(
            reverse(
                "authentik_providers_saml:sso-redirect",
                kwargs={"application_slug": app.slug},
            ),
            params,
        )
        self.assertEqual(initiate.status_code, 302)

        # Drive the flow executor to completion, reaching SAMLFlowFinalView.
        executor_url = reverse(
            "authentik_api:flow-executor",
            kwargs={"flow_slug": self.provider.authorization_flow.slug},
        )
        challenge = self.client.get(executor_url)
        self.assertEqual(challenge.json()["component"], "ak-stage-dummy")
        advance = self.client.post(
            executor_url,
            {"component": "ak-stage-dummy"},
            content_type="application/json",
        )
        self.assertEqual(advance.status_code, 302)
        response = self.client.get(executor_url)

        self.assertEqual(response.status_code, 200)
        body = loads(response.content.decode())
        self.assertEqual(body["component"], "xak-flow-redirect")
        self.assertTrue(body["final_redirect"])
        self.assertNotIn("continuous_login_hold", body)
        self.assertTrue(body["to"].startswith(self.provider.acs_url))

    def test_request_encrypt(self):
        """Test full SAML Request/Response flow, fully encrypted, for each supported algorithm"""
        self.source.encryption_kp = self.cert
        self.source.save()
        for algorithm in (AES128_CBC, AES256_CBC, AES128_GCM, AES256_GCM):
            with self.subTest(algorithm=algorithm):
                self.provider.encryption_kp = self.cert
                self.provider.encryption_algorithm = algorithm
                self.provider.save()
                http_request = self.request_factory.get("/", user=get_anonymous_user())

                # First create an AuthNRequest
                request_proc = RequestProcessor(self.source, http_request, "test_state")
                request = request_proc.build_auth_n()

                # To get an assertion we need a parsed request (parsed by provider)
                parsed_request = AuthNRequestParser(self.provider).parse(
                    b64encode(request.encode()).decode(), "test_state"
                )
                # Now create a response and convert it to string (provider)
                response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
                response = response_proc.build_response()

                # The chosen algorithm must be the one advertised on the wire
                response_xml = lxml_from_string(response.encode())
                self.assertEqual(
                    response_xml.xpath(
                        "//xenc:EncryptedData/xenc:EncryptionMethod/@Algorithm",
                        namespaces=NS_MAP,
                    ),
                    [algorithm],
                )

                # Now parse the response (source), which decrypts the assertion
                http_request.POST = QueryDict(mutable=True)
                http_request.POST["SAMLResponse"] = b64encode(response.encode()).decode()

                response_parser = ResponseProcessor(self.source, http_request)
                response_parser.parse()

    def test_request_encrypt_cert_only(self):
        """Test SAML encryption with certificate-only keypair (no private key).

        This tests the scenario where the IdP (provider) only has the SP's public
        certificate for encryption, without a private key. This is the expected
        real-world scenario since the SP would never share their private key.
        """
        # Create a full keypair for the source (SP) - it needs the private key to decrypt
        full_keypair = create_test_cert()

        # Create a certificate-only keypair for the provider (IdP)
        # This simulates having only the SP's public certificate
        cert_only = CertificateKeyPair.objects.create(
            name=generate_id(),
            certificate_data=full_keypair.certificate_data,
            key_data="",  # No private key
        )

        self.provider.encryption_kp = cert_only
        self.provider.save()
        self.source.encryption_kp = full_keypair
        self.source.save()
        http_request = self.request_factory.get("/", user=get_anonymous_user())

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        # This should work with only the certificate (public key) for encryption
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        response = response_proc.build_response()

        # Now parse the response (source) - decryption requires the private key
        http_request.POST = QueryDict(mutable=True)
        http_request.POST["SAMLResponse"] = b64encode(response.encode()).decode()

        response_parser = ResponseProcessor(self.source, http_request)
        response_parser.parse()

    def test_request_sign_response_and_encrypt(self):
        """Test SAML with sign_response enabled AND encryption.

        This tests the fix for signature invalidation when encryption is enabled.
        The response must be signed AFTER encryption, not before, because encryption
        replaces the Assertion with EncryptedAssertion which changes the response content.
        """
        self.provider.sign_response = True
        self.provider.sign_assertion = False
        self.provider.encryption_kp = self.cert
        self.provider.save()
        self.source.encryption_kp = self.cert
        self.source.signed_response = True
        self.source.signed_assertion = False  # Only response is signed, not assertion
        self.source.save()
        http_request = self.request_factory.get("/", user=get_anonymous_user())

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        response = response_proc.build_response()

        # Verify the response contains EncryptedAssertion and a signature
        response_xml = fromstring(response)
        self.assertEqual(len(response_xml.xpath("//saml:EncryptedAssertion", namespaces=NS_MAP)), 1)
        self.assertEqual(
            len(response_xml.xpath("//samlp:Response/ds:Signature", namespaces=NS_MAP)), 1
        )

        # Now parse the response (source) - this will verify the signature and decrypt
        http_request.POST = QueryDict(mutable=True)
        http_request.POST["SAMLResponse"] = b64encode(response.encode()).decode()

        response_parser = ResponseProcessor(self.source, http_request)
        response_parser.parse()

    def test_request_sign_assertion_and_encrypt(self):
        """Test SAML with sign_assertion enabled AND encryption.

        The assertion signature should be inside the encrypted content and
        remain valid after decryption.
        """
        self.provider.sign_response = False
        self.provider.sign_assertion = True
        self.provider.encryption_kp = self.cert
        self.provider.save()
        self.source.encryption_kp = self.cert
        self.source.signed_assertion = True
        self.source.save()
        http_request = self.request_factory.get("/", user=get_anonymous_user())

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        response = response_proc.build_response()

        # Verify the response contains EncryptedAssertion
        response_xml = fromstring(response)
        self.assertEqual(len(response_xml.xpath("//saml:EncryptedAssertion", namespaces=NS_MAP)), 1)

        # Now parse the response (source) - this will decrypt and verify assertion signature
        http_request.POST = QueryDict(mutable=True)
        http_request.POST["SAMLResponse"] = b64encode(response.encode()).decode()

        response_parser = ResponseProcessor(self.source, http_request)
        response_parser.parse()

    def test_request_sign_both_and_encrypt(self):
        """Test SAML with both sign_assertion and sign_response enabled AND encryption.

        This is the most complex scenario: assertion is signed, then encrypted,
        then the response is signed. Both signatures should be valid.
        """
        self.provider.sign_response = True
        self.provider.sign_assertion = True
        self.provider.encryption_kp = self.cert
        self.provider.save()
        self.source.encryption_kp = self.cert
        self.source.signed_assertion = True
        self.source.signed_response = True
        self.source.save()
        http_request = self.request_factory.get("/", user=get_anonymous_user())

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        response = response_proc.build_response()

        # Verify the response contains EncryptedAssertion and response signature
        response_xml = fromstring(response)
        self.assertEqual(len(response_xml.xpath("//saml:EncryptedAssertion", namespaces=NS_MAP)), 1)
        self.assertEqual(
            len(response_xml.xpath("//samlp:Response/ds:Signature", namespaces=NS_MAP)), 1
        )

        # Now parse the response (source) - this will verify response signature,
        # decrypt, then verify assertion signature
        http_request.POST = QueryDict(mutable=True)
        http_request.POST["SAMLResponse"] = b64encode(response.encode()).decode()

        response_parser = ResponseProcessor(self.source, http_request)
        response_parser.parse()

    def test_encrypted_assertion_namespace_preservation(self):
        """Test that encrypted assertions include namespace declarations.

        When an assertion is encrypted, the resulting decrypted XML must include
        the necessary namespace declarations (xmlns:saml) since it's now a standalone
        document fragment, no longer inheriting namespaces from the parent Response.
        """
        self.provider.encryption_kp = self.cert
        self.provider.save()
        self.source.encryption_kp = self.cert
        self.source.save()
        http_request = self.request_factory.get("/", user=get_anonymous_user())

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        response = response_proc.build_response()

        # Parse the encrypted response
        response_xml = fromstring(response)
        encrypted_assertion = response_xml.xpath("//saml:EncryptedAssertion", namespaces=NS_MAP)[0]
        encrypted_data = encrypted_assertion.xpath("//xenc:EncryptedData", namespaces=NS_MAP)[0]

        # Decrypt the assertion manually to verify namespace is present
        manager = xmlsec.KeysManager()
        key = xmlsec.Key.from_memory(self.cert.key_data, xmlsec.constants.KeyDataFormatPem, None)
        manager.add_key(key)
        enc_ctx = xmlsec.EncryptionContext(manager)
        decrypted = enc_ctx.decrypt(encrypted_data)

        # The decrypted assertion should have xmlns:saml namespace declaration
        decrypted_str = etree.tostring(decrypted).decode()
        self.assertIn("xmlns:saml", decrypted_str)

        # Also verify full round-trip works (source can parse it)
        http_request.POST = QueryDict(mutable=True)
        http_request.POST["SAMLResponse"] = b64encode(response.encode()).decode()

        response_parser = ResponseProcessor(self.source, http_request)
        response_parser.parse()

    def test_encrypted_response_schema_validation(self):
        """Test that encrypted SAML responses validate against the SAML schema.

        The response with EncryptedAssertion must be valid per saml-schema-protocol-2.0.xsd.
        This ensures we don't have invalid elements like EncryptedData inside Assertion.
        """
        self.provider.encryption_kp = self.cert
        self.provider.save()
        http_request = self.request_factory.get("/", user=get_anonymous_user())

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        response = response_proc.build_response()

        # Validate against SAML schema
        schema = etree.XMLSchema(
            etree.parse("schemas/saml-schema-protocol-2.0.xsd", parser=etree.XMLParser())  # nosec
        )
        self.assertTrue(schema.validate(lxml_from_string(response)))

        # Verify structure: should have EncryptedAssertion, not Assertion with EncryptedData inside
        response_xml = fromstring(response)
        self.assertEqual(len(response_xml.xpath("//saml:EncryptedAssertion", namespaces=NS_MAP)), 1)
        self.assertEqual(len(response_xml.xpath("//saml:Assertion", namespaces=NS_MAP)), 0)

    def test_request_signed(self):
        """Test full SAML Request/Response flow, fully signed"""
        http_request = self.request_factory.get("/", user=get_anonymous_user())

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        response = response_proc.build_response()

        # Now parse the response (source)
        http_request.POST = QueryDict(mutable=True)
        http_request.POST["SAMLResponse"] = b64encode(response.encode()).decode()

        response_parser = ResponseProcessor(self.source, http_request)
        response_parser.parse()

    def test_request_signed_both(self):
        """Test full SAML Request/Response flow, fully signed"""
        self.provider.sign_assertion = True
        self.provider.sign_response = True
        self.provider.save()
        self.source.signed_response = True
        http_request = self.request_factory.get("/", user=get_anonymous_user())

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        response = response_proc.build_response()
        # Ensure both response and assertion ID are in the response twice (once as ID attribute,
        # once as ds:Reference URI)
        self.assertEqual(response.count(response_proc._assertion_id), 2)
        self.assertEqual(response.count(response_proc._response_id), 2)

        schema = etree.XMLSchema(
            etree.parse("schemas/saml-schema-protocol-2.0.xsd", parser=etree.XMLParser())  # nosec
        )
        self.assertTrue(schema.validate(lxml_from_string(response)))

        response_xml = fromstring(response)
        self.assertEqual(
            len(response_xml.xpath("//saml:Assertion/ds:Signature", namespaces=NS_MAP)), 1
        )
        self.assertEqual(
            len(response_xml.xpath("//samlp:Response/ds:Signature", namespaces=NS_MAP)), 1
        )

        # Now parse the response (source)
        http_request.POST = QueryDict(mutable=True)
        http_request.POST["SAMLResponse"] = b64encode(response.encode()).decode()

        response_parser = ResponseProcessor(self.source, http_request)
        response_parser.parse()

    def test_request_id_invalid(self):
        """Test generated AuthNRequest with invalid request ID"""
        http_request = self.request_factory.get("/", user=get_anonymous_user())

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # change the request ID
        http_request.session[SESSION_KEY_REQUEST_ID] = "test"
        http_request.session.save()

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        response = response_proc.build_response()

        # Now parse the response (source)
        http_request.POST = QueryDict(mutable=True)
        http_request.POST["SAMLResponse"] = b64encode(response.encode()).decode()

        response_parser = ResponseProcessor(self.source, http_request)

        with self.assertRaises(MismatchedRequestID):
            response_parser.parse()

    def test_signed_valid_detached(self):
        """Test generated AuthNRequest with valid signature (detached)"""
        http_request = self.request_factory.get("/")

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        params = request_proc.build_auth_n_detached()
        # Now we check the ID and signature
        parsed_request = AuthNRequestParser(self.provider).parse_detached(
            params["SAMLRequest"],
            params["RelayState"],
            params["Signature"],
            params["SigAlg"],
        )
        self.assertEqual(parsed_request.id, request_proc.request_id)
        self.assertEqual(parsed_request.relay_state, "test_state")

    def test_signed_detached_static(self):
        """Test request with detached signature,
        taken from https://www.samltool.com/generic_sso_req.php"""
        static_keypair = CertificateKeyPair.objects.create(
            name="samltool", certificate_data=REDIRECT_CERT
        )
        provider = SAMLProvider(
            name="samltool",
            authorization_flow=create_test_flow(),
            acs_url="https://10.120.20.200/saml-sp/SAML2/POST",
            audience="https://10.120.20.200/saml-sp/SAML2/POST",
            issuer_override="https://10.120.20.200/saml-sp/SAML2/POST",
            signing_kp=static_keypair,
            verification_kp=static_keypair,
        )
        parsed_request = AuthNRequestParser(provider).parse_detached(
            REDIRECT_REQUEST, REDIRECT_RELAY_STATE, REDIRECT_SIGNATURE, REDIRECT_SIG_ALG
        )
        self.assertEqual(parsed_request.id, "_dcf55fcd27a887e60a7ef9ee6fd3adab")
        self.assertEqual(parsed_request.name_id_policy, SAML_NAME_ID_FORMAT_UNSPECIFIED)
        self.assertEqual(parsed_request.relay_state, REDIRECT_RELAY_STATE)

    def test_signed_static(self):
        """Test post request with static request"""
        provider = SAMLProvider(
            name="aws",
            authorization_flow=create_test_flow(),
            acs_url=(
                "https://eu-central-1.signin.aws.amazon.com/platform/"
                "saml/acs/2d737f96-55fb-4035-953e-5e24134eb778"
            ),
            audience="https://10.120.20.200/saml-sp/SAML2/POST",
            issuer_override="https://10.120.20.200/saml-sp/SAML2/POST",
            signing_kp=create_test_cert(),
        )
        parsed_request = AuthNRequestParser(provider).parse(POST_REQUEST)
        self.assertEqual(parsed_request.id, "aws_LDxLGeubpc5lx12gxCgS6uPbix1yd5re")
        self.assertEqual(parsed_request.name_id_policy, SAML_NAME_ID_FORMAT_EMAIL)

    def test_authn_context_class_ref_mapping(self):
        """Test custom authn_context_class_ref"""
        authn_context_class_ref = generate_id()
        mapping = SAMLPropertyMapping.objects.create(
            name=generate_id(), expression=f"""return '{authn_context_class_ref}'"""
        )
        self.provider.authn_context_class_ref_mapping = mapping
        self.provider.save()
        user = create_test_admin_user()
        http_request = self.request_factory.get("/", user=user)

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        response = response_proc.build_response()
        self.assertIn(user.username, response)
        self.assertIn(authn_context_class_ref, response)

    def test_authn_context_class_ref_mapping_invalid(self):
        """Test custom authn_context_class_ref (invalid)"""
        mapping = SAMLPropertyMapping.objects.create(name=generate_id(), expression="q")
        self.provider.authn_context_class_ref_mapping = mapping
        self.provider.save()
        user = create_test_admin_user()
        http_request = self.request_factory.get("/", user=user)

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        response = response_proc.build_response()
        self.assertIn(user.username, response)

        events = Event.objects.filter(
            action=EventAction.CONFIGURATION_ERROR,
        )
        self.assertTrue(events.exists())
        self.assertEqual(
            events.first().context["message"],
            f"Failed to evaluate property-mapping: '{mapping.name}'",
        )

    def test_request_attributes(self):
        """Test full SAML Request/Response flow, fully signed"""
        user = create_test_admin_user()
        http_request = self.request_factory.get("/", user=user)

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        self.assertIn(user.username, response_proc.build_response())

    def test_request_attributes_invalid(self):
        """Test full SAML Request/Response flow, fully signed"""
        user = create_test_admin_user()
        http_request = self.request_factory.get("/", user=user)

        # First create an AuthNRequest
        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()

        # Create invalid PropertyMapping
        mapping = SAMLPropertyMapping.objects.create(
            name=generate_id(), saml_name="test", expression="q"
        )
        self.provider.property_mappings.add(mapping)

        # To get an assertion we need a parsed request (parsed by provider)
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        # Now create a response and convert it to string (provider)
        response_proc = AssertionProcessor(self.provider, http_request, parsed_request)
        self.assertIn(user.username, response_proc.build_response())

        events = Event.objects.filter(
            action=EventAction.CONFIGURATION_ERROR,
        )
        self.assertTrue(events.exists())
        self.assertEqual(
            events.first().context["message"],
            f"Failed to evaluate property-mapping: '{mapping.name}'",
        )

    def test_idp_initiated(self):
        """Test IDP-initiated login"""
        self.provider.default_relay_state = generate_id()
        request = AuthNRequestParser(self.provider).idp_initiated()
        self.assertEqual(request.id, None)
        self.assertEqual(request.relay_state, self.provider.default_relay_state)
        self.assertFalse(request.force_authn)

    def test_idp_initiated_relay_state(self):
        """Test that a given RelayState is used over the default one, unless it is empty"""
        self.provider.default_relay_state = generate_id()
        relay_state = generate_id()
        parser = AuthNRequestParser(self.provider)
        self.assertEqual(parser.idp_initiated(relay_state).relay_state, relay_state)
        self.assertEqual(parser.idp_initiated("").relay_state, self.provider.default_relay_state)

    def _sso_init(self, relay_state: str):
        """Open the IdP-initiated login URL with a RelayState"""
        return self.client.get(
            reverse(
                "authentik_providers_saml:init",
                kwargs={"application_slug": "test-app"},
            ),
            {"RelayState": relay_state},
        )

    def test_idp_initiated_relay_state_post(self):
        """Test that the RelayState from the URL is sent to the SP with the POST binding"""
        self.provider.sp_binding = SAMLBindings.POST
        self.provider.default_relay_state = generate_id()
        self.provider.save()
        self.client.force_login(create_test_admin_user())
        relay_state = generate_id()

        response = self._sso_init(relay_state)

        self.assertTemplateUsed(response, "if/saml_form_post.html")
        self.assertEqual(response.context_data["attrs"]["RelayState"], relay_state)

    def test_idp_initiated_relay_state_redirect(self):
        """Test that the RelayState from the URL is sent to the SP with the Redirect binding"""
        self.provider.sp_binding = SAMLBindings.REDIRECT
        self.provider.default_relay_state = generate_id()
        self.provider.save()
        self.client.force_login(create_test_admin_user())
        relay_state = generate_id()

        response = self._sso_init(relay_state)

        self.assertEqual(response.status_code, 302)
        redirect = urlparse(response["Location"])
        self.assertEqual(
            f"{redirect.scheme}://{redirect.netloc}{redirect.path}", self.provider.acs_url
        )
        self.assertEqual(parse_qs(redirect.query)["RelayState"], [relay_state])

    def test_idp_initiated_relay_state_login(self):
        """Test that the RelayState from the URL is kept when the user has to log in first"""
        self.provider.sp_binding = SAMLBindings.POST
        self.provider.default_relay_state = generate_id()
        self.provider.authentication_flow = create_test_flow()
        self.provider.save()
        FlowStageBinding.objects.create(
            target=self.provider.authentication_flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=0,
        )
        relay_state = generate_id()

        response = self._sso_init(relay_state)

        self.assertEqual(response.status_code, 302)
        self.assertIn(self.provider.authentication_flow.slug, response["Location"])
        next_url = parse_qs(urlparse(response["Location"]).query)["next"][0]
        self.client.force_login(create_test_admin_user())
        response = self.client.get(next_url)
        self.assertTemplateUsed(response, "if/saml_form_post.html")
        self.assertEqual(response.context_data["attrs"]["RelayState"], relay_state)

    def test_force_authn(self):
        """Test that ForceAuthn from the SP is parsed from the AuthNRequest"""
        self.source.force_authn = True
        self.source.save()
        http_request = self.request_factory.get("/")

        request_proc = RequestProcessor(self.source, http_request, "test_state")
        request = request_proc.build_auth_n()
        parsed_request = AuthNRequestParser(self.provider).parse(
            b64encode(request.encode()).decode(), "test_state"
        )
        self.assertTrue(parsed_request.force_authn)

    def _sso_redirect_with_force_authn(self):
        """Send an SP-initiated Redirect binding AuthnRequest with ForceAuthn="true" from a
        logged-in session and return the response."""
        self.source.force_authn = True
        self.source.save()
        self.provider.authentication_flow = create_test_flow()
        self.provider.save()
        for flow in (self.provider.authorization_flow, self.provider.authentication_flow):
            FlowStageBinding.objects.create(
                target=flow,
                stage=DummyStage.objects.create(name=generate_id()),
                order=0,
            )
        http_request = self.request_factory.get("/")
        params = RequestProcessor(self.source, http_request, "test_state").build_auth_n_detached()
        self.client.force_login(create_test_admin_user())
        return self.client.get(
            reverse(
                "authentik_providers_saml:sso-redirect",
                kwargs={"application_slug": "test-app"},
            ),
            params,
        )

    def test_force_authn_honored(self):
        """Test that ForceAuthn triggers re-authentication by default"""
        response = self._sso_redirect_with_force_authn()

        self.assertEqual(response.status_code, 302)
        self.assertIn(self.provider.authentication_flow.slug, response["Location"])
        self.assertIn(SESSION_KEY_LAST_LOGIN_UID, self.client.session)

    def test_force_authn_ignored(self):
        """Test that ForceAuthn is ignored when the provider is configured to do so"""
        self.provider.ignore_force_authn = True
        self.provider.save()
        response = self._sso_redirect_with_force_authn()

        self.assertEqual(response.status_code, 302)
        self.assertIn(self.provider.authorization_flow.slug, response["Location"])
        self.assertNotIn(self.provider.authentication_flow.slug, response["Location"])
        self.assertNotIn(SESSION_KEY_LAST_LOGIN_UID, self.client.session)

    def test_doctype(self):
        """Test that a request with a document type declaration is refused"""
        request = (
            '<?xml version="1.0"?>'
            "<!DOCTYPE samlp:AuthnRequest>"
            '<samlp:AuthnRequest xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
            'ID="_1" Version="2.0" IssueInstant="2026-05-19T01:01:53.461Z" '
            'AssertionConsumerServiceURL="http://testserver/source/saml/provider/acs/"/>'
        )

        with self.assertRaises(CannotHandleAssertion) as ctx:
            AuthNRequestParser(self.provider).parse(b64encode(request.encode()).decode())
        # The user-facing message is generic; the parser's reason only goes to the detail
        self.assertEqual(str(ctx.exception), str(ERROR_CANNOT_DECODE_REQUEST))
        self.assertIn("XML document contains a DOCTYPE declaration", str(ctx.exception.detail))

    def test_invalid_base64(self):
        """Test that a SAMLRequest that is not valid base64 is rejected, not a server error"""
        for parse in (
            lambda: AuthNRequestParser(self.provider).parse("%%%not-base64%%%"),
            lambda: AuthNRequestParser(self.provider).parse_detached("%%%not-base64%%%", None),
        ):
            with self.assertRaises(CannotHandleAssertion) as ctx:
                parse()
            self.assertEqual(str(ctx.exception), str(ERROR_CANNOT_DECODE_REQUEST))
            self.assertIn("base64", str(ctx.exception.detail))

    def test_acs_url_mismatch(self):
        """Test that a mismatched ACS URL is rejected without echoing either URL to the user"""
        # Unsigned request, so the ACS check is reached instead of the signature check
        self.provider.verification_kp = None
        self.provider.save()
        request = (
            '<samlp:AuthnRequest xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
            'ID="_1" Version="2.0" IssueInstant="2026-05-19T01:01:53.461Z" '
            'AssertionConsumerServiceURL="https://evil.example.com/acs"/>'
        )

        with self.assertRaises(CannotHandleAssertion) as ctx:
            AuthNRequestParser(self.provider).parse(b64encode(request.encode()).decode())
        self.assertEqual(str(ctx.exception), str(ERROR_ACS_URL_MISMATCH))
        self.assertNotIn("evil.example.com", str(ctx.exception))
        self.assertIn("https://evil.example.com/acs", ctx.exception.detail)
        self.assertIn(self.provider.acs_url, ctx.exception.detail)

    def test_malformed_unsigned(self):
        """Test that malformed requests to a provider without a verification certificate are
        rejected with a handled error instead of a server error"""
        self.provider.verification_kp = None
        self.provider.save()
        missing_id = (
            '<samlp:AuthnRequest xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
            'Version="2.0" IssueInstant="2026-05-19T01:01:53.461Z" '
            'AssertionConsumerServiceURL="http://testserver/source/saml/provider/acs/"/>'
        )
        parser = AuthNRequestParser(self.provider)
        for payload in ("this is not xml", missing_id):
            with self.subTest(payload=payload, binding="post"):
                with self.assertRaisesMessage(
                    CannotHandleAssertion, str(ERROR_CANNOT_DECODE_REQUEST)
                ):
                    parser.parse(b64encode(payload.encode()).decode())
            with self.subTest(payload=payload, binding="redirect"):
                with self.assertRaisesMessage(
                    CannotHandleAssertion, str(ERROR_CANNOT_DECODE_REQUEST)
                ):
                    parser.parse_detached(deflate_and_base64_encode(payload), None)

        for binding, method in (("post", parser.parse), ("redirect", parser.parse_detached)):
            with self.subTest(payload="not base64", binding=binding):
                with self.assertRaisesMessage(
                    CannotHandleAssertion, str(ERROR_CANNOT_DECODE_REQUEST)
                ):
                    method("%%%not-base64%%%", None)

    def test_redirect_over_size_limit(self):
        """Test that a redirect-binding request that inflates beyond the size limit is refused"""
        request = deflate_and_base64_encode(
            '<samlp:AuthnRequest xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
            'ID="_1" Version="2.0" IssueInstant="2026-05-19T01:01:53.461Z" '
            'AssertionConsumerServiceURL="http://testserver/source/saml/provider/acs/"/>'
            + " " * (32 * 1024 * 1024)
        )

        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        with self.assertRaises(CannotHandleAssertion):
            AuthNRequestParser(self.provider).parse_detached(request, None)
        _, peak = tracemalloc.get_traced_memory()

        self.assertLess(peak, 32 * 1024 * 1024)
