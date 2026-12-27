"""Real request logs: one line per request, written the moment it happens.

  logs/origin.log, logs/edge-LRU.log, logs/edge-Predictive.log, logs/replay.log

Line format (local time with milliseconds and UTC offset):
  2026-12-27T14:58:01.123+01:00 GET /object/12 200 HIT 0.031ms client=127.0.0.1

LOG_DIR changes the folder (default ./logs). Each file rotates at 10 MB and keeps 5 old copies, so a
long replay can't fill the disk. logs/ is git-ignored and docker-ignored: only you see it.
"""
from __future__ import annotations
import logging
import os
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path


class _Formatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        return datetime.fromtimestamp(record.created).astimezone().isoformat(timespec="milliseconds")


def get_logger(name: str) -> logging.Logger:
    """A logger that writes to LOG_DIR/<name>.log."""
    log = logging.getLogger(f"pcache.{name}")
    if log.handlers:
        return log
    folder = Path(os.environ.get("LOG_DIR", "logs"))
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(folder / f"{name}.log", maxBytes=10_000_000, backupCount=5)
    except OSError as e:  # never let logging stop the service: fall back to the console
        handler = logging.StreamHandler()
        logging.getLogger("uvicorn.error").warning("cannot write %s/%s.log (%s); logging to console", folder, name, e)
    handler.setFormatter(_Formatter("%(asctime)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    return log


def add_request_log(app, name: str) -> None:
    """Log every HTTP request the app answers: method, path, status, cache result, time taken, client."""
    log = get_logger(name)

    @app.middleware("http")
    async def request_log(request, call_next):
        start = time.perf_counter()
        status, cache = 500, "-"
        try:
            response = await call_next(request)
            status, cache = response.status_code, response.headers.get("X-Cache", "-")
            return response
        finally:
            ms = (time.perf_counter() - start) * 1000
            path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
            client = request.client.host if request.client else "-"
            log.info("%s %s %s %s %.3fms client=%s", request.method, path, status, cache, ms, client)
