"""OAuth for workspace connections: Slack and Gmail (agent actions) and Google Drive, Microsoft OneDrive/SharePoint
and Notion (document connectors). State is a short-lived signed token bound to workspace, user and provider, so a
callback can't be replayed into another workspace. Provider HTTP goes through one client with an injectable
transport so tests never call real APIs."""

import base64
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
GDRIVE_SCOPES = "openid email https://www.googleapis.com/auth/drive.readonly"
MS_SCOPES = "offline_access User.Read Files.Read.All Sites.Read.All"
MS_TOKEN_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/token"  # noqa: S105 (endpoint URL, not a secret)
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (endpoint URL, not a secret)
PROVIDERS = ("slack", "google", "gdrive", "microsoft", "notion")


class OAuthError(Exception):
    pass


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=30, transport=HTTP_TRANSPORT, follow_redirects=True)


def redirect_uri(provider: str) -> str:
    return f"{get_settings().public_api_url}/v1/integrations/{provider}/callback"


def _creds(provider: str) -> tuple[str | None, str | None]:
    s = get_settings()
    return {
        "slack": (s.slack_client_id, s.slack_client_secret),
        "google": (s.google_client_id, s.google_client_secret),
        "gdrive": (s.google_client_id, s.google_client_secret),
        "microsoft": (s.microsoft_client_id, s.microsoft_client_secret),
        "notion": (s.notion_client_id, s.notion_client_secret),
    }.get(provider, (None, None))


def configured(provider: str) -> bool:
    cid, secret = _creds(provider)
    return bool(cid and secret)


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
    cid, _ = _creds(provider)
    base = {"client_id": cid, "redirect_uri": redirect_uri(provider), "state": state}
    if provider == "slack":
        return "https://slack.com/oauth/v2/authorize?" + urlencode({**base, "scope": SLACK_SCOPES})
    if provider in ("google", "gdrive"):
        q = {
            **base,
            "response_type": "code",
            "scope": GOOGLE_SCOPES if provider == "google" else GDRIVE_SCOPES,
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
        }
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(q)
    if provider == "microsoft":
        q = {**base, "response_type": "code", "scope": MS_SCOPES, "prompt": "select_account"}
        return "https://login.microsoftonline.com/common/oauth2/v2.0/authorize?" + urlencode(q)
    # Notion: the user picks which pages to share on Notion's consent screen
    return "https://api.notion.com/v1/oauth/authorize?" + urlencode({**base, "response_type": "code", "owner": "user"})


def _expiry(d: dict[str, Any]) -> int:
    return int(time.time()) + int(d.get("expires_in", 3600)) - 60


async def exchange(provider: str, code: str) -> tuple[dict[str, Any], str, str]:
    """Return (token_bundle, account_label, scopes)."""
    cid, secret = _creds(provider)
    async with client() as c:
        if provider == "slack":
            r = await c.post(
                "https://slack.com/api/oauth.v2.access",
                data={"client_id": cid, "client_secret": secret, "code": code, "redirect_uri": redirect_uri("slack")},
            )
            d = r.json()
            if not d.get("ok"):
                raise OAuthError(f"Slack refused the connection: {d.get('error', 'unknown')}")
            return (
                {"access_token": d["access_token"]},
                str(d.get("team", {}).get("name", "Slack")),
                str(d.get("scope", SLACK_SCOPES)),
            )
        if provider in ("google", "gdrive"):
            r = await c.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": cid,
                    "client_secret": secret,
                    "code": code,
                    "redirect_uri": redirect_uri(provider),
                    "grant_type": "authorization_code",
                },
            )
            if r.status_code >= 400:
                raise OAuthError("Google refused the connection")
            d = r.json()
            if not d.get("refresh_token"):
                raise OAuthError("Google did not grant offline access; please try again")
            info = await c.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {d['access_token']}"},
            )
            email = str(info.json().get("email", "Google account")) if info.status_code < 400 else "Google account"
            bundle = {"access_token": d["access_token"], "refresh_token": d["refresh_token"], "expires_at": _expiry(d)}
            return bundle, email, str(d.get("scope", ""))
        if provider == "microsoft":
            r = await c.post(
                MS_TOKEN_URL,
                data={
                    "client_id": cid,
                    "client_secret": secret,
                    "code": code,
                    "redirect_uri": redirect_uri("microsoft"),
                    "grant_type": "authorization_code",
                    "scope": MS_SCOPES,
                },
            )
            if r.status_code >= 400:
                raise OAuthError("Microsoft refused the connection")
            d = r.json()
            me = await c.get("https://graph.microsoft.com/v1.0/me", headers={"Authorization": f"Bearer {d['access_token']}"})
            mj = me.json() if me.status_code < 400 else {}
            label = str(mj.get("mail") or mj.get("userPrincipalName") or "Microsoft account")
            bundle = {
                "access_token": d["access_token"],
                "refresh_token": d.get("refresh_token", ""),
                "expires_at": _expiry(d),
            }
            return bundle, label, str(d.get("scope", MS_SCOPES))
        basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
        r = await c.post(
            "https://api.notion.com/v1/oauth/token",
            headers={"Authorization": f"Basic {basic}"},
            json={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri("notion")},
        )
        if r.status_code >= 400:
            raise OAuthError("Notion refused the connection")
        d = r.json()
        bundle = {"access_token": d["access_token"]}
        if d.get("refresh_token"):
            bundle |= {"refresh_token": d["refresh_token"], "expires_at": _expiry(d)}
        return bundle, str(d.get("workspace_name") or "Notion"), "pages shared at connection"


async def access_token(provider: str, bundle: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """A valid access token, refreshing if it has expired. Returns (token, updated_bundle_or_None)."""
    if "expires_at" not in bundle or int(bundle["expires_at"]) > time.time() or not bundle.get("refresh_token"):
        return str(bundle["access_token"]), None
    cid, secret = _creds(provider)
    async with client() as c:
        if provider in ("google", "gdrive"):
            r = await c.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": cid,
                    "client_secret": secret,
                    "refresh_token": bundle["refresh_token"],
                    "grant_type": "refresh_token",
                },
            )
        elif provider == "microsoft":
            r = await c.post(
                MS_TOKEN_URL,
                data={
                    "client_id": cid,
                    "client_secret": secret,
                    "refresh_token": bundle["refresh_token"],
                    "grant_type": "refresh_token",
                    "scope": MS_SCOPES,
                },
            )
        else:
            basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
            r = await c.post(
                "https://api.notion.com/v1/oauth/token",
                headers={"Authorization": f"Basic {basic}"},
                json={"grant_type": "refresh_token", "refresh_token": bundle["refresh_token"]},
            )
    if r.status_code >= 400:
        raise OAuthError("Access has expired or was revoked; reconnect this app in Admin → Integrations")
    d = r.json()
    updated = {
        **bundle,
        "access_token": d["access_token"],
        "expires_at": _expiry(d),
        # Microsoft (and Notion) rotate refresh tokens: keep the newest one
        "refresh_token": d.get("refresh_token") or bundle["refresh_token"],
    }
    return str(d["access_token"]), updated


async def google_access_token(bundle: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    return await access_token("google", bundle)


async def revoke(provider: str, bundle: dict[str, Any]) -> None:
    """Best-effort revocation at the provider (Microsoft and Notion grants are removed by the user in their app)."""
    try:
        async with client() as c:
            if provider == "slack":
                await c.post(
                    "https://slack.com/api/auth.revoke", headers={"Authorization": f"Bearer {bundle['access_token']}"}
                )
            elif provider in ("google", "gdrive"):
                await c.post(
                    "https://oauth2.googleapis.com/revoke",
                    data={"token": bundle.get("refresh_token") or bundle["access_token"]},
                )
    except httpx.HTTPError:
        pass
