"""Application configuration with typed environment parsing and validation."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover - optional when env is injected directly
    pass


def _env_str(name: str, default: str = "") -> str:
    value = os.getenv(name)
    return value.strip() if value is not None else default


def _env_int(name: str, default: Optional[int] = None) -> Optional[int]:
    raw = _env_str(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got {raw!r}.") from exc


def _env_int_list(name: str) -> List[int]:
    raw = _env_str(name)
    if not raw:
        return []
    result: List[int] = []
    for part in raw.replace(";", ",").split(","):
        token = part.strip()
        if not token:
            continue
        try:
            result.append(int(token))
        except ValueError as exc:
            raise ValueError(
                f"Environment variable {name} contains non-integer ID {token!r}."
            ) from exc
    return result


def normalize_base_url(url: str) -> str:
    cleaned = url.strip()
    if not cleaned:
        return ""
    if not cleaned.startswith(("http://", "https://")):
        cleaned = "https://" + cleaned
    return cleaned.rstrip("/") + "/"


@dataclass
class Settings:
    # Telegram credentials
    api_id: Optional[int] = field(default_factory=lambda: _env_int("API_ID"))
    api_hash: str = field(default_factory=lambda: _env_str("API_HASH"))
    user_session: str = field(default_factory=lambda: _env_str("USER_SESSION"))
    bot_token: str = field(
        default_factory=lambda: _env_str("BOT_TOKEN") or _env_str("TELEGRAM_BOT_TOKEN")
    )

    # HTTP health server
    port: int = field(default_factory=lambda: _env_int("PORT", 8080) or 8080)

    # Storage (MongoDB optional; falls back to local SQLite if DATABASE_URL is empty)
    database_url: str = field(default_factory=lambda: _env_str("DATABASE_URL"))
    database_name: str = field(default_factory=lambda: _env_str("DATABASE_NAME", "tmv_tbl_rss"))
    sqlite_path: str = field(default_factory=lambda: _env_str("SQLITE_PATH", "rss_cache.db"))

    # Feed URLs & target chats
    tmv_url: str = field(
        default_factory=lambda: normalize_base_url(
            _env_str("TMV_URL", "https://www.1tamilmv.love/")
        )
    )
    tmv_log: Optional[int] = field(default_factory=lambda: _env_int("TMV_LOG"))

    tbl_url: str = field(
        default_factory=lambda: normalize_base_url(
            _env_str("TBL_URL", "https://www.1tamilblasters.earth/")
        )
    )
    tbl_log: Optional[int] = field(default_factory=lambda: _env_int("TBL_LOG"))

    group_id: Optional[int] = field(default_factory=lambda: _env_int("GROUP_ID"))

    # Scraping & posting controls
    poll_interval: int = field(default_factory=lambda: max(20, _env_int("POLL_INTERVAL", 120) or 120))
    max_entries: int = field(default_factory=lambda: max(1, min(100, _env_int("MAX_ENTRIES", 25) or 25)))
    request_timeout: int = field(default_factory=lambda: max(5, _env_int("REQUEST_TIMEOUT", 25) or 25))
    post_delay: float = field(default_factory=lambda: float(_env_str("POST_DELAY", "3") or "3"))
    leech_command: str = field(default_factory=lambda: _env_str("LEECH_COMMAND", "/qbleech"))
    admin_ids: List[int] = field(default_factory=lambda: _env_int_list("ADMIN_IDS"))
    log_level: str = field(default_factory=lambda: _env_str("LOG_LEVEL", "INFO").upper())

    def validate(self) -> None:
        missing: List[str] = []
        if not self.api_id:
            missing.append("API_ID")
        if not self.api_hash:
            missing.append("API_HASH")
        if not self.user_session and not self.bot_token:
            missing.append("USER_SESSION or BOT_TOKEN")
        if self.tmv_log is None and self.tbl_log is None and self.group_id is None:
            missing.append("at least one target chat (TMV_LOG, TBL_LOG, or GROUP_ID)")
        if missing:
            raise RuntimeError(
                "Missing required configuration: "
                + ", ".join(missing)
                + ". Copy .env.example to .env and fill in your credentials."
            )

    def get_site_url(self, site: str) -> str:
        return self.tmv_url if site == "tmv" else self.tbl_url

    def set_site_url(self, site: str, new_url: str) -> str:
        normalized = normalize_base_url(new_url)
        if not normalized:
            raise ValueError("URL cannot be empty.")
        if site == "tmv":
            self.tmv_url = normalized
        elif site == "tbl":
            self.tbl_url = normalized
        else:
            raise ValueError(f"Unknown site {site!r}. Expected 'tmv' or 'tbl'.")
        return normalized


settings = Settings()

# Backwards-compatible module-level exports
API_ID = settings.api_id
API_HASH = settings.api_hash
USER_SESSION = settings.user_session
BOT_TOKEN = settings.bot_token
PORT = settings.port
DATABASE_URL = settings.database_url
DATABASE_NAME = settings.database_name
TMV_URL = settings.tmv_url
TMV_LOG = settings.tmv_log
TBL_URL = settings.tbl_url
TBL_LOG = settings.tbl_log
GROUP_ID = settings.group_id
