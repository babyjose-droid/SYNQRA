"""Microsoft OneDrive and SharePoint via Microsoft Graph (delegated Files.Read.All / Sites.Read.All).
Item IDs are encoded as "<driveId>!<itemId>" so files in other drives (shared, SharePoint) work the same way."""

from ..files.validate import ALLOWED
from .base import ConnectorError, Document, Item, download, get_json

GRAPH = "https://graph.microsoft.com/v1.0"
SELECT = "id,name,lastModifiedDateTime,size,file,folder,parentReference,remoteItem"
SHARED = "shared"


def _ext(name: str) -> str:
    return name[name.rfind(".") :].lower() if "." in name else ""


def _split(item_id: str) -> tuple[str, str]:
    if "!" not in item_id:
        raise ConnectorError("Unknown item")
    drive, item = item_id.split("!", 1)
    if not drive or not item or "/" in drive or "/" in item:
        raise ConnectorError("Unknown item")
    return drive, item


def _item(v: dict) -> Item:  # type: ignore[type-arg]
    src = v.get("remoteItem") or v
    drive = (src.get("parentReference") or {}).get("driveId", "")
    iid = f"{drive}!{src['id']}"
    name = v.get("name") or src.get("name", "")
    if "folder" in src:
        return Item(iid, name, "folder", src.get("lastModifiedDateTime"))
    ok = _ext(name) in ALLOWED
    return Item(
        iid,
        name,
        "file",
        src.get("lastModifiedDateTime"),
        src.get("size"),
        importable=ok,
        note=None if ok else "This file type isn't supported yet",
    )


class Microsoft:
    provider = "microsoft"

    async def browse(self, token: str, folder: str | None, query: str | None) -> list[Item]:
        params = {"$select": SELECT, "$top": "100"}
        if query:
            q = query.replace("'", "''")[:100]
            d = await get_json(f"{GRAPH}/me/drive/root/search(q='{q}')", token, params=params)
            return [_item(v) for v in d.get("value", [])]
        if folder == SHARED:
            d = await get_json(f"{GRAPH}/me/drive/sharedWithMe", token)
            return [_item(v) for v in d.get("value", [])]
        if folder:
            drive, item = _split(folder)
            d = await get_json(f"{GRAPH}/drives/{drive}/items/{item}/children", token, params=params)
            return [_item(v) for v in d.get("value", [])]
        d = await get_json(f"{GRAPH}/me/drive/root/children", token, params=params)
        return [
            Item(SHARED, "Shared with me", "folder", note="Files and SharePoint documents shared with you"),
            *[_item(v) for v in d.get("value", [])],
        ]

    async def modified(self, token: str, item_id: str) -> str | None:
        drive, item = _split(item_id)
        d = await get_json(f"{GRAPH}/drives/{drive}/items/{item}", token, params={"$select": SELECT})
        return d.get("lastModifiedDateTime")

    async def fetch(self, token: str, item_id: str) -> Document:
        drive, item = _split(item_id)
        meta = await get_json(f"{GRAPH}/drives/{drive}/items/{item}", token, params={"$select": SELECT})
        if "folder" in meta or _ext(meta.get("name", "")) not in ALLOWED:
            raise ConnectorError("This file type isn't supported yet")
        data = await download(f"{GRAPH}/drives/{drive}/items/{item}/content", token)
        return Document(meta["name"], data, meta.get("lastModifiedDateTime"))
