from dataclasses import dataclass
from typing import Protocol

import httpx

from ..config import get_settings
from ..integrations import oauth


class ConnectorError(Exception):
    """Shown to the user; never includes tokens."""


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    kind: str  # folder | file | page
    modified: str | None = None
    size: int | None = None
    importable: bool = True
    note: str | None = None


@dataclass(frozen=True)
class Document:
    filename: str  # with a supported extension
    data: bytes
    modified: str | None


class Connector(Protocol):
    provider: str

    async def browse(self, token: str, folder: str | None, query: str | None) -> list[Item]: ...

    async def modified(self, token: str, item_id: str) -> str | None: ...

    async def fetch(self, token: str, item_id: str) -> Document: ...


def limit_bytes() -> int:
    return get_settings().max_upload_bytes


async def get_json(
    url: str, token: str, *, headers: dict[str, str] | None = None, params: dict[str, str] | None = None
) -> dict:  # type: ignore[type-arg]
    async with oauth.client() as c:
        r = await c.get(url, headers={"Authorization": f"Bearer {token}", **(headers or {})}, params=params)
    return check(r)


def check(r: httpx.Response) -> dict:  # type: ignore[type-arg]
    if r.status_code in (401, 403):
        raise ConnectorError("Access was denied. Reconnect this app, or check you can open the item yourself.")
    if r.status_code == 404:
        raise ConnectorError("The item no longer exists or is no longer shared with SYNQRA.")
    if r.status_code == 429:
        raise ConnectorError("The provider is rate-limiting requests; try again in a minute.")
    if r.status_code >= 400:
        raise ConnectorError(f"The provider returned an error (HTTP {r.status_code}).")
    out: dict = r.json()  # type: ignore[type-arg]
    return out


async def download(url: str, token: str, *, params: dict[str, str] | None = None) -> bytes:
    """Stream a download, refusing anything over the upload size limit."""
    cap = limit_bytes()
    buf = bytearray()
    async with oauth.client() as c:
        async with c.stream("GET", url, headers={"Authorization": f"Bearer {token}"}, params=params) as r:
            if r.status_code >= 400:
                await r.aread()
                check(r)
            async for chunk in r.aiter_bytes():
                buf += chunk
                if len(buf) > cap:
                    raise ConnectorError(f"File is larger than the {cap // (1024 * 1024)} MB limit")
    return bytes(buf)
