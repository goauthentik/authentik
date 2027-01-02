"""proxy provider tests"""

from json import loads
from unittest.mock import MagicMock, patch

from django.apps import apps
from django.db.models.signals import post_save
from django.test import TestCase
from django.urls import reverse
from kubernetes.client import (
    ApiClient,
    NetworkingV1Api,
    V1Ingress,
    V1IngressSpec,
    V1IngressTLS,
    V1ObjectMeta,
)
from rest_framework.test import APITestCase

from authentik.core.models import Application
from authentik.core.tests.utils import create_test_admin_user, create_test_cert, create_test_flow
from authentik.lib.generators import generate_id
from authentik.outposts.controllers.kubernetes import KubernetesController
from authentik.outposts.models import KubernetesServiceConnection, Outpost, OutpostType
from authentik.providers.oauth2.models import ClientType, OAuth2Provider, ScopeMapping
from authentik.providers.proxy.controllers.k8s.ingress import IngressReconciler
from authentik.providers.proxy.models import ProxyMode, ProxyProvider


class ProxyProviderTests(APITestCase):
    """proxy provider tests"""

    def setUp(self) -> None:
        self.user = create_test_admin_user()
        self.client.force_login(self.user)

    def test_basic_auth(self):
        """Test basic_auth_enabled"""
        response = self.client.post(
            reverse("authentik_api:proxyprovider-list"),
            {
                "name": generate_id(),
                "mode": ProxyMode.PROXY,
                "authorization_flow": create_test_flow().pk.hex,
                "invalidation_flow": create_test_flow().pk.hex,
                "external_host": "http://localhost",
                "internal_host": "http://localhost",
                "basic_auth_enabled": True,
                "basic_auth_user_attribute": generate_id(),
                "basic_auth_password_attribute": generate_id(),
            },
        )
        self.assertEqual(response.status_code, 201)

    def test_basic_auth_invalid(self):
        """Test basic_auth_enabled"""
        response = self.client.post(
            reverse("authentik_api:proxyprovider-list"),
            {
                "name": generate_id(),
                "mode": ProxyMode.PROXY,
                "authorization_flow": create_test_flow().pk.hex,
                "invalidation_flow": create_test_flow().pk.hex,
                "external_host": "http://localhost",
                "internal_host": "http://localhost",
                "basic_auth_enabled": True,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content.decode(),
            {
                "basic_auth_enabled": [
                    "User and password attributes must be set when basic auth is enabled."
                ]
            },
        )

    def test_validate(self):
        """Test validate"""
        response = self.client.post(
            reverse("authentik_api:proxyprovider-list"),
            {
                "name": generate_id(),
                "mode": ProxyMode.PROXY,
                "authorization_flow": create_test_flow().pk.hex,
                "invalidation_flow": create_test_flow().pk.hex,
                "external_host": "http://localhost",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content.decode(),
            {"internal_host": ["Internal host cannot be empty when forward auth is disabled."]},
        )

    def test_create_defaults(self):
        """Test create"""
        name = generate_id()
        response = self.client.post(
            reverse("authentik_api:proxyprovider-list"),
            {
                "name": name,
                "mode": ProxyMode.PROXY,
                "authorization_flow": create_test_flow().pk.hex,
                "invalidation_flow": create_test_flow().pk.hex,
                "external_host": "http://localhost",
                "internal_host": "http://localhost",
            },
        )
        self.assertEqual(response.status_code, 201)
        provider: ProxyProvider = ProxyProvider.objects.get(name=name)
        self.assertEqual(provider.client_type, ClientType.CONFIDENTIAL)

    def test_update_defaults(self):
        """Test create"""
        name = generate_id()
        response = self.client.post(
            reverse("authentik_api:proxyprovider-list"),
            {
                "name": name,
                "mode": ProxyMode.PROXY,
                "authorization_flow": create_test_flow().pk.hex,
                "invalidation_flow": create_test_flow().pk.hex,
                "external_host": "http://localhost",
                "internal_host": "http://localhost",
            },
        )
        self.assertEqual(response.status_code, 201)
        provider: ProxyProvider = ProxyProvider.objects.get(name=name)
        self.assertEqual(provider.client_type, ClientType.CONFIDENTIAL)
        provider.client_type = ClientType.PUBLIC
        provider.save()
        response = self.client.put(
            reverse("authentik_api:proxyprovider-detail", kwargs={"pk": provider.pk}),
            {
                "name": name,
                "mode": ProxyMode.PROXY,
                "authorization_flow": create_test_flow().pk.hex,
                "invalidation_flow": create_test_flow().pk.hex,
                "external_host": "http://localhost",
                "internal_host": "http://localhost",
            },
        )
        self.assertEqual(response.status_code, 200)
        provider: ProxyProvider = ProxyProvider.objects.get(name=name)
        self.assertEqual(provider.client_type, ClientType.CONFIDENTIAL)

    def test_sa_fetch(self):
        """Test fetching the outpost config as the service account"""
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.PROXY)
        provider = ProxyProvider.objects.create(name=generate_id())
        Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        outpost.providers.add(provider)

        res = self.client.get(
            reverse("authentik_api:proxyprovideroutpost-list"),
            HTTP_AUTHORIZATION=f"Bearer {outpost.token.key}",
        )
        body = loads(res.content)
        self.assertEqual(body["pagination"]["count"], 1)

    def test_sa_perms_cert(self):
        """Test permissions to access a configured certificate"""
        cert = create_test_cert()
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.PROXY)
        provider = ProxyProvider.objects.create(name=generate_id(), certificate=cert)
        Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        outpost.providers.add(provider)

        res = self.client.get(
            reverse("authentik_api:proxyprovideroutpost-list"),
            HTTP_AUTHORIZATION=f"Bearer {outpost.token.key}",
        )
        body = loads(res.content)
        self.assertEqual(body["pagination"]["count"], 1)
        cert_id = body["results"][0]["certificate"]
        self.assertEqual(cert_id, str(cert.pk))

        res = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-view-certificate",
                kwargs={
                    "pk": cert_id,
                },
            ),
            HTTP_AUTHORIZATION=f"Bearer {outpost.token.key}",
        )
        self.assertEqual(res.status_code, 200)
        # res = self.client.get(
        #     reverse(
        #         "authentik_api:certificatekeypair-view-private-key",
        #         kwargs={
        #             "pk": cert_id,
        #         },
        #     ),
        #     HTTP_AUTHORIZATION=f"Bearer {outpost.token.key}",
        # )
        # self.assertEqual(res.status_code, 200)


class ProxyIngressReconcilerTests(APITestCase):
    """Kubernetes ingress reconciler tests"""

    def setUp(self) -> None:
        self.outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.PROXY)
        self.provider = ProxyProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            invalidation_flow=create_test_flow(),
            external_host="https://app.example.com",
            internal_host="http://localhost",
        )
        self.outpost.providers.add(self.provider)
        config = self.outpost.config
        config.kubernetes_ingress_secret_name = ""
        self.outpost.config = config
        self.controller = KubernetesController(
            self.outpost,
            KubernetesServiceConnection(name=generate_id()),
            # Pass something not-none as client so we don't attempt to connect to K8s
            client=ApiClient(),
        )
        self.reconciler = IngressReconciler(self.controller)

    def test_remove_tls(self):
        """Without a TLS secret name, updating must send an empty tls list, so the API
        server removes the existing TLS block"""
        reference = self.reconciler.get_patched_reference_object()
        self.assertEqual(reference.spec.tls, [])
        # None would be dropped from the patch body and leave the old tls block in place
        self.assertEqual(
            self.controller.client.sanitize_for_serialization(reference)["spec"]["tls"], []
        )

        current = V1Ingress(
            metadata=V1ObjectMeta(name=self.reconciler.name, labels=reference.metadata.labels),
            spec=V1IngressSpec(
                rules=reference.spec.rules,
                tls=[V1IngressTLS(hosts=["app.example.com"], secret_name="authentik-outpost-tls")],
            ),
        )
        # Fully reconciled ingress without tls doesn't need an update
        reconciled = V1Ingress(
            metadata=current.metadata,
            spec=V1IngressSpec(rules=reference.spec.rules, tls=[]),
        )
        reconciled.metadata.annotations = reference.metadata.annotations
        current.metadata.annotations = reference.metadata.annotations

        with (
            patch.object(IngressReconciler, "retrieve", MagicMock(return_value=current)),
            patch.object(NetworkingV1Api, "patch_namespaced_ingress") as patch_ingress,
        ):
            self.reconciler.up()
            patch_ingress.assert_called_once()
            body = patch_ingress.call_args.args[2]
            self.assertEqual(body.spec.tls, [])
        # What the API server returns after applying the patch
        with (
            patch.object(IngressReconciler, "retrieve", MagicMock(return_value=reconciled)),
            patch.object(NetworkingV1Api, "patch_namespaced_ingress") as patch_ingress,
        ):
            self.reconciler.up()
            patch_ingress.assert_not_called()


class ProxySetDefaultsTests(TestCase):
    """proxy_set_defaults reconciler tests"""

    def _create_provider(self) -> ProxyProvider:
        provider = ProxyProvider.objects.create(
            name=generate_id(),
            mode=ProxyMode.PROXY,
            authorization_flow=create_test_flow(),
            invalidation_flow=create_test_flow(),
            external_host="http://localhost",
            internal_host="http://localhost",
        )
        provider.set_oauth_defaults()
        provider.save()
        return provider

    def _reconcile_and_record_saves(self) -> list[int]:
        saves: list[int] = []

        def on_save(instance, **_kwargs):
            saves.append(instance.pk)

        post_save.connect(on_save, sender=ProxyProvider, weak=False)
        try:
            apps.get_app_config("authentik_providers_proxy").proxy_set_defaults()
        finally:
            post_save.disconnect(on_save, sender=ProxyProvider)
        return saves

    def test_proxy_set_defaults_skips_unchanged_providers(self):
        """Steady-state reconciliation must not save every provider on startup."""
        self._create_provider()

        self.assertEqual(self._reconcile_and_record_saves(), [])

    def test_proxy_set_defaults_corrects_drift(self):
        provider = self._create_provider()
        provider.client_type = ClientType.PUBLIC
        provider.save(update_fields=["client_type"])

        saves = self._reconcile_and_record_saves()

        self.assertEqual(saves, [provider.pk])
        provider.refresh_from_db()
        self.assertEqual(provider.client_type, ClientType.CONFIDENTIAL)

    def test_proxy_set_defaults_restores_missing_scope_mappings(self):
        scope_mapping, _ = ScopeMapping.objects.get_or_create(
            managed="goauthentik.io/providers/proxy/scope-proxy",
            defaults={
                "name": generate_id(),
                "scope_name": "ak_proxy",
                "expression": "return {}",
            },
        )
        provider = self._create_provider()
        provider.property_mappings.remove(scope_mapping)

        saves = self._reconcile_and_record_saves()

        self.assertEqual(saves, [provider.pk])
        provider.refresh_from_db()
        self.assertTrue(provider.property_mappings.filter(pk=scope_mapping.pk).exists())

    def test_proxy_set_defaults_restores_redirect_uris(self):
        provider = self._create_provider()
        expected_redirect_uris = list(provider.redirect_uris)
        provider.redirect_uris = []
        provider.save(update_fields=["_redirect_uris"])

        saves = self._reconcile_and_record_saves()

        self.assertEqual(saves, [provider.pk])
        provider.refresh_from_db()
        self.assertEqual(provider.redirect_uris, expected_redirect_uris)


class ProxyProviderSigningKeyTests(APITestCase):
    """Proxy providers must not accept a signing key through the OAuth2 provider API"""

    def setUp(self) -> None:
        self.user = create_test_admin_user()
        self.client.force_login(self.user)

    def test_oauth2_api_rejects_signing_key_for_proxy_provider(self):
        """Setting a signing key on a proxy provider is rejected instead of being cleared later"""
        provider = ProxyProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            invalidation_flow=create_test_flow(),
            external_host="http://localhost",
        )
        cert = create_test_cert()
        response = self.client.patch(
            reverse("authentik_api:oauth2provider-detail", kwargs={"pk": provider.pk}),
            {"signing_key": str(cert.pk)},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("signing_key", loads(response.content))
        provider.refresh_from_db()
        self.assertIsNone(provider.signing_key)

    def test_oauth2_api_allows_signing_key_for_oauth2_provider(self):
        """Regular OAuth2 providers can still be given a signing key"""

        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            invalidation_flow=create_test_flow(),
        )
        cert = create_test_cert()
        response = self.client.patch(
            reverse("authentik_api:oauth2provider-detail", kwargs={"pk": provider.pk}),
            {"signing_key": str(cert.pk)},
        )
        self.assertEqual(response.status_code, 200)
        provider.refresh_from_db()
        self.assertEqual(provider.signing_key, cert)
