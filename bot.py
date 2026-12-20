"""TMV & TBL Telegram RSS Bot — async entrypoint."""

from __future__ import annotations

import asyncio
import logging
import signal
from typing import Optional

import aiohttp
from aiohttp import web
from pyrogram import Client

from config import settings
from plugins import omg_server
from plugins.database import db
from plugins.state import runtime_state
from plugins.tamilblasters import tamilblasters_rss
from plugins.tamilmv import tamilmv_rss

logging.basicConfig(
    level=getattr(logging, settings.log_level, logging.INFO),
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("tmv-tbl-rss")


def build_client() -> Client:
    kwargs = {
        "name": "tmv_tbl_rss",
        "api_id": settings.api_id,
        "api_hash": settings.api_hash,
        "plugins": {"root": "plugins"},
    }
    if settings.user_session:
        kwargs["session_string"] = settings.user_session
    elif settings.bot_token:
        kwargs["bot_token"] = settings.bot_token
    return Client(**kwargs)


async def start_health_server() -> Optional[web.AppRunner]:
    try:
        runner = web.AppRunner(await omg_server())
        await runner.setup()
        site = web.TCPSite(runner, "0.0.0.0", settings.port)
        await site.start()
        logger.info("Health server listening on http://0.0.0.0:%d/health", settings.port)
        return runner
    except OSError as exc:
        logger.warning("Could not bind health server on port %d: %s", settings.port, exc)
        return None


async def poll_loop(client: Client, stop_event: asyncio.Event) -> None:
    timeout = aiohttp.ClientTimeout(total=settings.request_timeout)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        while not stop_event.is_set():
            runtime_state.trigger_event.clear()
            if not runtime_state.paused:
                try:
                    logger.info("Starting TMV poll...")
                    await tamilmv_rss(client, session=session)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.exception("Unhandled error in TMV poll: %s", exc)

                if stop_event.is_set():
                    break

                try:
                    logger.info("Starting TBL poll...")
                    await tamilblasters_rss(client, session=session)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.exception("Unhandled error in TBL poll: %s", exc)

            # Wait for poll_interval, a manual /check trigger, or shutdown.
            wait_stop = asyncio.create_task(stop_event.wait())
            wait_trigger = asyncio.create_task(runtime_state.trigger_event.wait())
            try:
                await asyncio.wait(
                    {wait_stop, wait_trigger},
                    timeout=settings.poll_interval,
                    return_when=asyncio.FIRST_COMPLETED,
                )
            finally:
                for task in (wait_stop, wait_trigger):
                    if not task.done():
                        task.cancel()


async def run_app() -> None:
    settings.validate()
    await db.init()

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass

    client = build_client()
    runner = await start_health_server()
    poller_task: Optional[asyncio.Task] = None

    try:
        await client.start()
        me = await client.get_me()
        runtime_state.username = me.username or str(me.id)
        logger.info("Started RSS bot as @%s (storage: %s)", runtime_state.username, db.backend_name)

        poller_task = asyncio.create_task(poll_loop(client, stop_event), name="rss-poller")
        await stop_event.wait()
    finally:
        logger.info("Shutting down TMV & TBL RSS bot...")
        stop_event.set()
        if poller_task is not None:
            poller_task.cancel()
            try:
                await poller_task
            except asyncio.CancelledError:
                pass
        try:
            if client.is_connected:
                await client.stop()
        except Exception as exc:
            logger.warning("Error stopping Telegram client: %s", exc)
        if runner is not None:
            await runner.cleanup()
        await db.close()
        logger.info("Shutdown complete.")


if __name__ == "__main__":
    asyncio.run(run_app())
