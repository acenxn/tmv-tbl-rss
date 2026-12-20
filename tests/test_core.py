"""Unit tests for config, SQLite fallback deduplication, and HTML release extraction."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from config import Settings, normalize_base_url
from plugins.database import Database, extract_info_hash
from plugins.scraper import extract_releases_from_html


def test_normalize_base_url():
    assert normalize_base_url("https://example.com") == "https://example.com/"
    assert normalize_base_url("example.com///") == "https://example.com/"
    assert normalize_base_url("  ") == ""


def test_settings_validation_reports_missing_vars():
    s = Settings(api_id=None, api_hash="", user_session="", bot_token="", tmv_log=None, tbl_log=None, group_id=None)
    with pytest.raises(RuntimeError) as exc:
        s.validate()
    msg = str(exc.value)
    assert "API_ID" in msg
    assert "API_HASH" in msg
    assert "USER_SESSION or BOT_TOKEN" in msg


def test_extract_info_hash():
    mag = "magnet:?xt=urn:btih:0123456789ABCDEF0123456789ABCDEF01234567&dn=Movie"
    assert extract_info_hash(mag) == "0123456789abcdef0123456789abcdef01234567"
    assert extract_info_hash("not-a-magnet") is None


def test_extract_releases_handles_mismatched_magnet_and_torrent_counts():
    sample_html = """
    <html><body>
      <a data-fileext="torrent" href="https://example.com/a.torrent">Movie A &amp; B [1080p]</a>
      <a href="magnet:?xt=urn:btih:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa&dn=MovieA">Magnet 1</a>
      <a href="magnet:?xt=urn:btih:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb&dn=Movie%20Only%20Magnet">Magnet 2</a>
    </body></html>
    """
    items = extract_releases_from_html(sample_html)
    assert len(items) == 2
    assert items[0].title == "Movie A & B [1080p]"
    assert items[0].torrent_link == "https://example.com/a.torrent"
    assert items[1].title == "Movie Only Magnet"
    assert items[1].torrent_link.startswith("magnet:")


def test_sqlite_fallback_deduplicates_by_info_hash(tmp_path: Path):
    async def _run():
        store = Database(uri="", sqlite_path=str(tmp_path / "test.db"))
        await store.init()
        mag_v1 = "magnet:?xt=urn:btih:1111111111111111111111111111111111111111&tr=udp://a"
        mag_v2 = "magnet:?xt=urn:btih:1111111111111111111111111111111111111111&tr=udp://b"

        assert not await store.is_tmv_exist("Movie", "https://example.com/1.torrent", mag_v1)
        await store.add_tmv("Movie", "https://example.com/1.torrent", mag_v1)
        # Different tracker query param, same info_hash -> still deduplicated
        assert await store.is_tmv_exist("Movie", "https://example.com/1.torrent", mag_v2)
        # Separate site namespace -> not deduplicated in TBL
        assert not await store.is_tbl_exist("Movie", "https://example.com/1.torrent", mag_v1)
        counts = await store.counts()
        assert counts == {"tmv": 1, "tbl": 0}
        await store.close()

    asyncio.run(_run())
