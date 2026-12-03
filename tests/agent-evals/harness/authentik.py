"""Admin API access and headless login through authentik's flow executor.

Graders use these to inspect state and to log a test user in through a
stand-in service provider (SAML) or client (OIDC), without a browser.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlparse

import requests

MAX_REDIRECTS = 5


def _json(res: requests.Response) -> dict:
    """Executor responses are JSON; anything else becomes an error challenge."""
    try:
        return res.json()
    except ValueError:
        return {
            "component": "",
            "response_errors": {"status": res.status_code, "body": res.text[:300]},
        }


class AdminAPI:
    """Thin authenticated client for the authentik REST API (harness-side only)."""

    def __init__(self, base_url: str, token: str):
        self.base = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {token}"

    def url(self, path: str) -> str:
        return f"{self.base}/api/v3/{path.lstrip('/')}"

    def get(self, path: str, **params: Any) -> Any:
        res = self.session.get(self.url(path), params=params, timeout=30)
        res.raise_for_status()
        return res.json()

    def post(self, path: str, json: Any = None, **kwargs: Any) -> Any:
        res = self.session.post(self.url(path), json=json, timeout=60, **kwargs)
        res.raise_for_status()
        return res.json() if res.content else None

    def patch(self, path: str, json: Any) -> Any:
        res = self.session.patch(self.url(path), json=json, timeout=30)
        res.raise_for_status()
        return res.json()

    def list(self, path: str, **params: Any) -> list[dict]:
        params.setdefault("page_size", 100)
        return self.get(path, **params)["results"]

    def user(self, username: str) -> dict | None:
        found = self.list("core/users/", username=username)
        return found[0] if found else None

    def import_blueprint(self, content: str, context: dict | None = None) -> dict:
        data = {"context": __import__("json").dumps(context)} if context else {}
        res = self.session.post(
            self.url("managed/blueprints/import/"),
            files={"file": ("seed.yaml", content, "application/yaml")},
            data=data,
            timeout=120,
        )
        res.raise_for_status()
        return res.json()


@dataclass
class FlowResult:
    kind: str  # redirect | autosubmit | denied | error | unknown
    data: dict
    trace: list[str]

    @property
    def ok(self) -> bool:
        return self.kind in ("redirect", "autosubmit")


class Browser:
    """A cookie session that drives flows through the executor API.

    Cookies and redirects are handled here rather than by requests: authentik
    marks its session cookie Secure, the eval sandbox serves plain HTTP on
    localhost, and the stdlib cookie jar would never send it back.
    """

    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self.session = requests.Session()
        # Django's double-submit CSRF: any 32-character secret, sent as both cookie and
        # header, passes. Authenticated flow POSTs (e.g. a consent stage) need it.
        csrf = secrets.token_hex(16)
        self.cookies: dict[str, str] = {"authentik_csrf": csrf}

    def request(
        self, method: str, url: str, follow: bool = True, **kwargs: Any
    ) -> requests.Response:
        for _ in range(10):
            headers = kwargs.pop("headers", {}) or {}
            if self.cookies and url.startswith(self.base):
                headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
                if method != "GET":
                    headers["X-authentik-CSRF"] = self.cookies.get("authentik_csrf", "")
            res = self.session.request(
                method, url, headers=headers, allow_redirects=False, timeout=30, **kwargs
            )
            for cookie in res.cookies:
                self.cookies[cookie.name] = cookie.value or ""
            if not (follow and res.is_redirect):
                return res
            location = res.headers["Location"]
            url = f"{self.base}{location}" if location.startswith("/") else location
            if not url.startswith(self.base):
                return res
            method, kwargs = "GET", {}
        return res

    def get(self, url: str, **kwargs: Any) -> requests.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> requests.Response:
        return self.request("POST", url, **kwargs)

    def run_flow(self, slug: str, query: str, username: str, password: str) -> FlowResult:
        url = f"{self.base}/api/v3/flows/executor/{slug}/?query={quote(query)}"
        trace: list[str] = []
        challenge = _json(self.get(url))
        for _ in range(20):
            component = challenge.get("component", "")
            trace.append(component)
            if component == "xak-flow-redirect":
                return FlowResult("redirect", challenge, trace)
            if component == "ak-stage-autosubmit":
                return FlowResult("autosubmit", challenge, trace)
            if component in ("ak-stage-access-denied", "ak-stage-flow-error"):
                return FlowResult("denied", challenge, trace)
            if challenge.get("response_errors"):
                return FlowResult("error", challenge, trace)
            if component == "ak-stage-identification":
                payload = {"component": component, "uid_field": username}
                if challenge.get("password_fields"):
                    payload["password"] = password
            elif component == "ak-stage-password":
                payload = {"component": component, "password": password}
            elif component == "ak-stage-consent":
                payload = {"component": component, "token": challenge.get("token", "")}
            else:
                return FlowResult("unknown", challenge, trace)
            res = self.post(url, json=payload)
            challenge = _json(res)
        return FlowResult("error", {"detail": "flow did not finish"}, trace)

    def login(self, username: str, password: str) -> FlowResult:
        return self.run_flow("default-authentication-flow", "", username, password)

    def follow_to_flow(
        self, url: str, username: str, password: str
    ) -> tuple[FlowResult | None, requests.Response]:
        """GET an authentik URL that may redirect into a flow, then run that flow."""
        res = self.get(url, follow=False)
        hops = 0
        while res.is_redirect and hops < MAX_REDIRECTS:
            location = res.headers["Location"]
            target = urlparse(location if location.startswith("http") else f"{self.base}{location}")
            if target.path.startswith("/if/flow/"):
                slug = target.path.split("/")[3]
                return self.run_flow(slug, target.query, username, password), res
            if not location.startswith(self.base) and location.startswith("http"):
                # Straight back to the application, no flow needed (e.g. consent already given).
                return FlowResult("redirect", {"to": location}, ["direct-redirect"]), res
            res = self.get(
                f"{self.base}{location}" if location.startswith("/") else location, follow=False
            )
            hops += 1
        if res.ok and "text/html" in res.headers.get("Content-Type", ""):
            # authentik skips an authorization flow with no stages and posts straight back to
            # the app (#25417): same result as the flow's autosubmit stage.
            form = _AutosubmitForm()
            form.feed(res.text)
            if form.action:
                return (
                    FlowResult(
                        "autosubmit", {"url": form.action, "attrs": form.fields}, ["direct"]
                    ),
                    res,
                )
        return None, res

    def whoami(self) -> int:
        return self.get(f"{self.base}/api/v3/core/users/me/").status_code


class _AutosubmitForm(HTMLParser):
    """The first POST form on a page and its hidden fields."""

    def __init__(self) -> None:
        super().__init__()
        self.action = ""
        self.fields: dict[str, str] = {}
        self._in_form = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "form" and not self.action and a.get("method", "").lower() == "post":
            self.action, self._in_form = a.get("action", ""), True
        elif tag == "input" and self._in_form and a.get("name"):
            self.fields[a["name"]] = a.get("value", "")

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._in_form = False


def query_of(url: str) -> dict[str, list[str]]:
    return parse_qs(urlparse(url).query)


def build_url(base: str, params: dict[str, str]) -> str:
    return f"{base}?{urlencode(params)}"
