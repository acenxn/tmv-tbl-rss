<h3 align="center">TMV &amp; TBL Telegram RSS Bot</h3>

<p align="center">
  <img src="https://i.ibb.co/JNHdsK6/photo-2025-05-01-09-28-02-7506370173499080728.jpg" alt="TMV and TBL RSS">
</p>

An asynchronous Python 3.12+ Telegram RSS monitor for TMV &amp; TBL feeds with automatic deduplication, Telegram `FloodWait` handling, live domain updates, and a built-in `/health` endpoint.

---

### Features
- **Fully async HTTP (`aiohttp`)** with timeouts, retries, and exponential backoff (no event-loop blocking).
- **Safe HTML scraping** with HTML escaping and resilient magnet/torrent pairing.
- **Dual storage backend:** uses **MongoDB** when `DATABASE_URL` is set (`TamilMV_List` &amp; `TamilBlaster_List` collections with automatic indexes) and falls back to **local SQLite** when unset.
- **Admin Telegram commands:**
  - `/status` — uptime, storage backend, feed URLs, posted counts, and last error
  - `/check` — trigger an immediate RSS poll
  - `/pause` / `/resume` — pause or resume background polling
  - `/seturl tmv <url>` or `/seturl tbl <url>` — update feed base URLs live without restarting
- **Health endpoint:** `GET /health` returns JSON status for Docker, Render, Koyeb, or uptime monitors.

---

### Quick Start

1. Copy `.env.example` to `.env` and fill in your credentials:
   ```bash
   cp .env.example .env
   ```
2. Install dependencies and run:
   ```bash
   pip install -r requirements.txt
   python bot.py
   ```

### Docker
```bash
docker build -t tmv-tbl-rss .
docker run --env-file .env -p 8080:8080 tmv-tbl-rss
```

### Configuration
| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `API_ID` | Yes | — | Telegram API ID |
| `API_HASH` | Yes | — | Telegram API Hash |
| `USER_SESSION` or `BOT_TOKEN` | Yes | — | Pyrogram/Pyrofork session string or bot token |
| `TMV_LOG` / `TBL_LOG` / `GROUP_ID` | At least one | — | Target Telegram chat IDs |
| `TMV_URL` / `TBL_URL` | No | Built-in defaults | Feed base URLs |
| `DATABASE_URL` | No | *(empty → SQLite)* | MongoDB URI |
| `DATABASE_NAME` | No | `tmv_tbl_rss` | MongoDB database name |
| `POLL_INTERVAL` | No | `120` | Seconds between RSS polls |
| `MAX_ENTRIES` | No | `25` | Max RSS entries inspected per poll |
| `LEECH_COMMAND` | No | `/qbleech` | Reply command sent in `GROUP_ID` (leave blank to disable) |
| `ADMIN_IDS` | No | *(outgoing only)* | Comma-separated Telegram user IDs allowed to run admin commands |
| `PORT` | No | `8080` | HTTP healthcheck server port |
