"""Google Drive (drive.readonly). Google Docs/Sheets/Slides are exported to Office formats so headings, tables
and slides keep their structure for citations."""

from ..files.validate import ALLOWED
from .base import ConnectorError, Document, Item, download, get_json

API = "https://www.googleapis.com/drive/v3/files"
FOLDER = "application/vnd.google-apps.folder"
EXPORT = {
    "application/vnd.google-apps.document": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".docx",
    ),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xlsx",
    ),
    "application/vnd.google-apps.presentation": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".pptx",
    ),
}
FIELDS = "id,name,mimeType,modifiedTime,size"
COMMON = {"supportsAllDrives": "true"}


def _ext(name: str) -> str:
    return name[name.rfind(".") :].lower() if "." in name else ""


def _item(f: dict) -> Item:  # type: ignore[type-arg]
    mime = f.get("mimeType", "")
    if mime == FOLDER:
        return Item(f["id"], f["name"], "folder", f.get("modifiedTime"))
    ok = mime in EXPORT or _ext(f["name"]) in ALLOWED
    return Item(
        f["id"],
        f["name"],
        "file",
        f.get("modifiedTime"),
        int(f["size"]) if f.get("size") else None,
        importable=ok,
        note=None if ok else "This file type isn't supported yet",
    )


class GoogleDrive:
    provider = "gdrive"

    async def browse(self, token: str, folder: str | None, query: str | None) -> list[Item]:
        if query:
            esc = query.replace("\\", "\\\\").replace("'", "\\'")[:100]
            q = f"name contains '{esc}' and trashed = false"
        else:
            fid = (folder or "root").replace("'", "")
            q = f"'{fid}' in parents and trashed = false"
        d = await get_json(
            API,
            token,
            params={
                "q": q,
                "fields": f"files({FIELDS})",
                "pageSize": "100",
                "orderBy": "folder,name",
                "includeItemsFromAllDrives": "true",
                **COMMON,
            },
        )
        return [_item(f) for f in d.get("files", [])]

    async def modified(self, token: str, item_id: str) -> str | None:
        d = await get_json(f"{API}/{item_id}", token, params={"fields": FIELDS, **COMMON})
        return d.get("modifiedTime")

    async def fetch(self, token: str, item_id: str) -> Document:
        meta = await get_json(f"{API}/{item_id}", token, params={"fields": FIELDS, **COMMON})
        mime, name = meta.get("mimeType", ""), meta["name"]
        if mime in EXPORT:
            target, ext = EXPORT[mime]
            data = await download(f"{API}/{item_id}/export", token, params={"mimeType": target})
            return Document(name if name.lower().endswith(ext) else name + ext, data, meta.get("modifiedTime"))
        if _ext(name) not in ALLOWED:
            raise ConnectorError("This file type isn't supported yet")
        data = await download(f"{API}/{item_id}", token, params={"alt": "media", **COMMON})
        return Document(name, data, meta.get("modifiedTime"))
