"""TamilMV RSS feed scraper."""

from __future__ import annotations

import html
from typing import Optional

import aiohttp

from config import settings
from .database import db
from .scraper import ReleaseItem, scrape_site


def _format_tmv_log(item: ReleaseItem) -> str:
    safe_title = html.escape(item.title)
    safe_link = html.escape(item.torrent_link)
    return f"<b>File Name : {safe_title}\n\n{safe_link}</b>"


async def tamilmv_rss(client, session: Optional[aiohttp.ClientSession] = None) -> int:
    """Scrape TamilMV RSS feed and post new items."""
    owns_session = session is None
    if owns_session:
        timeout = aiohttp.ClientTimeout(total=settings.request_timeout)
        session = aiohttp.ClientSession(timeout=timeout)
    try:
        return await scrape_site(
            client,
            session,
            site_key="tmv",
            site_label="TMV",
            base_url=settings.tmv_url,
            log_chat_id=settings.tmv_log,
            exists_fn=db.is_tmv_exist,
            add_fn=db.add_tmv,
            format_log_message=_format_tmv_log,
        )
    finally:
        if owns_session and session is not None:
            await session.close()
