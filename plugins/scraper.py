"""Shared asynchronous RSS and forum-thread scraper for TMV and TBL."""

from __future__ import annotations

import asyncio
import html
import logging
import time
from dataclasses import dataclass
from typing import Awaitable, Callable, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

import aiohttp
import feedparser
from bs4 import BeautifulSoup

from config import settings
from .database import db
from .state import runtime_state

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


@dataclass(frozen=True)
class ReleaseItem:
    title: str
    torrent_link: str
    magnet_url: str


def _magnet_display_name(magnet_url: str) -> str:
    try:
        params = parse_qs(urlparse(magnet_url).query)
        dn = params.get("dn")
        if dn and dn[0].strip():
            return unquote(dn[0]).strip()
    except Exception:
        pass
    return "Untitled Release"


def extract_releases_from_html(page_html: str) -> List[ReleaseItem]:
    """Safely extract (title, torrent_link, magnet_url) tuples without IndexError."""
    try:
        soup = BeautifulSoup(page_html, "lxml")
    except Exception:
        soup = BeautifulSoup(page_html, "html.parser")

    magnets: List[str] = []
    seen_magnets: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if href.lower().startswith("magnet:") and href not in seen_magnets:
            seen_magnets.add(href)
            magnets.append(href)

    torrents: List[tuple[str, str]] = []
    for anchor in soup.find_all("a", {"data-fileext": "torrent", "href": True}):
        href = str(anchor.get("href", "")).strip()
        if href:
            title = anchor.get_text(" ", strip=True) or "Untitled Release"
            torrents.append((title, href))

    items: List[ReleaseItem] = []
    for idx, magnet_url in enumerate(magnets):
        if idx < len(torrents):
            title, torrent_link = torrents[idx]
        else:
            title = _magnet_display_name(magnet_url)
            torrent_link = magnet_url
        items.append(ReleaseItem(title=title, torrent_link=torrent_link, magnet_url=magnet_url))
    return items


async def _fetch_text(
    session: aiohttp.ClientSession,
    url: str,
    retries: int = 3,
) -> Optional[str]:
    delay = 1.0
    for attempt in range(1, retries + 1):
        try:
            async with session.get(url, headers=DEFAULT_HEADERS) as resp:
                if resp.status == 200:
                    return await resp.text(errors="replace")
                logger.warning("HTTP %s fetching %s (attempt %d/%d)", resp.status, url, attempt, retries)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Fetch failed for %s (attempt %d/%d): %s", url, attempt, retries, exc)
        if attempt < retries:
            await asyncio.sleep(delay)
            delay *= 2
    return None


async def _send_with_floodwait(client, **kwargs):
    from pyrogram.enums import ParseMode
    from pyrogram.errors import FloodWait

    while True:
        try:
            return await client.send_message(parse_mode=ParseMode.HTML, **kwargs)
        except FloodWait as exc:
            wait_seconds = int(getattr(exc, "value", 5)) + 1
            logger.warning("Telegram FloodWait: sleeping %ds", wait_seconds)
            await asyncio.sleep(wait_seconds)


async def scrape_site(
    client,
    session: aiohttp.ClientSession,
    *,
    site_key: str,
    site_label: str,
    base_url: str,
    log_chat_id: Optional[int],
    exists_fn: Callable[[str, str, str], Awaitable[bool]],
    add_fn: Callable[[str, str, str], Awaitable[None]],
    format_log_message: Callable[[ReleaseItem], str],
) -> int:
    """Fetch a site's RSS feed, scrape new threads, and post new releases to Telegram."""
    status = runtime_state.sites[site_key]
    status.last_poll_ts = time.time()
    feed_url = base_url.rstrip("/") + "/index.php?/discover/all.xml/"

    xml_text = await _fetch_text(session, feed_url)
    if not xml_text:
        status.last_error = f"Failed to fetch RSS feed from {feed_url}"
        logger.error("[%s] %s", site_label, status.last_error)
        return 0

    feed = await asyncio.to_thread(feedparser.parse, xml_text)
    entries = list(feed.entries[: settings.max_entries])
    logger.info("[%s] Fetched %d RSS entries from %s", site_label, len(entries), feed_url)

    posted_count = 0
    for entry in entries:
        thread_url = getattr(entry, "link", None)
        if not thread_url:
            continue

        page_html = await _fetch_text(session, thread_url, retries=2)
        if not page_html:
            continue

        releases = extract_releases_from_html(page_html)
        for item in releases:
            try:
                if await exists_fn(item.title, item.torrent_link, item.magnet_url):
                    continue

                if log_chat_id is not None:
                    await _send_with_floodwait(
                        client,
                        chat_id=log_chat_id,
                        text=format_log_message(item),
                        disable_web_page_preview=True,
                    )

                if settings.group_id is not None:
                    safe_title = html.escape(item.title)
                    safe_link = html.escape(item.torrent_link)
                    msg = await _send_with_floodwait(
                        client,
                        chat_id=settings.group_id,
                        text=f"<b>{safe_link}\n\nFile Name : {safe_title}</b>",
                        disable_web_page_preview=True,
                    )
                    if settings.leech_command:
                        await _send_with_floodwait(
                            client,
                            chat_id=settings.group_id,
                            text=html.escape(settings.leech_command),
                            reply_to_message_id=msg.id,
                        )

                await add_fn(item.title, item.torrent_link, item.magnet_url)
                posted_count += 1
                status.posted_session += 1
                logger.info("[%s] Posted: %s", site_label, item.title)
                if settings.post_delay > 0:
                    await asyncio.sleep(settings.post_delay)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("[%s] Error posting '%s': %s", site_label, item.title, exc)

    status.last_success_ts = time.time()
    status.last_error = None
    return posted_count
