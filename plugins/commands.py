"""Admin Telegram commands for monitoring and controlling the RSS poller."""

from __future__ import annotations

import html
import logging
import time
from typing import Optional

from pyrogram import Client, filters
from pyrogram.enums import ParseMode
from pyrogram.types import Message

from config import settings
from .database import db
from .state import runtime_state

logger = logging.getLogger(__name__)


def _is_authorized(message: Message) -> bool:
    if message.outgoing:
        return True
    sender = message.from_user
    if sender is None:
        return False
    if settings.admin_ids:
        return sender.id in settings.admin_ids
    return False


def _format_duration(seconds: int) -> str:
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


def _format_ago(ts: Optional[float]) -> str:
    if ts is None:
        return "never"
    return f"{_format_duration(max(0, int(time.time() - ts)))} ago"


@Client.on_message(filters.command(["status", "rssstatus"]))
async def status_command(client: Client, message: Message) -> None:
    if not _is_authorized(message):
        return
    counts = await db.counts()
    tmv = runtime_state.sites["tmv"]
    tbl = runtime_state.sites["tbl"]
    state_label = "Paused" if runtime_state.paused else "Running"
    lines = [
        "<b>TMV &amp; TBL RSS Status</b>",
        f"State: <code>{state_label}</code>",
        f"Uptime: <code>{_format_duration(runtime_state.uptime_seconds())}</code>",
        f"Storage: <code>{html.escape(db.backend_name)}</code>",
        f"Poll interval: <code>{settings.poll_interval}s</code>",
        "",
        f"<b>TMV</b>: <code>{html.escape(settings.tmv_url)}</code>",
        f"  Saved: <code>{counts['tmv']}</code> · Session: <code>{tmv.posted_session}</code> · Last OK: <code>{_format_ago(tmv.last_success_ts)}</code>",
    ]
    if tmv.last_error:
        lines.append(f"  Last error: <code>{html.escape(tmv.last_error[:140])}</code>")
    lines.extend(
        [
            "",
            f"<b>TBL</b>: <code>{html.escape(settings.tbl_url)}</code>",
            f"  Saved: <code>{counts['tbl']}</code> · Session: <code>{tbl.posted_session}</code> · Last OK: <code>{_format_ago(tbl.last_success_ts)}</code>",
        ]
    )
    if tbl.last_error:
        lines.append(f"  Last error: <code>{html.escape(tbl.last_error[:140])}</code>")
    await message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML, disable_web_page_preview=True)


@Client.on_message(filters.command(["check", "rsscheck"]))
async def check_command(client: Client, message: Message) -> None:
    if not _is_authorized(message):
        return
    runtime_state.paused = False
    runtime_state.request_immediate_poll()
    await message.reply_text("Triggered an immediate RSS check.")


@Client.on_message(filters.command(["pause", "rsspause"]))
async def pause_command(client: Client, message: Message) -> None:
    if not _is_authorized(message):
        return
    runtime_state.paused = True
    await message.reply_text("RSS polling paused. Send /resume to continue.")


@Client.on_message(filters.command(["resume", "rssresume"]))
async def resume_command(client: Client, message: Message) -> None:
    if not _is_authorized(message):
        return
    runtime_state.paused = False
    runtime_state.request_immediate_poll()
    await message.reply_text("RSS polling resumed.")


@Client.on_message(filters.command("seturl"))
async def seturl_command(client: Client, message: Message) -> None:
    if not _is_authorized(message):
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3 or parts[1].lower() not in ("tmv", "tbl"):
        await message.reply_text(
            "Usage: <code>/seturl tmv https://new-domain.example/</code>\n"
            "or <code>/seturl tbl https://new-domain.example/</code>",
            parse_mode=ParseMode.HTML,
        )
        return
    site = parts[1].lower()
    try:
        updated = settings.set_site_url(site, parts[2])
    except ValueError as exc:
        await message.reply_text(str(exc))
        return
    logger.info("Updated %s URL to %s via Telegram command.", site.upper(), updated)
    await message.reply_text(
        f"Updated <b>{site.upper()}</b> URL to <code>{html.escape(updated)}</code>.",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )
