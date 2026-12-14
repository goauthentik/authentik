"""proxy provider tests"""

from json import loads
from unittest.mock import MagicMock, patch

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
from authentik.providers.oauth2.models import ClientType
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

    def _current_with_tls(self, reference: V1Ingress) -> V1Ingress:
        """Existing ingress which still has a TLS block"""
        return V1Ingress(
            metadata=V1ObjectMeta(name=self.reconciler.name, labels=reference.metadata.labels),
            spec=V1IngressSpec(
                rules=reference.spec.rules,
                tls=[V1IngressTLS(hosts=["app.example.com"], secret_name="authentik-outpost-tls")],
            ),
        )

    def test_remove_tls(self):
        """Without a TLS secret name, updating must send an empty tls list, so the API
        server removes the existing TLS block"""
        reference = self.reconciler.get_patched_reference_object()
        self.assertEqual(reference.spec.tls, [])
        # None would be dropped from the patch body and leave the old tls block in place
        self.assertEqual(
            self.controller.client.sanitize_for_serialization(reference)["spec"]["tls"], []
        )

        current = self._current_with_tls(reference)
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
