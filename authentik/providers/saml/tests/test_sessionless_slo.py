"""Synthetic Redirect messages and independent browser sessions."""

import pickle  # nosec
from base64 import b64decode, b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
from threading import Barrier
from unittest.mock import patch
from urllib.parse import parse_qs, quote, unquote_to_bytes, urlencode, urlsplit

import xmlsec
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
from defusedxml import ElementTree
from django.db import connections
from django.http import HttpResponseRedirect
from django.test import Client, TestCase, TransactionTestCase
from django.utils.timezone import now

from authentik.common.saml.constants import RSA_SHA1, RSA_SHA256, SAML_NAME_ID_FORMAT_PERSISTENT
from authentik.core.models import Application, AuthenticatedSession, Session
from authentik.core.tests.utils import create_test_cert, create_test_flow, create_test_user
from authentik.events.models import Event, EventAction
from authentik.flows.models import FlowDesignation, FlowStageBinding
from authentik.lib.generators import generate_id
from authentik.policies.models import PolicyBinding
from authentik.providers.oauth2.models import OAuth2Provider, OAuth2SessionLogin
from authentik.providers.saml.api.providers import SAMLProviderSerializer
from authentik.providers.saml.models import SAMLLogoutReceipt, SAMLProvider, SAMLSession
from authentik.providers.saml.processors.authn_request_parser import AuthNRequestParser
from authentik.providers.saml.utils.encoding import (
    decode_base64_and_inflate,
    deflate_and_base64_encode,
)
from authentik.stages.dummy.models import DummyStage
from authentik.stages.user_logout.models import UserLogoutStage

PATH = "/application/saml/test-slo/"
DEST = "https://testserver" + PATH
FORMAT = SAML_NAME_ID_FORMAT_PERSISTENT


class LogoutFixtures:
    @classmethod
    def setUpTestData(cls):
        cls.signer = create_test_cert()
        cls.other = create_test_cert()
        cls.user = create_test_user()
        flow = create_test_flow(FlowDesignation.INVALIDATION)
        FlowStageBinding.objects.create(
            target=flow, stage=UserLogoutStage.objects.create(name="logout"), order=0
        )
        cls.provider = SAMLProvider.objects.create(
            name="test-slo",
            audience="urn:test:sp",
            acs_url="https://sp.example/acs",
            authorization_flow=create_test_flow(),
            invalidation_flow=flow,
            allow_sessionless_slo=True,
            sp_issuer="urn:test:sp",
        )
        cls.provider.slo_verification_certificates.set([cls.other, cls.signer])
        Application.objects.create(name="SLO", slug="test-slo", provider=cls.provider)

    def assert_status(self, result, *, partial):
        self.assertEqual(result.status_code, 302)
        params = parse_qs(urlsplit(result.url).query)
        self.assert_codes(decode_base64_and_inflate(params["SAMLResponse"][0]), partial=partial)

    def assert_codes(self, xml, *, partial):
        root = ElementTree.fromstring(xml)
        top = root.find("{*}Status/{*}StatusCode")
        prefix = "urn:oasis:names:tc:SAML:2.0:status:"
        self.assertEqual(top.get("Value"), prefix + "Success")
        self.assertEqual(
            [child.get("Value") for child in top], [prefix + "PartialLogout"] if partial else []
        )

    def login_session(self, index, user):
        expires = now() + timedelta(hours=1)
        session = Session.objects.create(
            session_key=generate_id(),
            expires=expires,
            last_ip="127.0.0.1",
            session_data=pickle.dumps({}),
        )
        auth = AuthenticatedSession.objects.create(session=session, user=user)
        return SAMLSession.objects.create(
            provider=self.provider,
            user=user,
            session=auth,
            name_id="subject",
            name_id_format=FORMAT,
            session_index=index,
            expires=expires,
        )

    def setUp(self):
        super().setUp()
        self.first = self.login_session("alpha", self.user)
        self.second = self.login_session("beta", self.user)
        self.third = self.login_session("gamma", create_test_user())

    def url(  # noqa: PLR0913
        self,
        *,
        index="alpha",
        subject="subject",
        issuer="urn:test:sp",
        dest=DEST,
        age=0,
        extra="",
        key=None,
        path=PATH,
        alg=RSA_SHA256,
    ):
        issued = (now() - timedelta(seconds=age)).isoformat()
        xml = (
            f'<p:LogoutRequest xmlns:p="urn:oasis:names:tc:SAML:2.0:protocol" '
            f'xmlns:a="urn:oasis:names:tc:SAML:2.0:assertion" Version="2.0" '
            f'ID="_unique" IssueInstant="{issued}" Destination="{dest}">'
            f'<a:Issuer>{issuer}</a:Issuer><a:NameID Format="{FORMAT}">{subject}</a:NameID>'
            f"<p:SessionIndex>{index}</p:SessionIndex>{extra}</p:LogoutRequest>"
        )
        signed = urlencode(
            {
                "SAMLRequest": deflate_and_base64_encode(xml),
                "RelayState": "opaque state",
                "SigAlg": alg,
            },
            quote_via=quote,
        )
        if alg == RSA_SHA1:
            ctx = xmlsec.SignatureContext()
            ctx.key = xmlsec.Key.from_memory(
                self.signer.key_data, xmlsec.constants.KeyDataFormatPem, None
            )
            try:
                sig = ctx.sign_binary(signed.encode(), xmlsec.constants.TransformRsaSha1)
            except xmlsec.Error:
                self.skipTest("Runtime prohibits producing an RSA-SHA1 test signature")
        else:
            sig = (key or self.signer).private_key.sign(
                signed.encode(), PKCS1v15(), hashes.SHA256()
            )
        return path + "?" + signed + "&Signature=" + quote(b64encode(sig), safe="")


class TestSessionlessSLO(LogoutFixtures, TestCase):
    def reject(self, url):
        self.assertEqual(self.client.get(url, secure=True).status_code, 400)
        self.assertEqual(SAMLSession.objects.filter(provider=self.provider).count(), 3)
        self.assertFalse(SAMLLogoutReceipt.objects.exists())

    def test_only_target_revoked(self):
        url = self.url()
        self.assertEqual(self.client.get(url, secure=True).status_code, 204)
        self.assertFalse(Session.objects.filter(pk=self.first.session_id).exists())
        self.assertFalse(AuthenticatedSession.objects.filter(pk=self.first.session_id).exists())
        self.assertTrue(Event.objects.filter(action=EventAction.LOGOUT).exists())
        self.assertEqual(self.client.get(url, secure=True).status_code, 400)
        # A new signature with the same ID must not target a second login.
        self.assertEqual(self.client.get(self.url(index="beta"), secure=True).status_code, 400)
        for link in (self.second, self.third):
            self.assertTrue(Session.objects.filter(pk=link.session_id).exists())
            self.assertTrue(SAMLSession.objects.filter(pk=link.pk).exists())

    def test_invalid_signature(self):
        self.reject(self.url(key=create_test_cert()))
        self.reject(self.url().replace("opaque%20state", "different"))
        self.reject(self.url() + "&Signature=duplicate")

    def test_unsigned_keeps_standard_behaviour(self):
        result = self.client.get(self.url().split("&Signature=")[0], secure=True)
        self.assertNotEqual(result.status_code, 204)
        self.assertEqual(SAMLSession.objects.filter(provider=self.provider).count(), 3)

    def test_wrong_scope(self):
        for kwargs in (
            dict(index="unknown"),
            dict(subject="other"),
            dict(issuer="urn:other"),
            dict(dest="https://different.example/"),
            dict(age=400),
            dict(age=-120),
            dict(extra="<p:SessionIndex>beta</p:SessionIndex>"),
            dict(alg="unknown"),
        ):
            with self.subTest(kwargs=kwargs):
                self.reject(self.url(**kwargs))

    def test_two_logged_in_browsers(self):
        browsers = [Client(), Client()]
        indexes = []
        for browser in browsers:
            browser.force_login(self.user)
            self.assertEqual(browser.session["authenticatedsession"].user_id, self.user.pk)
            session_key = browser.session.session_key
            target = AuthenticatedSession.objects.get(pk=session_key)
            index = sha256(session_key.encode("ascii")).hexdigest()
            indexes.append(index)
            SAMLSession.objects.create(
                provider=self.provider,
                user=self.user,
                session=target,
                name_id="subject",
                name_id_format=FORMAT,
                session_index=index,
                expires=now() + timedelta(hours=1),
            )
        self.assertNotEqual(*indexes)
        response = self.client.get(self.url(index=indexes[0]), secure=True)
        self.assertEqual(response.status_code, 204)
        self.assertIsNone(browsers[0].session.get("authenticatedsession"))
        self.assertEqual(browsers[1].session["authenticatedsession"].user_id, self.user.pk)

    def test_inconsistent_user(self):
        self.first.user = self.third.user
        self.first.save()
        self.reject(self.url())

    def test_interactive_stage_rejected(self):
        FlowStageBinding.objects.create(
            target=self.provider.invalidation_flow,
            stage=DummyStage.objects.create(name="interactive"),
            order=1,
        )
        self.reject(self.url())

    def test_multiple_logout_stages(self):
        FlowStageBinding.objects.create(
            target=self.provider.invalidation_flow,
            stage=UserLogoutStage.objects.create(name="extra"),
            order=1,
        )
        self.assertEqual(self.client.get(self.url(), secure=True).status_code, 204)

    def test_redirect_endpoint_and_rotation(self):
        path = PATH + "slo/binding/redirect/"
        dest = "https://testserver" + path
        self.provider.slo_verification_certificates.set([self.other])
        self.reject(self.url(path=path, dest=dest))
        response = self.client.get(self.url(path=path, dest=dest, key=self.other), secure=True)
        self.assertEqual(response.status_code, 204)

    def test_destination_must_match_endpoint(self):
        self.reject(self.url(path=PATH + "slo/binding/redirect/"))

    def test_post_binding_unaffected(self):
        with patch("authentik.providers.saml.views.sp_slo.sessionless_logout") as sessionless:
            self.client.post(PATH + "slo/binding/post/", {"SAMLRequest": "invalid"}, secure=True)
            self.client.get(PATH, {"SAMLRequest": "unsigned"}, secure=True)
        sessionless.assert_not_called()

    def test_flow_policy_allows_target_user(self):
        PolicyBinding.objects.create(
            target=self.provider.invalidation_flow, user=self.user, order=0
        )
        self.assertEqual(self.client.get(self.url(), secure=True).status_code, 204)

    def test_default_off(self):
        self.assertFalse(SAMLProvider().allow_sessionless_slo)
        self.provider.allow_sessionless_slo = False
        self.provider.save()
        with patch(
            "authentik.policies.views.PolicyAccessView.handle_no_permission",
            return_value=HttpResponseRedirect("/login/"),
        ) as original:
            self.assertRedirects(
                self.client.get(self.url(), secure=True), "/login/", fetch_redirect_response=False
            )
            original.assert_called_once()
        self.assertTrue(Session.objects.filter(pk=self.first.session_id).exists())

    def test_unsigned_sso_unaffected(self):
        payload = b64encode(
            b'<p:AuthnRequest xmlns:p="urn:oasis:names:tc:SAML:2.0:protocol" ID="login"/>'
        )
        self.assertEqual(AuthNRequestParser(self.provider).parse(payload.decode()).id, "login")

    def test_flow_policy_denied(self):
        PolicyBinding.objects.create(
            target=self.provider.invalidation_flow, user=self.third.user, order=0
        )
        self.reject(self.url())

    def test_stage_policy_denied(self):
        stage = FlowStageBinding.objects.get(target=self.provider.invalidation_flow)
        stage.re_evaluate_policies = True
        stage.evaluate_on_plan = False
        stage.save()
        PolicyBinding.objects.create(target=stage, user=self.third.user, order=0)
        self.reject(self.url())

    def test_no_trust(self):
        serializer = SAMLProviderSerializer(
            self.provider, data={"slo_verification_certificates": []}, partial=True
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn("slo_verification_certificates", serializer.errors)
        self.provider.slo_verification_certificates.clear()
        self.reject(self.url())

    def test_signed_wire_response_with_no_other_participants(self):
        self.provider.signing_kp = self.signer
        self.provider.sign_logout_response = True
        self.provider.sls_url = "https://sp.example/logout?tenant=one"
        self.provider.save()
        result = self.client.get(self.url(), secure=True)
        self.assertEqual(result.status_code, 302)
        # Verify the literal Location bytes, without parsing and re-encoding them.
        query = urlsplit(result["Location"]).query
        self.assertTrue(query.startswith("tenant=one&SAMLResponse="))
        signed, signature = query.removeprefix("tenant=one&").rsplit("&Signature=", 1)
        self.assertIn("&RelayState=opaque%20state&SigAlg=", signed)
        self.signer.certificate.public_key().verify(
            b64decode(unquote_to_bytes(signature), validate=True),
            signed.encode("ascii"),
            PKCS1v15(),
            hashes.SHA256(),
        )
        self.assert_status(result, partial=False)

    def test_unreachable_participant(self):
        self.provider.sls_url = "https://sp.example/logout"
        self.provider.save()
        other = SAMLProvider.objects.create(
            name="no-url",
            authorization_flow=create_test_flow(),
            acs_url="https://missing.example/acs",
        )
        SAMLSession.objects.create(
            provider=other,
            user=self.user,
            session=self.first.session,
            session_index="alpha",
            name_id="subject",
            name_id_format=FORMAT,
            expires=now() + timedelta(hours=1),
        )
        self.assert_status(self.client.get(self.url(), secure=True), partial=True)

    def test_oidc_only_unconfirmed(self):
        self.provider.sls_url = "https://sp.example/logout"
        self.provider.save()
        oidc = OAuth2Provider.objects.create(
            name="oidc",
            authorization_flow=create_test_flow(),
            logout_method="backchannel",
            logout_uri="https://oidc.example/logout",
        )
        OAuth2SessionLogin.objects.create(
            provider=oidc, session=self.first.session, iss="https://testserver", sub="subject"
        )
        self.assert_status(self.client.get(self.url(), secure=True), partial=True)

    def test_partial_frontchannel(self):
        self.provider.sls_url = "https://sp.example/logout"
        self.provider.save()
        downstream = SAMLProvider.objects.create(
            name="browser",
            acs_url="https://browser.example/acs",
            authorization_flow=create_test_flow(),
            sls_url="https://browser.example/logout",
        )
        SAMLSession.objects.create(
            provider=downstream,
            user=self.user,
            session=self.first.session,
            name_id="subject",
            name_id_format=FORMAT,
            session_index="alpha",
            expires=now() + timedelta(hours=1),
        )
        result = self.client.get(self.url(), secure=True)
        self.assertEqual(result.status_code, 302)
        params = parse_qs(urlsplit(result.url).query)
        xml = decode_base64_and_inflate(params["SAMLResponse"][0])
        self.assert_status(result, partial=True)
        self.assertIn('InResponseTo="_unique"', xml)
        self.assertEqual(params["RelayState"], ["opaque state"])

    def test_no_reciprocal_logout(self):
        self.provider.sls_url = "https://sp.example/logout"
        self.provider.sls_binding = "post"
        self.provider.logout_method = "backchannel"
        self.provider.save()
        downstream = SAMLProvider.objects.create(
            name="downstream",
            acs_url="https://other.example/acs",
            authorization_flow=create_test_flow(),
            sls_url="https://other.example/logout",
            sls_binding="post",
            logout_method="backchannel",
        )
        SAMLSession.objects.create(
            provider=downstream,
            user=self.user,
            session=self.first.session,
            name_id="subject",
            name_id_format=FORMAT,
            session_index="alpha",
            expires=now() + timedelta(hours=1),
        )
        with patch("authentik.providers.saml.signals.send_saml_logout_request.send") as send:
            result = self.client.get(self.url(), secure=True)
            self.assertContains(result, "SAMLResponse")
            encoded = result.content.split(b'name="SAMLResponse" value="')[1].split(b'"')[0]
            self.assert_codes(b64decode(encoded), partial=True)
            send.assert_called_once()
            self.assertEqual(send.call_args.kwargs["provider_pk"], downstream.pk)

    def test_other_browser_cookie(self):
        self.client.force_login(self.third.user)
        before = self.client.session.session_key
        self.assertEqual(self.client.get(self.url(), secure=True).status_code, 204)
        self.assertTrue(Session.objects.filter(pk=before).exists())
        self.assertFalse(Session.objects.filter(pk=self.first.session_id).exists())

    def test_expired_login(self):
        Session.objects.filter(pk=self.first.session_id).update(
            expires=now() - timedelta(seconds=1)
        )
        self.reject(self.url())

    def test_missing_association(self):
        self.first.delete()
        self.assertEqual(self.client.get(self.url(), secure=True).status_code, 400)
        self.assertTrue(AuthenticatedSession.objects.filter(pk=self.first.session_id).exists())

    def test_cross_provider(self):
        other = SAMLProvider.objects.create(
            name="unrelated",
            authorization_flow=create_test_flow(),
            acs_url="https://elsewhere.example/acs",
        )
        self.first.provider = other
        self.first.save()
        self.assertEqual(self.client.get(self.url(), secure=True).status_code, 400)
        self.assertTrue(AuthenticatedSession.objects.filter(pk=self.first.session_id).exists())

    def test_sha1_disabled_by_default(self):
        self.assertFalse(self.provider.slo_allow_rsa_sha1)
        url = self.url(alg=RSA_SHA1)
        self.reject(url)
        self.provider.slo_allow_rsa_sha1 = True
        self.provider.save()
        self.assertEqual(self.client.get(url, secure=True).status_code, 204)

    def test_provider_configuration(self):
        serializer = SAMLProviderSerializer(
            self.provider,
            data={
                "slo_verification_certificates": [str(self.other.pk), str(self.signer.pk)],
                "allow_sessionless_slo": True,
            },
            partial=True,
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        self.assertEqual(self.provider.slo_verification_certificates.count(), 2)
        self.assertIsNone(self.provider.verification_kp)


class TestConcurrentLogout(LogoutFixtures, TransactionTestCase):
    def setUp(self):
        self.setUpTestData()
        super().setUp()

    def test_replay_on_two_connections(self):
        barrier = Barrier(2, timeout=15)
        url = self.url()

        def deliver():
            try:
                barrier.wait()
                return Client().get(url, secure=True).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(deliver) for _ in range(2)]
            self.assertCountEqual([result.result(timeout=30) for result in results], [204, 400])
        self.assertEqual(SAMLLogoutReceipt.objects.count(), 1)
        self.assertFalse(AuthenticatedSession.objects.filter(pk=self.first.session_id).exists())
        self.assertTrue(AuthenticatedSession.objects.filter(pk=self.second.session_id).exists())
