"""The origin: holds every object and answers slowly, like a data centre far away.

Run:  uvicorn pcache.cdn.origin:app --port 8090
Env:  ORIGIN_REGION (default CDN-edge-eag), ORIGIN_SCALE (default 1000), ORIGIN_DELAY_MS (default 20)
      ORIGIN_REGION must match the region the replay uses (--region).

Files are not stored anywhere: each request gets zero bytes of the object's scaled size.
"""
from __future__ import annotations
import logging
import os
import time
from fastapi import FastAPI, Response
from .logs import add_request_log
from .sizes import load_sizes, scaled

log = logging.getLogger("uvicorn.error")
app = FastAPI(title="pcache origin")
add_request_log(app, "origin")
_sizes: dict[str, dict[int, float]] = {}
_retry_at: dict[str, float] = {}  # region -> when to look for sizes again after finding none
RETRY_SECONDS = 30


def settings() -> tuple[str, int, float]:
    return (os.environ.get("ORIGIN_REGION", "CDN-edge-eag"),
            int(os.environ.get("ORIGIN_SCALE", "1000")),
            float(os.environ.get("ORIGIN_DELAY_MS", "20")))


def sizes(region: str) -> dict[int, float]:
    """Loaded once per region. If none are found, look again at most every 30 s (a late data mount is
    picked up, but a wrong ORIGIN_REGION doesn't re-read the file on every request)."""
    if region not in _sizes:
        if time.monotonic() < _retry_at.get(region, 0):
            return {}
        found = load_sizes(region)
        if not found:
            _retry_at[region] = time.monotonic() + RETRY_SECONDS
            log.warning("no sizes found for %s; serving %d-byte defaults", region, 1024)
            return found
        log.info("loaded %d object sizes for %s", len(found), region)
        _sizes[region] = found
    return _sizes[region]


@app.get("/health")
def health() -> dict:
    region, scale, delay = settings()
    return {"status": "ok", "role": "origin", "region": region, "scale": scale, "delay_ms": delay,
            "objects": len(sizes(region))}


@app.get("/object/{video_id}")
def get_object(video_id: int) -> Response:
    region, scale, delay = settings()
    time.sleep(delay / 1000)  # the "far away" part
    body = bytes(scaled(sizes(region).get(video_id), scale))
    return Response(body, media_type="application/octet-stream", headers={"X-Served-By": "origin"})
