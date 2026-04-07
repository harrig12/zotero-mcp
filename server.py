import os
import re
import sys
from pathlib import Path
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from pyzotero import zotero

load_dotenv(Path(__file__).parent / ".env")

ZOTERO_API_KEY = os.getenv("ZOTERO_API_KEY")
ZOTERO_USER_ID = os.getenv("ZOTERO_USER_ID")
ZOTERO_LIBRARY_TYPE = os.getenv("ZOTERO_LIBRARY_TYPE", "user")

missing = [name for name, val in [
    ("ZOTERO_API_KEY", ZOTERO_API_KEY),
    ("ZOTERO_USER_ID", ZOTERO_USER_ID),
] if not val]

if missing:
    print(f"ERROR: Missing required environment variables: {', '.join(missing)}", file=sys.stderr)
    print("Copy .env.example to .env and fill in your credentials.", file=sys.stderr)
    sys.exit(1)

zot = zotero.Zotero(ZOTERO_USER_ID, ZOTERO_LIBRARY_TYPE, ZOTERO_API_KEY)

mcp = FastMCP("zotero")


def _get_zot(group_id: str | None = None) -> zotero.Zotero:
    if group_id:
        return zotero.Zotero(group_id, "group", ZOTERO_API_KEY)
    return zot


def _strip_html(html: str) -> str:
    return re.sub(r"<[^>]+>", " ", html).strip()


def _format_item(item: dict) -> dict:
    data = item.get("data", {})
    creators = data.get("creators", [])
    authors = [
        " ".join(filter(None, [c.get("firstName", ""), c.get("lastName", "")])).strip()
        or c.get("name", "")
        for c in creators
        if c.get("creatorType") == "author"
    ]
    return {
        "key": data.get("key", ""),
        "title": data.get("title", ""),
        "authors": authors,
        "year": data.get("date", "")[:4] if data.get("date") else "",
        "abstract": data.get("abstractNote", ""),
        "item_type": data.get("itemType", ""),
    }


def _format_note(item: dict) -> dict:
    data = item.get("data", {})
    plain = _strip_html(data.get("note", ""))
    return {
        "key": data.get("key", ""),
        "title": plain[:120] + ("..." if len(plain) > 120 else ""),
        "authors": [],
        "year": data.get("dateModified", "")[:4] if data.get("dateModified") else "",
        "abstract": plain,
        "item_type": "note",
    }


def _format_any(item: dict) -> dict:
    if item.get("data", {}).get("itemType") == "note":
        return _format_note(item)
    return _format_item(item)


def _format_item_full(item: dict) -> dict:
    data = item.get("data", {})
    base = _format_item(item)
    base.update({
        "doi": data.get("DOI", ""),
        "url": data.get("url", ""),
        "publication": data.get("publicationTitle", "") or data.get("bookTitle", ""),
        "volume": data.get("volume", ""),
        "issue": data.get("issue", ""),
        "pages": data.get("pages", ""),
        "publisher": data.get("publisher", ""),
        "tags": [t.get("tag", "") for t in data.get("tags", [])],
        "collections": data.get("collections", []),
        "date_added": data.get("dateAdded", ""),
    })
    return base


EXCLUDE_TYPES = {"attachment"}


@mcp.tool()
def zotero_list_groups() -> list[dict]:
    """List all Zotero group libraries the user has access to."""
    groups = zot.groups()
    return [
        {
            "id": str(g["id"]),
            "name": g["data"]["name"],
            "description": g["data"].get("description", ""),
            "num_items": g["meta"].get("numItems", 0),
        }
        for g in groups
    ]


@mcp.tool()
def zotero_search(query: str, limit: int = 10, group_id: str | None = None) -> list[dict]:
    """Full-text search across the Zotero library. Pass group_id to search a group library."""
    z = _get_zot(group_id)
    items = z.items(q=query, limit=limit + 20)
    filtered = [i for i in items if i.get("data", {}).get("itemType") not in EXCLUDE_TYPES]
    return [_format_any(i) for i in filtered[:limit]]


@mcp.tool()
def zotero_get_item(item_key: str, group_id: str | None = None) -> dict:
    """Get full metadata for a single Zotero item by its key."""
    z = _get_zot(group_id)
    item = z.item(item_key)
    return _format_item_full(item)


@mcp.tool()
def zotero_list_collections(group_id: str | None = None) -> list[dict]:
    """List all collections in the Zotero library. Pass group_id to list a group library's collections."""
    z = _get_zot(group_id)
    collections = z.collections()
    return [
        {
            "key": c["data"]["key"],
            "name": c["data"]["name"],
            "item_count": c["meta"].get("numItems", 0),
        }
        for c in collections
    ]


@mcp.tool()
def zotero_get_collection_items(collection_key: str, limit: int = 20, group_id: str | None = None) -> list[dict]:
    """Get items within a specific Zotero collection. Pass group_id to fetch from a group library."""
    z = _get_zot(group_id)
    items = z.collection_items(collection_key, limit=limit + 20)
    filtered = [i for i in items if i.get("data", {}).get("itemType") not in EXCLUDE_TYPES]
    return [_format_any(i) for i in filtered[:limit]]


if __name__ == "__main__":
    mcp.run(transport="stdio")
