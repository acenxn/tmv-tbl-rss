"""Shared runtime state for the RSS poller, admin commands, and /health endpoint."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Dict, Optional


@dataclass
class SiteStatus:
    last_poll_ts: Optional[float] = None
    last_success_ts: Optional[float] = None
    last_error: Optional[str] = None
    posted_session: int = 0


@dataclass
class RuntimeState:
    started_at: float = field(default_factory=time.time)
    paused: bool = False
    username: Optional[str] = None
    sites: Dict[str, SiteStatus] = field(
        default_factory=lambda: {"tmv": SiteStatus(), "tbl": SiteStatus()}
    )
    trigger_event: asyncio.Event = field(default_factory=asyncio.Event)

    def uptime_seconds(self) -> int:
        return max(0, int(time.time() - self.started_at))

    def request_immediate_poll(self) -> None:
        self.trigger_event.set()


runtime_state = RuntimeState()
