"""Notion pages (only the pages the user shared with SYNQRA on Notion's consent screen). Pages are converted to
Markdown, keeping headings, lists, to-dos, quotes, code and simple tables."""

from typing import Any

from ..integrations import oauth
from .base import ConnectorError, Document, Item, check, get_json

API = "https://api.notion.com/v1"
VERSION = {"Notion-Version": "2022-06-28"}
MAX_BLOCKS = 2000
MAX_DEPTH = 4


def _text(rich: list[dict[str, Any]]) -> str:
    return "".join(r.get("plain_text", "") for r in rich or [])


def _title(page: dict[str, Any]) -> str:
    for prop in (page.get("properties") or {}).values():
        if prop.get("type") == "title":
            return _text(prop.get("title", [])).strip() or "Untitled"
    return "Untitled"


def _safe_name(title: str) -> str:
    keep = "".join(ch if ch.isalnum() or ch in " -_()" else " " for ch in title).strip()
    return (" ".join(keep.split()) or "Untitled")[:150] + ".md"


class Notion:
    provider = "notion"

    async def browse(self, token: str, folder: str | None, query: str | None) -> list[Item]:
        async with oauth.client() as c:
            r = await c.post(
                f"{API}/search",
                headers={"Authorization": f"Bearer {token}", **VERSION},
                json={"query": (query or "")[:100], "page_size": 100, "filter": {"property": "object", "value": "page"}},
            )
        d = check(r)
        return [Item(p["id"], _title(p), "page", p.get("last_edited_time")) for p in d.get("results", [])]

    async def modified(self, token: str, item_id: str) -> str | None:
        page = await get_json(f"{API}/pages/{item_id}", token, headers=VERSION)
        return page.get("last_edited_time")

    async def fetch(self, token: str, item_id: str) -> Document:
        page = await get_json(f"{API}/pages/{item_id}", token, headers=VERSION)
        title = _title(page)
        lines: list[str] = [f"# {title}", ""]
        count = 0

        async def walk(block_id: str, depth: int) -> None:
            nonlocal count
            cursor: str | None = None
            while True:
                params = {"page_size": "100", **({"start_cursor": cursor} if cursor else {})}
                d = await get_json(f"{API}/blocks/{block_id}/children", token, headers=VERSION, params=params)
                for b in d.get("results", []):
                    count += 1
                    if count > MAX_BLOCKS:
                        raise ConnectorError("This page is too large to import (over 2,000 blocks)")
                    if b.get("type") == "table":
                        await table(b["id"])
                        continue
                    line = render(b, depth)
                    if line is not None:
                        lines.append(line)
                    if b.get("has_children") and depth < MAX_DEPTH and b.get("type") != "child_page":
                        await walk(b["id"], depth + 1)
                if not d.get("has_more"):
                    return
                cursor = d.get("next_cursor")

        async def table(block_id: str) -> None:
            d = await get_json(f"{API}/blocks/{block_id}/children", token, headers=VERSION, params={"page_size": "100"})
            rows = [[_text(cell) for cell in r.get("table_row", {}).get("cells", [])] for r in d.get("results", [])]
            if rows:
                lines.append("| " + " | ".join(rows[0]) + " |")
                lines.append("|" + "---|" * len(rows[0]))
                lines.extend("| " + " | ".join(r) + " |" for r in rows[1:])
                lines.append("")

        await walk(item_id, 0)
        data = "\n".join(lines).strip() + "\n"
        if len(data.strip().splitlines()) <= 1:
            raise ConnectorError("This page has no text to import")
        return Document(_safe_name(title), data.encode(), page.get("last_edited_time"))


def render(b: dict[str, Any], depth: int) -> str | None:
    t = b.get("type", "")
    body = b.get(t, {}) if isinstance(b.get(t), dict) else {}
    text = _text(body.get("rich_text", []))
    pad = "  " * depth
    return {
        "paragraph": f"{pad}{text}" if text else "",
        "heading_1": f"\n## {text}",
        "heading_2": f"\n### {text}",
        "heading_3": f"\n#### {text}",
        "bulleted_list_item": f"{pad}- {text}",
        "numbered_list_item": f"{pad}1. {text}",
        "to_do": f"{pad}- [{'x' if body.get('checked') else ' '}] {text}",
        "toggle": f"{pad}- {text}",
        "quote": f"> {text}",
        "callout": f"> {text}",
        "code": f"```\n{text}\n```",
        "divider": "---",
        "child_page": f"{pad}(sub-page: {body.get('title', '')})",
    }.get(t)
