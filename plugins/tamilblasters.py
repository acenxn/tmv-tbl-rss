"""TamilBlasters RSS feed scraper."""

from __future__ import annotations

import html
from typing import Optional

import aiohttp

from config import settings
from .database import db
from .scraper import ReleaseItem, scrape_site


def _format_tbl_log(item: ReleaseItem) -> str:
    safe_title = html.escape(item.title)
    safe_link = html.escape(item.torrent_link)
    prefix = f"{html.escape(settings.leech_command)} " if settings.leech_command else ""
    return f"<b>{prefix}{safe_link}\n\nFile Name :- {safe_title}</b>"


async def tamilblasters_rss(client, session: Optional[aiohttp.ClientSession] = None) -> int:
    """Scrape TamilBlasters RSS feed and post new items."""
    owns_session = session is None
    if owns_session:
        timeout = aiohttp.ClientTimeout(total=settings.request_timeout)
        session = aiohttp.ClientSession(timeout=timeout)
    try:
        return await scrape_site(
            client,
            session,
            site_key="tbl",
            site_label="TBL",
            base_url=settings.tbl_url,
            log_chat_id=settings.tbl_log,
            exists_fn=db.is_tbl_exist,
            add_fn=db.add_tbl,
            format_log_message=_format_tbl_log,
        )
    finally:
        if owns_session and session is not None:
            await session.close()
