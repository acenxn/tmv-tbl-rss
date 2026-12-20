"""Dual-backend deduplication store (MongoDB with automatic SQLite fallback)."""

from __future__ import annotations

import asyncio
import datetime
import logging
import re
import sqlite3
from pathlib import Path
from typing import Dict, Optional

from config import settings

logger = logging.getLogger(__name__)

_BTIH_RE = re.compile(r"xt=urn:btih:([A-Fa-f0-9]{40}|[A-Za-z2-7]{32})", re.IGNORECASE)


def extract_info_hash(magnet_url: str) -> Optional[str]:
    """Return the normalized lowercase BitTorrent info-hash if present."""
    match = _BTIH_RE.search(magnet_url or "")
    return match.group(1).lower() if match else None


class _SQLiteBackend:
    """Zero-config local SQLite store used when DATABASE_URL is not configured."""

    def __init__(self, path: str) -> None:
        self._path = str(Path(path))
        self._lock = asyncio.Lock()

    async def init(self) -> None:
        await asyncio.to_thread(self._init_sync)

    def _init_sync(self) -> None:
        with sqlite3.connect(self._path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS rss_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    site TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    torrent_link TEXT NOT NULL,
                    magnet_url TEXT NOT NULL,
                    info_hash TEXT,
                    upload_date TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_rss_site_magnet ON rss_items(site, magnet_url)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_rss_site_hash ON rss_items(site, info_hash)"
            )
            conn.commit()

    async def exists(self, site: str, magnet_url: str) -> bool:
        info_hash = extract_info_hash(magnet_url)
        async with self._lock:
            return await asyncio.to_thread(self._exists_sync, site, magnet_url, info_hash)

    def _exists_sync(self, site: str, magnet_url: str, info_hash: Optional[str]) -> bool:
        with sqlite3.connect(self._path) as conn:
            if info_hash:
                row = conn.execute(
                    "SELECT 1 FROM rss_items WHERE site = ? AND (info_hash = ? OR magnet_url = ?) LIMIT 1",
                    (site, info_hash, magnet_url),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT 1 FROM rss_items WHERE site = ? AND magnet_url = ? LIMIT 1",
                    (site, magnet_url),
                ).fetchone()
            return row is not None

    async def add(self, site: str, name: str, link: str, magnet_url: str) -> None:
        info_hash = extract_info_hash(magnet_url)
        today = datetime.date.today().isoformat()
        async with self._lock:
            await asyncio.to_thread(
                self._add_sync, site, name, link, magnet_url, info_hash, today
            )

    def _add_sync(
        self,
        site: str,
        name: str,
        link: str,
        magnet_url: str,
        info_hash: Optional[str],
        today: str,
    ) -> None:
        with sqlite3.connect(self._path) as conn:
            conn.execute(
                """
                INSERT INTO rss_items (site, file_name, torrent_link, magnet_url, info_hash, upload_date)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (site, name, link, magnet_url, info_hash, today),
            )
            conn.commit()

    async def counts(self) -> Dict[str, int]:
        async with self._lock:
            return await asyncio.to_thread(self._counts_sync)

    def _counts_sync(self) -> Dict[str, int]:
        with sqlite3.connect(self._path) as conn:
            rows = conn.execute(
                "SELECT site, COUNT(*) FROM rss_items GROUP BY site"
            ).fetchall()
            result = {"tmv": 0, "tbl": 0}
            for site, count in rows:
                result[site] = int(count)
            return result

    async def close(self) -> None:
        return None


class _MongoBackend:
    """MongoDB backend preserving existing TamilMV_List and TamilBlaster_List collections."""

    def __init__(self, uri: str, database_name: str) -> None:
        import motor.motor_asyncio

        self._client = motor.motor_asyncio.AsyncIOMotorClient(uri)
        self._db = self._client[database_name]
        self._collections = {
            "tmv": self._db.TamilMV_List,
            "tbl": self._db.TamilBlaster_List,
        }

    async def init(self) -> None:
        for collection in self._collections.values():
            await collection.create_index("magnet_url")
            await collection.create_index("info_hash")

    async def exists(self, site: str, magnet_url: str) -> bool:
        collection = self._collections[site]
        info_hash = extract_info_hash(magnet_url)
        query = (
            {"$or": [{"info_hash": info_hash}, {"magnet_url": magnet_url}]}
            if info_hash
            else {"magnet_url": magnet_url}
        )
        doc = await collection.find_one(query, {"_id": 1})
        return doc is not None

    async def add(self, site: str, name: str, link: str, magnet_url: str) -> None:
        collection = self._collections[site]
        doc = {
            "FileName": name,
            "magnet_link": link,
            "magnet_url": magnet_url,
            "info_hash": extract_info_hash(magnet_url),
            "upload_date": datetime.date.today().isoformat(),
        }
        await collection.insert_one(doc)

    async def counts(self) -> Dict[str, int]:
        return {
            "tmv": await self._collections["tmv"].count_documents({}),
            "tbl": await self._collections["tbl"].count_documents({}),
        }

    async def close(self) -> None:
        self._client.close()


class Database:
    """Facade selecting MongoDB when DATABASE_URL is set, otherwise local SQLite."""

    def __init__(
        self,
        uri: Optional[str] = None,
        database_name: Optional[str] = None,
        sqlite_path: Optional[str] = None,
    ) -> None:
        self._uri = uri if uri is not None else settings.database_url
        self._database_name = database_name or settings.database_name
        self._sqlite_path = sqlite_path or settings.sqlite_path
        self._backend: Optional[object] = None
        self.backend_name: str = "uninitialized"

    async def init(self) -> None:
        if self._backend is not None:
            return
        if self._uri:
            try:
                backend = _MongoBackend(self._uri, self._database_name)
                await backend.init()
                self._backend = backend
                self.backend_name = "mongodb"
                logger.info("Connected to MongoDB database '%s'.", self._database_name)
                return
            except Exception as exc:
                logger.warning(
                    "MongoDB unavailable (%s); falling back to local SQLite at %s.",
                    exc,
                    self._sqlite_path,
                )
        sqlite_backend = _SQLiteBackend(self._sqlite_path)
        await sqlite_backend.init()
        self._backend = sqlite_backend
        self.backend_name = f"sqlite ({self._sqlite_path})"
        logger.info("Using local SQLite storage at '%s'.", self._sqlite_path)

    async def _ensure_backend(self):
        if self._backend is None:
            await self.init()
        return self._backend

    # TMV helpers (backwards-compatible signatures)
    async def add_tmv(self, name: str, link: str, url: str) -> None:
        backend = await self._ensure_backend()
        await backend.add("tmv", name, link, url)

    async def is_tmv_exist(self, name: str, link: str, url: str) -> bool:
        backend = await self._ensure_backend()
        return await backend.exists("tmv", url)

    # TBL helpers (backwards-compatible signatures)
    async def add_tbl(self, name: str, link: str, url: str) -> None:
        backend = await self._ensure_backend()
        await backend.add("tbl", name, link, url)

    async def is_tbl_exist(self, name: str, link: str, url: str) -> bool:
        backend = await self._ensure_backend()
        return await backend.exists("tbl", url)

    async def counts(self) -> Dict[str, int]:
        backend = await self._ensure_backend()
        return await backend.counts()

    async def close(self) -> None:
        if self._backend is not None:
            await self._backend.close()
            self._backend = None


db = Database()
