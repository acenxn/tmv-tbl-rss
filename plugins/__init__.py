"""Web healthcheck server and plugin package exports."""

from __future__ import annotations

from aiohttp import web

from config import settings
from .database import db
from .state import runtime_state

routes = web.RouteTableDef()


@routes.get("/", allow_head=True)
async def root_route_handler(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "service": "tmv-tbl-rss"})


@routes.get("/health", allow_head=True)
async def health_route_handler(request: web.Request) -> web.Response:
    tmv = runtime_state.sites["tmv"]
    tbl = runtime_state.sites["tbl"]
    return web.json_response(
        {
            "status": "paused" if runtime_state.paused else "running",
            "uptime_seconds": runtime_state.uptime_seconds(),
            "storage": db.backend_name,
            "username": runtime_state.username,
            "poll_interval": settings.poll_interval,
            "feeds": {
                "tmv": {
                    "url": settings.tmv_url,
                    "posted_session": tmv.posted_session,
                    "last_poll_ts": tmv.last_poll_ts,
                    "last_success_ts": tmv.last_success_ts,
                    "last_error": tmv.last_error,
                },
                "tbl": {
                    "url": settings.tbl_url,
                    "posted_session": tbl.posted_session,
                    "last_poll_ts": tbl.last_poll_ts,
                    "last_success_ts": tbl.last_success_ts,
                    "last_error": tbl.last_error,
                },
            },
        }
    )


async def omg_server() -> web.Application:
    web_app = web.Application(client_max_size=30_000_000)
    web_app.add_routes(routes)
    return web_app
