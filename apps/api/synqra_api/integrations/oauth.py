"""OAuth flows for Slack and Google (Gmail send-only). State is a short-lived signed token bound to
workspace, user and provider, so a callback can't be replayed into another workspace."""

import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from ..config import get_settings

HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None  # tests inject a mock transport

SLACK_SCOPES = "chat:write,chat:write.public"
GOOGLE_SCOPES = "openid email https://www.googleapis.com/auth/gmail.send"


class OAuthError(Exception):
    pass


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=20, transport=HTTP_TRANSPORT)


def redirect_uri(provider: str) -> str:
    return f"{get_settings().public_api_url}/v1/integrations/{provider}/callback"


def configured(provider: str) -> bool:
    s = get_settings()
    if provider == "slack":
        return bool(s.slack_client_id and s.slack_client_secret)
    if provider == "google":
        return bool(s.google_client_id and s.google_client_secret)
    return False


def make_state(provider: str, workspace_id: uuid.UUID, user_id: uuid.UUID) -> str:
    payload = {
        "typ": "oauth_state",
        "p": provider,
        "ws": str(workspace_id),
        "u": str(user_id),
        "exp": int(time.time()) + 600,
        "n": uuid.uuid4().hex,
    }
    return jwt.encode(payload, get_settings().jwt_secret, algorithm="HS256")


@dataclass(frozen=True)
class State:
    provider: str
    workspace_id: uuid.UUID
    user_id: uuid.UUID


def read_state(token: str, provider: str) -> State:
    try:
        p = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise OAuthError("invalid or expired state") from exc
    if p.get("typ") != "oauth_state" or p.get("p") != provider:
        raise OAuthError("state does not match this provider")
    return State(provider, uuid.UUID(p["ws"]), uuid.UUID(p["u"]))


def authorize_url(provider: str, state: str) -> str:
    s = get_settings()
    if provider == "slack":
        q = {"client_id": s.slack_client_id, "scope": SLACK_SCOPES, "redirect_uri": redirect_uri("slack"), "state": state}
        return "https://slack.com/oauth/v2/authorize?" + urlencode(q)
    q = {
        "client_id": s.google_client_id,
        "redirect_uri": redirect_uri("google"),
        "response_type": "code",
        "scope": GOOGLE_SCOPES,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "include_granted_scopes": "true",
    }
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(q)


async def exchange(provider: str, code: str) -> tuple[dict[str, Any], str, str]:
    """Return (token_bundle, account_label, scopes)."""
    s = get_settings()
    async with client() as c:
        if provider == "slack":
            r = await c.post(
                "https://slack.com/api/oauth.v2.access",
                data={
                    "client_id": s.slack_client_id,
                    "client_secret": s.slack_client_secret,
                    "code": code,
                    "redirect_uri": redirect_uri("slack"),
                },
            )
            d = r.json()
            if not d.get("ok"):
                raise OAuthError(f"Slack refused the connection: {d.get('error', 'unknown')}")
            return (
                {"access_token": d["access_token"]},
                str(d.get("team", {}).get("name", "Slack")),
                str(d.get("scope", SLACK_SCOPES)),
            )
        r = await c.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": s.google_client_id,
                "client_secret": s.google_client_secret,
                "code": code,
                "redirect_uri": redirect_uri("google"),
                "grant_type": "authorization_code",
            },
        )
        if r.status_code >= 400:
            raise OAuthError("Google refused the connection")
        d = r.json()
        if not d.get("refresh_token"):
            raise OAuthError("Google did not grant offline access; please try again")
        info = await c.get(
            "https://openidconnect.googleapis.com/v1/userinfo", headers={"Authorization": f"Bearer {d['access_token']}"}
        )
        email = str(info.json().get("email", "Google account")) if info.status_code < 400 else "Google account"
        bundle = {
            "access_token": d["access_token"],
            "refresh_token": d["refresh_token"],
            "expires_at": int(time.time()) + int(d.get("expires_in", 3600)) - 60,
        }
        return bundle, email, str(d.get("scope", GOOGLE_SCOPES))


async def google_access_token(bundle: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """A valid access token, refreshing if needed. Returns (token, updated_bundle_or_None)."""
    if int(bundle.get("expires_at", 0)) > time.time():
        return str(bundle["access_token"]), None
    s = get_settings()
    async with client() as c:
        r = await c.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": s.google_client_id,
                "client_secret": s.google_client_secret,
                "refresh_token": bundle["refresh_token"],
                "grant_type": "refresh_token",
            },
        )
    if r.status_code >= 400:
        raise OAuthError("Google access has expired or was revoked; reconnect Gmail")
    d = r.json()
    updated = {
        **bundle,
        "access_token": d["access_token"],
        "expires_at": int(time.time()) + int(d.get("expires_in", 3600)) - 60,
    }
    return str(d["access_token"]), updated


async def revoke(provider: str, bundle: dict[str, Any]) -> None:
    """Best-effort revocation at the provider."""
    try:
        async with client() as c:
            if provider == "slack":
                await c.post(
                    "https://slack.com/api/auth.revoke", headers={"Authorization": f"Bearer {bundle['access_token']}"}
                )
            else:
                await c.post(
                    "https://oauth2.googleapis.com/revoke",
                    data={"token": bundle.get("refresh_token") or bundle["access_token"]},
                )
    except httpx.HTTPError:
        pass
