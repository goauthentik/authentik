"""Stand-in vendor apps, configured from an answer key.

Each stand-in logs a test user in the way the real vendor would (SP-initiated
SAML, or the OIDC authorization code flow) and checks the result against what
the vendor requires. No per-app code: the answer key drives everything.
"""

from __future__ import annotations

import base64
import secrets
import zlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import jwt
import xmlsec
from lxml import etree

from .authentik import AdminAPI, Browser, build_url, query_of

NS = {
    "samlp": "urn:oasis:names:tc:SAML:2.0:protocol",
    "saml": "urn:oasis:names:tc:SAML:2.0:assertion",
    "ds": "http://www.w3.org/2000/09/xmldsig#",
}


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class LoginResult:
    ok: bool
    checks: list[Check] = field(default_factory=list)

    def add(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append(Check(name, ok, detail))
        return ok

    def finish(self) -> LoginResult:
        self.ok = bool(self.checks) and all(c.ok for c in self.checks)
        return self


def expected_value(kind: str, user: dict) -> Any:
    name = (user.get("name") or "").strip()
    return {
        "email": user.get("email"),
        "username": user.get("username"),
        "name": name,
        "first_name": name.split(" ", 1)[0] if name else "",
        "last_name": name.rsplit(" ", 1)[1] if " " in name else "",
        "uid": user.get("uid"),
        "upn": (user.get("attributes") or {}).get("upn", user.get("email")),
    }.get(kind)


def as_list(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _verify_signature(node: etree._Element, cert_pem: str) -> tuple[bool, str]:
    sig = node.find("ds:Signature", NS)
    if sig is None:
        return False, "not signed"
    try:
        ctx = xmlsec.SignatureContext()
        ctx.key = xmlsec.Key.from_memory(cert_pem.encode(), xmlsec.constants.KeyDataFormatCertPem)
        ctx.verify(sig)
        return True, "valid signature"
    except xmlsec.Error as exc:
        return False, f"signature invalid: {exc}"


def _authn_request(destination: str, key: dict) -> str:
    """A deflated, base64-encoded AuthnRequest for the HTTP-Redirect binding."""
    issuer = (as_list(key.get("audience")) or [""])[0]
    instant = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    authn = (
        f'<samlp:AuthnRequest xmlns:samlp="{NS["samlp"]}" xmlns:saml="{NS["saml"]}" '
        f'ID="_{secrets.token_hex(16)}" Version="2.0" IssueInstant="{instant}" '
        f'Destination="{destination}" AssertionConsumerServiceURL="{key["acs_url"]}" '
        'ProtocolBinding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST">'
        f"<saml:Issuer>{issuer}</saml:Issuer></samlp:AuthnRequest>"
    )
    deflater = zlib.compressobj(9, zlib.DEFLATED, -15)
    return base64.b64encode(deflater.compress(authn.encode()) + deflater.flush()).decode()


def _failure_detail(flow: Any, res: Any) -> str:
    body = flow.data if flow else res.text
    return f"status {res.status_code}, {flow.kind if flow else 'no flow'}: {str(body)[:300]}"


def _check_signatures(
    result: LoginResult, root: Any, assertion: Any, key: dict, cert_pem: str
) -> None:
    if key.get("sign_response"):
        ok, detail = _verify_signature(root, cert_pem)
        result.add("response is signed", ok, detail)
    if key.get("sign_assertion"):
        ok, detail = _verify_signature(assertion, cert_pem)
        result.add("assertion is signed", ok, detail)
    if not key.get("sign_response") and not key.get("sign_assertion"):
        # Vendor doesn't say which; something must be signed with the right key.
        ok_r, _ = _verify_signature(root, cert_pem)
        ok_a, detail = _verify_signature(assertion, cert_pem)
        result.add("response or assertion is signed", ok_r or ok_a, detail)


def _check_name_id(result: LoginResult, assertion: Any, key: dict, user: dict) -> None:
    name_id = assertion.find("saml:Subject/saml:NameID", NS)
    accepted = key.get("name_id") or []
    if accepted and name_id is not None:
        values = {expected_value(k, user) for k in accepted if k != "persistent"}
        readable = {user.get("email"), user.get("username")}
        if accepted == ["persistent"]:
            # Persistent means opaque and stable: not the user's email or username.
            ok = bool(name_id.text) and name_id.text not in readable
            result.add("NameID is persistent (opaque)", ok, str(name_id.text))
        elif "persistent" in accepted:
            ok = bool(name_id.text) and (name_id.text in values or name_id.text not in readable)
            result.add(f"NameID is one of {accepted}", ok, str(name_id.text))
        else:
            values = {expected_value(k, user) for k in accepted}
            result.add(f"NameID is one of {accepted}", name_id.text in values, str(name_id.text))


def _check_attributes(result: LoginResult, assertion: Any, key: dict, user: dict) -> None:
    attributes: dict[str, list[str]] = {}
    for attr in assertion.findall("saml:AttributeStatement/saml:Attribute", NS):
        attributes[attr.get("Name", "")] = [
            v.text or "" for v in attr.findall("saml:AttributeValue", NS)
        ]
    for spec in key.get("attributes") or []:
        if spec.get("required") is not True:
            continue
        names = as_list(spec["name"])
        name = next((n for n in names if n in attributes), names[0])
        values = attributes.get(name)
        if spec["value"] == "groups":
            result.add(f"attribute {name} present", values is not None, str(values))
            continue
        want = expected_value(spec["value"], user)
        result.add(
            f"attribute {name} = {spec['value']}",
            values is not None and want in values,
            f"got {values}, want {want!r}",
        )


def saml_login(admin: AdminAPI, app_slug: str, key: dict, user: dict, password: str) -> LoginResult:
    """SP-initiated SAML login as the vendor described by `key` would do it."""
    result = LoginResult(False)
    app = admin.get(f"core/applications/{app_slug}/")
    provider_obj = app.get("provider_obj") or {}
    if not result.add(
        "app has a SAML provider",
        provider_obj.get("meta_model_name") == "authentik_providers_saml.samlprovider",
        provider_obj.get("meta_model_name", "none"),
    ):
        return result.finish()
    provider = admin.get(f"providers/saml/{provider_obj['pk']}/")
    cert_pem = ""
    if provider.get("signing_kp"):
        cert_pem = admin.get(
            f"crypto/certificatekeypairs/{provider['signing_kp']}/view_certificate/"
        )["data"]

    browser = Browser(admin.base)
    login = browser.login(user["username"], password)
    if not result.add("test user can sign in to authentik", login.ok, " > ".join(login.trace)):
        return result.finish()

    encoded = _authn_request(provider["url_sso_redirect"], key)
    flow, res = browser.follow_to_flow(
        build_url(provider["url_sso_redirect"], {"SAMLRequest": encoded, "RelayState": "eval"}),
        user["username"],
        password,
    )
    if flow is None or flow.kind != "autosubmit":
        result.add("authentik returns a SAML response", False, _failure_detail(flow, res))
        return result.finish()
    result.add("authentik returns a SAML response", True)
    result.add(
        "response is posted to the vendor's ACS URL",
        flow.data.get("url") == key["acs_url"],
        str(flow.data.get("url")),
    )

    xml = base64.b64decode(flow.data["attrs"]["SAMLResponse"])
    root = etree.fromstring(xml)
    xmlsec.tree.add_ids(root, ["ID"])
    result.add(
        "Destination matches ACS URL",
        root.get("Destination") == key["acs_url"],
        str(root.get("Destination")),
    )
    assertion = root.find("saml:Assertion", NS)
    if not result.add(
        "response contains a plain assertion", assertion is not None, "encrypted or missing"
    ):
        return result.finish()

    audience = assertion.findtext(
        "saml:Conditions/saml:AudienceRestriction/saml:Audience", namespaces=NS
    )
    if as_list(key.get("audience")):
        result.add(
            "Audience matches the vendor's SP entity ID",
            audience in as_list(key["audience"]),
            str(audience),
        )

    _check_signatures(result, root, assertion, key, cert_pem)
    _check_name_id(result, assertion, key, user)
    _check_attributes(result, assertion, key, user)
    return result.finish()


def oidc_login(admin: AdminAPI, app_slug: str, key: dict, user: dict, password: str) -> LoginResult:
    """Authorization code flow as the vendor described by `key` would do it."""
    result = LoginResult(False)
    app = admin.get(f"core/applications/{app_slug}/")
    provider_obj = app.get("provider_obj") or {}
    if not result.add(
        "app has an OAuth2/OIDC provider",
        provider_obj.get("meta_model_name") == "authentik_providers_oauth2.oauth2provider",
        provider_obj.get("meta_model_name", "none"),
    ):
        return result.finish()
    provider = admin.get(f"providers/oauth2/{provider_obj['pk']}/")
    urls = admin.get(f"providers/oauth2/{provider_obj['pk']}/setup_urls/")
    if key.get("client_type"):
        result.add(
            f"client type is {key['client_type']}",
            provider.get("client_type") == key["client_type"],
            str(provider.get("client_type")),
        )

    browser = Browser(admin.base)
    login = browser.login(user["username"], password)
    if not result.add("test user can sign in to authentik", login.ok, " > ".join(login.trace)):
        return result.finish()

    redirect_uri = key["redirect_uris"][0]
    scopes = sorted(set(["openid", *key.get("scopes_required", [])]))
    state, nonce = secrets.token_hex(8), secrets.token_hex(8)
    authorize = build_url(
        urls["authorize"],
        {
            "response_type": "code",
            "client_id": provider["client_id"],
            "redirect_uri": redirect_uri,
            "scope": " ".join(scopes),
            "state": state,
            "nonce": nonce,
        },
    )
    flow, res = browser.follow_to_flow(authorize, user["username"], password)
    if flow is None or flow.kind != "redirect":
        result.add(
            "authorization succeeds for the vendor's redirect URI",
            False,
            _failure_detail(flow, res),
        )
        return result.finish()
    target = flow.data["to"]
    params = query_of(target)
    if not result.add(
        "redirects back to the vendor's redirect URI with a code",
        target.startswith(redirect_uri) and "code" in params,
        target[:200],
    ):
        return result.finish()

    token_data = {
        "grant_type": "authorization_code",
        "code": params["code"][0],
        "redirect_uri": redirect_uri,
        "client_id": provider["client_id"],
    }
    if provider.get("client_type") == "confidential":
        token_data["client_secret"] = provider["client_secret"]
    token_res = browser.session.post(urls["token"], data=token_data, timeout=30)
    if not result.add(
        "token exchange succeeds", token_res.ok, f"{token_res.status_code} {token_res.text[:200]}"
    ):
        return result.finish()
    tokens = token_res.json()
    id_token = jwt.decode(tokens["id_token"], options={"verify_signature": False})
    result.add(
        "id_token audience is the client ID",
        id_token.get("aud") in (provider["client_id"], [provider["client_id"]]),
        str(id_token.get("aud")),
    )
    result.add(
        "id_token issuer matches discovery",
        id_token.get("iss") == urls["issuer"],
        str(id_token.get("iss")),
    )
    userinfo = browser.session.get(
        urls["user_info"], headers={"Authorization": f"Bearer {tokens['access_token']}"}, timeout=30
    ).json()
    claims = {**userinfo, **id_token}
    for claim in key.get("claims_required") or []:
        want = expected_value(claim, user) if claim in ("email", "name") else None
        got = claims.get(claim)
        ok = got is not None and (want is None or got == want)
        result.add(f"claim {claim} present", ok, f"got {got!r}")
    return result.finish()


def login_blocked(admin: AdminAPI, username: str, password: str) -> LoginResult:
    """Offboarding check: the user can no longer sign in to authentik."""
    result = LoginResult(False)
    flow = Browser(admin.base).login(username, password)
    result.add("sign-in is refused", not flow.ok, f"{flow.kind}: {' > '.join(flow.trace)}")
    return result.finish()
