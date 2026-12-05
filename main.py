import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI

TARGET_URL = "https://windzer007.alwaysdata.net/"
INTERVAL_SECONDS = 60
TIMEZONE = "Asia/Kolkata"  # UTC+5:30, any IANA name works
TIME_FORMAT = "%d %b %Y, %I:%M:%S %p %Z"  # 04 Dec 2026, 05:11:35 AM UTC

# Browser-like headers (HTTP/2 ":pseudo" headers are set by the library)
BROWSER_HEADERS = {
    "cache-control": "max-age=0",
    "sec-ch-ua": '"Chromium";v="158", "Not.A/Brand";v="24", "Google Chrome";v="158"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "upgrade-insecure-requests": "1",
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
    ),
    "accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,"
        "image/avif,image/webp,image/apng,*/*;q=0.8,"
        "application/signed-exchange;v=b3;q=0.7"
    ),
    "sec-fetch-site": "cross-site",
    "sec-fetch-mode": "navigate",
    "sec-fetch-user": "?1",
    "sec-fetch-dest": "document",
    "accept-encoding": "gzip, deflate",  # br/zstd need extra libraries to decode
    "accept-language": "en-US,en;q=0.9",
    "priority": "u=0, i",
}

state = {
    "times_called": 0,
    "last_called": None,
    "last_status": None,
    "last_error": None,
}


async def ping_loop():
    async with httpx.AsyncClient(timeout=15) as client:
        while True:
            try:
                response = await client.get(TARGET_URL, headers=BROWSER_HEADERS)
                state["last_status"] = response.status_code
                state["last_error"] = None
            except Exception as exc:
                state["last_status"] = None
                state["last_error"] = f"{type(exc).__name__}: {exc}"
            finally:
                state["times_called"] += 1
                state["last_called"] = datetime.now(ZoneInfo(TIMEZONE)).strftime(
                    TIME_FORMAT
                )
            await asyncio.sleep(INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(ping_loop())
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def root():
    return {
        "target": TARGET_URL,
        "times_called": state["times_called"],
        "last_called": state["last_called"],
        "last_status": state["last_status"],
        "last_error": state["last_error"],
    }
