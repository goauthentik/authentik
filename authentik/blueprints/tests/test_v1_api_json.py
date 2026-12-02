"""Test JSON blueprint import API (transactional application creation)"""

from django.http import HttpResponse
from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.core.models import Application, Group
from authentik.core.tests.utils import create_test_flow, create_test_user
from authentik.lib.generators import generate_id
from authentik.policies.models import PolicyBinding
from authentik.providers.oauth2.models import OAuth2Provider

KEYOF_PROVIDER = {"$type": "keyof", "ref": "provider"}
KEYOF_APP = {"$type": "keyof", "ref": "app"}


class TestBlueprintsV1APIJSON(APITestCase):
    """Test JSON blueprint import API"""

    def setUp(self):
        self.user = create_test_user()
        self.user.assign_perms_to_managed_role("authentik_core.add_application")
        self.user.assign_perms_to_managed_role("authentik_providers_oauth2.add_oauth2provider")
        self.client.force_login(self.user)

    def _blueprint(
        self, uid: str, provider_model: str, provider: dict, bindings: list[dict] | None = None
    ) -> dict:
        """Blueprint creating a provider, an application using it and optional bindings"""
        entries = [
            {
                "model": provider_model,
                "state": "must_created",
                "id": "provider",
                "identifiers": {"name": provider["name"]},
                "attrs": provider,
            },
            {
                "model": "authentik_core.application",
                "state": "must_created",
                "id": "app",
                "identifiers": {"slug": uid},
                "attrs": {"name": uid, "slug": uid, "provider": KEYOF_PROVIDER},
            },
        ]
        for binding in bindings or []:
            entries.append(
                {
                    "model": "authentik_policies.policybinding",
                    "state": "must_created",
                    "identifiers": {**binding, "target": KEYOF_APP},
                }
            )
        return {"version": 1, "entries": entries}

    def _import(self, blueprint: dict) -> HttpResponse:
        return self.client.post(
            reverse("authentik_api:blueprintinstance-import-json"), data=blueprint, format="json"
        )

    def test_create(self):
        """Test Application + provider creation with only `add` permissions"""
        uid = generate_id()
        response = self._import(
            self._blueprint(
                uid,
                "authentik_providers_oauth2.oauth2provider",
                {
                    "name": uid,
                    "authorization_flow": str(create_test_flow().pk),
                    "invalidation_flow": str(create_test_flow().pk),
                    "redirect_uris": [],
                },
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["imported"])
        provider = OAuth2Provider.objects.get(name=uid)
        app = Application.objects.get(slug=uid)
        self.assertEqual(app.provider.pk, provider.pk)

    def test_create_permission_denied(self):
        """Test missing permissions"""
        uid = generate_id()
        response = self._import(
            self._blueprint(
                uid,
                "authentik_providers_saml.samlprovider",
                {
                    "name": uid,
                    "authorization_flow": str(create_test_flow().pk),
                    "invalidation_flow": str(create_test_flow().pk),
                    "acs_url": "https://goauthentik.io",
                },
            )
        )
        self.assertEqual(response.status_code, 403)
        self.assertJSONEqual(
            response.content.decode(),
            {"provider": "User lacks permission to create authentik_providers_saml.samlprovider"},
        )

    def test_create_bindings(self):
        """Test Application + provider + policy binding creation"""
        self.user.assign_perms_to_managed_role("authentik_policies.add_policybinding")
        uid = generate_id()
        group = Group.objects.create(name=generate_id())
        flow = create_test_flow()
        response = self._import(
            self._blueprint(
                uid,
                "authentik_providers_oauth2.oauth2provider",
                {
                    "name": uid,
                    "authorization_flow": str(flow.pk),
                    "invalidation_flow": str(flow.pk),
                    "redirect_uris": [],
                },
                [{"group": str(group.pk), "order": 0}],
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["imported"])
        app = Application.objects.get(slug=uid)
        self.assertEqual(app.provider.name, uid)
        binding = PolicyBinding.objects.get(target=app)
        self.assertEqual(binding.group, group)

    def test_create_invalid(self):
        """Test validation errors are keyed by entry id"""
        uid = generate_id()
        response = self._import(
            self._blueprint(
                uid,
                "authentik_providers_oauth2.oauth2provider",
                {
                    "name": uid,
                    "authorization_flow": None,
                    "invalidation_flow": None,
                    "redirect_uris": [],
                },
            )
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content.decode(),
            {
                "provider": {
                    "authorization_flow": ["This field may not be null."],
                    "invalidation_flow": ["This field may not be null."],
                }
            },
        )

    def test_create_duplicate_name_provider(self):
        """Test must_created with an existing object"""
        uid = generate_id()
        OAuth2Provider.objects.create(
            name=uid,
            authorization_flow=create_test_flow(),
            invalidation_flow=create_test_flow(),
        )
        response = self._import(
            self._blueprint(
                uid,
                "authentik_providers_oauth2.oauth2provider",
                {
                    "name": uid,
                    "authorization_flow": str(create_test_flow().pk),
                    "invalidation_flow": str(create_test_flow().pk),
                },
            )
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content.decode(),
            {"provider": {"name": ["State is set to must_created and object exists already"]}},
        )
        self.assertFalse(Application.objects.filter(slug=uid).exists())
