"""Kerberos outpost validation tests"""

from http import HTTPStatus

from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.enterprise.providers.kerberos.models import KerberosProvider
from authentik.lib.generators import generate_id
from authentik.outposts.api.outposts import OutpostSerializer
from authentik.outposts.models import (
    DockerServiceConnection,
    KubernetesServiceConnection,
    Outpost,
    OutpostType,
    default_outpost_config,
)
from authentik.providers.radius.models import RadiusProvider


class TestKerberosOutposts(APITestCase):
    """Kerberos outpost validation tests"""

    def setUp(self):
        self.client.force_login(create_test_admin_user())
        self.realm = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")

    def serializer(self, outpost_type: str, providers: list[int]) -> OutpostSerializer:
        return OutpostSerializer(
            data={
                "name": generate_id(),
                "type": outpost_type,
                "config": default_outpost_config(),
                "providers": providers,
            }
        )

    def test_outpost_validation(self):
        """Kerberos outposts take exactly one Kerberos provider, and nothing else"""
        other_realm = KerberosProvider.objects.create(name=generate_id(), realm="OTHER.COM")
        radius = RadiusProvider.objects.create(
            name=generate_id(), authorization_flow=create_test_flow()
        )
        valid = self.serializer(OutpostType.KERBEROS, [self.realm.pk])
        self.assertTrue(valid.is_valid(), valid.errors)
        for outpost_type, providers in [
            (OutpostType.KERBEROS, [radius.pk]),
            (OutpostType.RADIUS, [self.realm.pk]),
            (OutpostType.PROXY, [self.realm.pk]),
            (OutpostType.KERBEROS, [self.realm.pk, other_realm.pk]),
        ]:
            with self.subTest(type=outpost_type, providers=providers):
                invalid = self.serializer(outpost_type, providers)
                self.assertFalse(invalid.is_valid())
                self.assertIn("providers", invalid.errors)

    def test_second_realm_patch(self):
        """Adding a second realm to an existing Kerberos outpost is rejected"""
        other_realm = KerberosProvider.objects.create(name=generate_id(), realm="OTHER.COM")
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        outpost.providers.add(self.realm)
        response = self.client.patch(
            reverse("authentik_api:outpost-detail", kwargs={"pk": outpost.pk}),
            {"providers": [self.realm.pk, other_realm.pk]},
        )
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("providers", response.json())

    def test_realm_on_one_outpost_only(self):
        """A realm already served by one Kerberos outpost can't be added to another: each KDC
        would have its own principal database and master key"""
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        outpost.providers.add(self.realm)

        second = self.serializer(OutpostType.KERBEROS, [self.realm.pk])
        self.assertFalse(second.is_valid())
        self.assertIn("providers", second.errors)

        other = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        response = self.client.patch(
            reverse("authentik_api:outpost-detail", kwargs={"pk": other.pk}),
            {"providers": [self.realm.pk]},
        )
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("providers", response.json())
        self.assertFalse(other.providers.exists())

    def test_realm_outpost_resaved(self):
        """The outpost that already serves the realm can be saved with it again"""
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        outpost.providers.add(self.realm)
        response = self.client.patch(
            reverse("authentik_api:outpost-detail", kwargs={"pk": outpost.pk}),
            {"providers": [self.realm.pk], "name": generate_id()},
        )
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)

    def test_type_change_to_kerberos_checks_providers(self):
        """Changing an outpost's type to Kerberos checks its existing providers"""
        radius = RadiusProvider.objects.create(
            name=generate_id(), authorization_flow=create_test_flow()
        )
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.RADIUS)
        outpost.providers.add(radius)
        response = self.client.patch(
            reverse("authentik_api:outpost-detail", kwargs={"pk": outpost.pk}),
            {"type": OutpostType.KERBEROS},
        )
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("providers", response.json())

    def test_type_change_from_kerberos_checks_providers(self):
        """Changing a Kerberos outpost's type away from Kerberos checks its existing providers"""
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        outpost.providers.add(self.realm)
        url = reverse("authentik_api:outpost-detail", kwargs={"pk": outpost.pk})
        response = self.client.patch(url, {"type": OutpostType.PROXY})
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("providers", response.json())
        outpost.refresh_from_db()
        self.assertEqual(outpost.type, OutpostType.KERBEROS)

    def test_namespace_change_rejected(self):
        """A Kerberos outpost with a persistent volume can't change namespace: the volume
        would stay in the old namespace while the deployment came up against an empty one"""
        connections = [
            DockerServiceConnection.objects.create(name=generate_id(), url="unix://"),
            KubernetesServiceConnection.objects.create(name=generate_id(), kubeconfig={}),
        ]
        for connection in connections:
            outpost = Outpost.objects.create(
                name=generate_id(), type=OutpostType.KERBEROS, service_connection=connection
            )
            old_namespace = outpost.config.kubernetes_namespace
            self.assertNotEqual(old_namespace, "other-namespace")
            config = default_outpost_config()
            config["kubernetes_namespace"] = "other-namespace"
            with self.subTest(connection=connection.name):
                response = self.client.patch(
                    reverse("authentik_api:outpost-detail", kwargs={"pk": outpost.pk}),
                    {"config": config},
                )
                self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
                self.assertIn("config", response.json())
                outpost.refresh_from_db()
                self.assertEqual(outpost.config.kubernetes_namespace, old_namespace)

    def test_namespace_change_unchanged_ok(self):
        """Sending the outpost's current namespace back is fine"""
        connection = DockerServiceConnection.objects.create(name=generate_id(), url="unix://")
        outpost = Outpost.objects.create(
            name=generate_id(), type=OutpostType.KERBEROS, service_connection=connection
        )
        response = self.client.patch(
            reverse("authentik_api:outpost-detail", kwargs={"pk": outpost.pk}),
            {"config": default_outpost_config()},
        )
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
