"""Test outpost service connection API"""

from http import HTTPStatus

from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.blueprints.tests import reconcile_app
from authentik.core.models import PropertyMapping
from authentik.core.tests.utils import (
    create_test_admin_user,
    create_test_flow,
    create_test_user,
)
from authentik.lib.config import CONFIG
from authentik.lib.generators import generate_id
from authentik.outposts.api.outposts import OutpostSerializer
from authentik.outposts.apps import MANAGED_OUTPOST
from authentik.outposts.models import (
    DockerServiceConnection,
    Outpost,
    OutpostType,
    default_outpost_config,
)
from authentik.providers.ldap.models import LDAPProvider
from authentik.providers.proxy.models import ProxyProvider
from authentik.providers.radius.models import RadiusProvider


class TestOutpostServiceConnectionsAPI(APITestCase):
    """Test outpost service connection API"""

    def setUp(self) -> None:
        super().setUp()
        self.mapping = PropertyMapping.objects.create(
            name=generate_id(), expression="""return {'foo': 'bar'}"""
        )
        self.user = create_test_admin_user()
        self.client.force_login(self.user)

    @reconcile_app("authentik_outposts")
    def test_managed_name_change(self):
        """Test name change for embedded outpost"""
        embedded_outpost = Outpost.objects.filter(managed=MANAGED_OUTPOST).first()
        self.assertIsNotNone(embedded_outpost)
        response = self.client.patch(
            reverse("authentik_api:outpost-detail", kwargs={"pk": embedded_outpost.pk}),
            {"name": "foo"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content, {"name": ["Embedded outpost's name cannot be changed"]}
        )

    @reconcile_app("authentik_outposts")
    def test_managed_without_managed(self):
        """Test name change for embedded outpost"""
        embedded_outpost = Outpost.objects.filter(managed=MANAGED_OUTPOST).first()
        self.assertIsNotNone(embedded_outpost)
        embedded_outpost.managed = ""
        embedded_outpost.save()
        response = self.client.patch(
            reverse("authentik_api:outpost-detail", kwargs={"pk": embedded_outpost.pk}),
            {"name": "foo"},
        )
        self.assertEqual(response.status_code, 200)
        embedded_outpost.refresh_from_db()
        self.assertEqual(embedded_outpost.managed, MANAGED_OUTPOST)

    def test_outpost_validation(self):
        """Test Outpost validation"""
        valid = OutpostSerializer(
            data={
                "name": generate_id(),
                "type": OutpostType.PROXY,
                "config": default_outpost_config(),
                "providers": [
                    ProxyProvider.objects.create(
                        name=generate_id(), authorization_flow=create_test_flow()
                    ).pk
                ],
            }
        )
        self.assertTrue(valid.is_valid())
        invalid = OutpostSerializer(
            data={
                "name": generate_id(),
                "type": OutpostType.PROXY,
                "config": default_outpost_config(),
                "providers": [
                    LDAPProvider.objects.create(
                        name=generate_id(), authorization_flow=create_test_flow()
                    ).pk
                ],
            }
        )
        self.assertFalse(invalid.is_valid())
        self.assertIn("providers", invalid.errors)

    def test_patch_providers_checks_existing_type(self):
        """A PATCH without a type checks the providers against the outpost's current type"""
        proxy = ProxyProvider.objects.create(
            name=generate_id(),
            internal_host="http://localhost",
            external_host="http://localhost",
            authorization_flow=create_test_flow(),
        )
        radius = RadiusProvider.objects.create(
            name=generate_id(), authorization_flow=create_test_flow()
        )
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.RADIUS)
        outpost.providers.add(radius)
        response = self.client.patch(
            reverse("authentik_api:outpost-detail", kwargs={"pk": outpost.pk}),
            {"providers": [proxy.pk]},
        )
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("providers", response.json())
        self.assertEqual(list(outpost.providers.all()), [radius.provider_ptr])

    def test_patch_type_checks_existing_providers(self):
        """A PATCH that only changes the type checks the providers the outpost already has"""
        radius = RadiusProvider.objects.create(
            name=generate_id(), authorization_flow=create_test_flow()
        )
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.RADIUS)
        outpost.providers.add(radius)
        url = reverse("authentik_api:outpost-detail", kwargs={"pk": outpost.pk})
        response = self.client.patch(url, {"type": OutpostType.LDAP})
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("providers", response.json())
        outpost.refresh_from_db()
        self.assertEqual(outpost.type, OutpostType.RADIUS)
        # The same type is fine
        response = self.client.patch(url, {"type": OutpostType.RADIUS})
        self.assertEqual(response.status_code, HTTPStatus.OK)

    def test_patch_type_only_without_providers(self):
        """A PATCH that only changes the type doesn't require the outpost to have providers"""
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.PROXY)
        url = reverse("authentik_api:outpost-detail", kwargs={"pk": outpost.pk})
        response = self.client.patch(url, {"type": OutpostType.LDAP})
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
        outpost.refresh_from_db()
        self.assertEqual(outpost.type, OutpostType.LDAP)

    def test_patch_empty_providers_rejected(self):
        """An empty provider list in the request is still rejected"""
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.PROXY)
        outpost.providers.add(
            ProxyProvider.objects.create(name=generate_id(), authorization_flow=create_test_flow())
        )
        response = self.client.patch(
            reverse("authentik_api:outpost-detail", kwargs={"pk": outpost.pk}),
            {"providers": []},
        )
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("providers", response.json())
        self.assertEqual(outpost.providers.count(), 1)

    def test_namespace_change_allowed_without_volume(self):
        """Outposts without a persistent volume can still change namespace"""
        connection = DockerServiceConnection.objects.create(name=generate_id(), url="unix://")
        outpost = Outpost.objects.create(
            name=generate_id(), type=OutpostType.PROXY, service_connection=connection
        )
        config = default_outpost_config()
        self.assertNotEqual(config["kubernetes_namespace"], "other-namespace")
        config["kubernetes_namespace"] = "other-namespace"
        response = self.client.patch(
            reverse("authentik_api:outpost-detail", kwargs={"pk": outpost.pk}),
            {"config": config},
        )
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
        outpost.refresh_from_db()
        self.assertEqual(outpost.config.kubernetes_namespace, "other-namespace")

    def test_types(self):
        """Test OutpostServiceConnections's types endpoint"""
        response = self.client.get(
            reverse("authentik_api:outpostserviceconnection-types"),
        )
        self.assertEqual(response.status_code, 200)

    def test_outpost_config(self):
        """Test Outpost's config field"""
        provider = ProxyProvider.objects.create(
            name=generate_id(), authorization_flow=create_test_flow()
        )
        invalid = OutpostSerializer(
            data={"name": generate_id(), "providers": [provider.pk], "config": ""}
        )
        self.assertFalse(invalid.is_valid())
        self.assertIn("config", invalid.errors)
        valid = OutpostSerializer(
            data={
                "name": generate_id(),
                "providers": [provider.pk],
                "config": default_outpost_config(generate_id()),
                "type": OutpostType.PROXY,
            }
        )
        self.assertTrue(valid.is_valid())

    def test_rebuild_permissions(self):
        """Test rebuilding the outpost service account's permissions"""
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.PROXY)
        outpost.providers.add(
            ProxyProvider.objects.create(name=generate_id(), authorization_flow=create_test_flow())
        )
        sa = outpost.user
        sa.assign_perms_to_managed_role("authentik_core.view_user", sa)
        rows = set(sa.get_all_obj_perms_on_managed_role().values_list("pk", flat=True))
        response = self.client.post(
            reverse("authentik_api:outpost-rebuild-permissions", kwargs={"pk": outpost.pk}),
        )
        self.assertEqual(response.status_code, 204)
        perms = sa.get_all_obj_perms_on_managed_role()
        # The extra permission is removed and the needed ones are recreated
        self.assertEqual(
            {(perm.permission.codename, perm.object_pk) for perm in perms},
            {
                ("view_outpost", str(outpost.pk)),
                ("view_proxyprovider", str(outpost.providers.first().pk)),
            },
        )
        self.assertFalse(rows & set(perms.values_list("pk", flat=True)))

    def test_rebuild_permissions_denied(self):
        """Test that rebuilding requires permission to change the outpost"""
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.PROXY)
        user = create_test_user()
        self.client.force_login(user)
        url = reverse("authentik_api:outpost-rebuild-permissions", kwargs={"pk": outpost.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 403)
        user.assign_perms_to_managed_role("authentik_outposts.change_outpost", outpost)
        response = self.client.post(url)
        self.assertEqual(response.status_code, 204)

    def test_default_settings(self):
        """Test default outpost config"""
        response = self.client.get(reverse("authentik_api:outpost-default-settings"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["config"]["authentik_host"], "http://testserver/")

    def test_default_settings_web_path(self):
        """Test default outpost config, with authentik served under a web path"""
        with CONFIG.patch("web.path", "/authentik/"):
            response = self.client.get(reverse("authentik_api:outpost-default-settings"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["config"]["authentik_host"], "http://testserver/authentik/"
        )
