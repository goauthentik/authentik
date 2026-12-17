"""Test Utils"""

from typing import Any
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ec import EllipticCurve, generate_private_key
from cryptography.hazmat.primitives.asymmetric.types import PrivateKeyTypes
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.http import HttpRequest
from django.test import RequestFactory as BaseRequestFactory
from django.urls import ResolverMatch
from django.utils.text import slugify

from authentik.brands.models import Brand
from authentik.core.models import (
    AuthenticatedSession,
    Group,
    Session,
    User,
    UserSwitchingSession,
)
from authentik.core.sessions import SessionStore
from authentik.crypto.builder import CertificateBuilder, PrivateKeyAlg
from authentik.crypto.models import CertificateKeyPair
from authentik.flows.models import Flow, FlowDesignation
from authentik.lib.generators import generate_id
from authentik.stages.password.models import PasswordDevice


def create_test_flow(
    designation: FlowDesignation = FlowDesignation.STAGE_CONFIGURATION, **kwargs
) -> Flow:
    """Generate a flow that can be used for testing"""
    uid = generate_id(10)
    return Flow.objects.create(
        name=uid, title=uid, slug=slugify(uid), designation=designation, **kwargs
    )


def create_test_user(name: str | None = None, **kwargs) -> User:
    """Generate a test user"""
    uid = generate_id(20) if not name else name
    kwargs.setdefault("email", f"{uid}@goauthentik.io")
    kwargs.setdefault("username", uid)
    user: User = User.objects.create(
        name=uid,
        **kwargs,
    )
    PasswordDevice.set_password(user, uid)
    return user


def create_test_session(
    user: User, user_switching_token: str | None = None, is_current: bool = True
) -> AuthenticatedSession:
    """Create a live login for the given user."""
    store = SessionStore()
    store.create()
    switching_session = None
    if user_switching_token:
        switching_session, _ = UserSwitchingSession.objects.get_or_create(
            token=user_switching_token
        )
    authenticated_session = AuthenticatedSession.objects.create(
        session=Session.objects.get(session_key=store.session_key),
        user=user,
        user_switching_session=switching_session,
    )
    if switching_session and is_current:
        switching_session.current_session = authenticated_session
        switching_session.save(update_fields=["current_session"])
    return authenticated_session


def create_test_admin_user(name: str | None = None, **kwargs) -> User:
    """Generate a test-admin user"""
    user = create_test_user(name, **kwargs)
    group = Group.objects.create(name=user.name or name, is_superuser=True)
    group.users.add(user)
    return user


def create_test_brand(**kwargs) -> Brand:
    """Generate a test brand, removing all other brands to make sure this one
    matches."""
    uid = generate_id(20)
    Brand.objects.all().delete()
    return Brand.objects.create(domain=uid, default=True, **kwargs)


def create_test_cert(alg=PrivateKeyAlg.RSA) -> CertificateKeyPair:
    """Generate a certificate for testing"""
    builder = CertificateBuilder(f"{generate_id()}.self-signed.goauthentik.io")
    builder.alg = alg
    builder.build(
        subject_alt_names=[f"{generate_id()}.self-signed.goauthentik.io"],
        validity_days=360,
    )
    builder.common_name = generate_id()
    return builder.save()


def create_cert_from_key(private_key: PrivateKeyTypes) -> CertificateKeyPair:
    """Create a CertificateKeyPair for a given key, for curves the builder can't generate"""
    with patch.object(CertificateBuilder, "generate_private_key", return_value=private_key):
        return create_test_cert()


def create_test_cert_ec_curve(curve: EllipticCurve) -> CertificateKeyPair:
    """Generate a self-signed certificate for testing on an arbitrary EC curve.

    CertificateBuilder only generates NIST P-256 EC keys, but keys on other curves can
    reach authentik through import, so tests that need them reuse the builder with its
    key-generation step patched. Note that the certificate self-signature requires the
    curve to be available to OpenSSL: under FIPS mode only the NIST curves can sign, so
    tests using other curves must skip when FIPS is enabled."""
    return create_cert_from_key(generate_private_key(curve))


def dummy_get_response(request: HttpRequest):  # pragma: no cover
    """Dummy get_response for SessionMiddleware"""
    return None


class RequestFactory(BaseRequestFactory):
    def generic(
        self,
        method: str,
        path: str,
        data: Any = "",
        content_type="application/octet-stream",
        secure=False,
        *,
        headers=None,
        query_params=None,
        **extra,
    ):
        user = extra.pop("user", None)
        request = super().generic(
            method,
            path,
            data,
            content_type,
            secure,
            headers=headers,
            query_params=query_params,
            **extra,
        )
        request.user = user if user else AnonymousUser()

        middleware = SessionMiddleware(dummy_get_response)
        middleware.process_request(request)
        request.session.save()
        middleware = MessageMiddleware(dummy_get_response)
        middleware.process_request(request)
        request.session.save()

        # Not explicitly required for testing, however a `ResolverMatch` instance
        # cannot be pickled, which has caused numerous issues in the past
        # and as such we always inject this here.
        request.resolver_match = ResolverMatch(dummy_get_response, (), {})

        return request
