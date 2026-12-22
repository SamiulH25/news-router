"""The feeds a person follows: outlets from the catalog, and feeds they added themselves.

An added feed is private. Only its followers see it, and its articles never enter the public
stories, so nobody can put words on the front page by adding a feed.
"""

from collections.abc import Iterable
from xml.etree.ElementTree import Element, SubElement, tostring

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, fromstring
from fastapi import HTTPException
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from newsrouter.ingest.discover import BadAddress, Found, clean_address
from newsrouter.models import Follow, Source

MAX_FEEDS = 200


async def follow(db: AsyncSession, user_id: int, source_ids: Iterable[int]) -> int:
    """Returns how many were new."""
    ids = set(source_ids)
    if not ids:
        return 0
    # Serialises one person's additions, so the limit cannot be passed by asking twice at once.
    await db.execute(text("SELECT 1 FROM users WHERE id = :id FOR UPDATE"), {"id": user_id})
    added = await db.scalars(
        insert(Follow)
        .values([{"user_id": user_id, "source_id": id_} for id_ in sorted(ids)])
        .on_conflict_do_nothing()
        .returning(Follow.source_id)
    )
    new = len(added.all())
    count = await db.scalar(
        select(func.count()).select_from(Follow).where(Follow.user_id == user_id)
    )
    if count > MAX_FEEDS:
        raise HTTPException(422, f"You can follow at most {MAX_FEEDS} feeds")
    return new


async def add_private(db: AsyncSession, feeds: Iterable[Found]) -> list[int]:
    """Ids of the sources with these addresses, adding the unknown ones as private."""
    by_url = {feed.url: feed for feed in feeds}
    if not by_url:
        return []
    await db.execute(
        insert(Source)
        .values(
            [
                {"url": f.url, "title": f.title[:200], "site_url": f.site_url, "shared": False}
                for f in sorted(by_url.values(), key=lambda f: f.url)
            ]
        )
        .on_conflict_do_nothing(index_elements=[Source.url])
    )
    return list(await db.scalars(select(Source.id).where(Source.url.in_(by_url))))


async def unfollow(db: AsyncSession, user_id: int, source_id: int) -> None:
    await db.execute(delete(Follow).where(Follow.user_id == user_id, Follow.source_id == source_id))
    await remove_unfollowed(db)


async def remove_unfollowed(db: AsyncSession) -> None:
    """Private feeds nobody follows are deleted with their articles."""
    await db.execute(
        delete(Source).where(
            ~Source.shared, ~select(Follow).where(Follow.source_id == Source.id).exists()
        )
    )


def read_opml(body: bytes) -> list[Found]:
    try:
        root = fromstring(body, forbid_dtd=True)
    except (ParseError, DefusedXmlException, ValueError, LookupError) as exc:
        raise HTTPException(422, "That is not an OPML file") from exc
    found = {}
    for outline in root.iter("outline"):
        try:
            url = clean_address(outline.get("xmlUrl") or "")
        except BadAddress:
            continue
        title = outline.get("title") or outline.get("text") or url
        found.setdefault(url, Found(url, _storable(title), None))
    if not found:
        raise HTTPException(422, "No feeds were found in that file")
    if len(found) > MAX_FEEDS:
        raise HTTPException(422, f"That file has more than {MAX_FEEDS} feeds")
    return list(found.values())


def _storable(value: str) -> str:
    return " ".join(value.replace("\x00", "").split())


def write_opml(sources: Iterable[Source]) -> bytes:
    root = Element("opml", version="2.0")
    SubElement(SubElement(root, "head"), "title").text = "News Router feeds"
    body = SubElement(root, "body")
    for source in sources:
        attributes = {"type": "rss", "text": source.title, "xmlUrl": source.url}
        if source.site_url:
            attributes["htmlUrl"] = source.site_url
        SubElement(body, "outline", attributes)
    return tostring(root, encoding="utf-8", xml_declaration=True)
