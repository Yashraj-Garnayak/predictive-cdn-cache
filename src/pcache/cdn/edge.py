"""The edge cache: keeps a small number of objects close to users.

Run:  uvicorn pcache.cdn.edge:app --port 8081
Env:  ORIGIN_URL (default http://localhost:8090), CACHE_POLICY (LRU | Predictive | Hybrid, default LRU),
      CACHE_CAPACITY (default 200)

The decision "keep or evict" is made by the same policy classes the simulator uses (pcache.policies),
so the service and the simulation always agree. This file only adds the real part: bytes in memory,
fetched from the origin on a miss.

Endpoints:
  GET  /object/{id}  the object; header X-Cache: HIT or MISS
  POST /prefetch     {"ids": [...]} ranked best first; loads them from the origin ahead of demand
  GET  /metrics      hits, requests, hit rates, average latency, origin fetches
  POST /reset        clears counters (and the cache too unless ?keep_cache=true)
  GET  /health
"""
from __future__ import annotations
import os
import threading
import time
import httpx
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel
from .logs import add_request_log
from pcache.policies import CachePolicy, HybridCache, LFUCache, LRUCache, PredictiveCache

POLICIES = {"LRU": LRUCache, "LFU": LFUCache, "Predictive": PredictiveCache, "Hybrid": HybridCache}


def cached_keys(policy: CachePolicy) -> set[int]:
    """Which objects the policy currently says are in the cache."""
    if isinstance(policy, HybridCache):
        return set(policy._lru._store) | policy._hot
    return set(policy._store)


class EdgeCache:
    """A policy plus the actual bytes. `fetch(id) -> bytes` gets an object from the origin."""

    def __init__(self, policy: CachePolicy, fetch):
        self.policy = policy
        self.fetch = fetch
        self.store: dict[int, bytes] = {}
        self.lock = threading.RLock()  # FastAPI runs requests in threads; one change at a time
        self.reset_counters()

    def reset_counters(self) -> None:
        with self.lock:
            p = self.policy
            p.hits = p.requests = p.bytes_hit = p.bytes_requested = 0
            self.origin_fetches = 0
            self.latency = {"HIT": [0, 0.0], "MISS": [0, 0.0]}  # count, total seconds

    def _from_origin(self, key: int) -> bytes:
        self.origin_fetches += 1
        return self.fetch(key)

    def _sync(self) -> None:
        """Make the stored bytes match the policy: drop what it evicted."""
        keep = cached_keys(self.policy)
        for k in [k for k in self.store if k not in keep]:
            del self.store[k]

    def get(self, key: int) -> tuple[bytes, bool]:
        start = time.perf_counter()
        with self.lock:
            data = self.store.get(key)
            if data is None:
                data = self._from_origin(key)
            hit = self.policy.request(key, len(data))
            if key in cached_keys(self.policy):
                self.store[key] = data
            self._sync()
            kind = "HIT" if hit else "MISS"
            self.latency[kind][0] += 1
            self.latency[kind][1] += time.perf_counter() - start
        return data, hit

    def prefetch(self, keys: list[int]) -> int:
        """Load ranked keys ahead of demand; returns how many were fetched from the origin."""
        with self.lock:
            self.policy.prefetch(keys)
            missing = [k for k in cached_keys(self.policy) if k not in self.store]
            for k in missing:
                self.store[k] = self._from_origin(k)
            self._sync()
        return len(missing)

    def metrics(self) -> dict:
        p = self.policy

        def avg_ms(kind: str) -> float:
            n, total = self.latency[kind]
            return round(1000 * total / n, 3) if n else 0.0
        with self.lock:
            return {"policy": p.name, "capacity": p.capacity, "cached": len(self.store),
                    "requests": p.requests, "hits": p.hits, "hit_rate": round(p.hit_rate, 4),
                    "byte_hit_rate": round(p.byte_hit_rate, 4), "origin_fetches": self.origin_fetches,
                    "avg_hit_ms": avg_ms("HIT"), "avg_miss_ms": avg_ms("MISS")}


_client = httpx.Client(timeout=10)  # one connection pool for the whole process, reused across /reset


def make_cache() -> EdgeCache:
    name = os.environ.get("CACHE_POLICY", "LRU")
    if name not in POLICIES:
        raise ValueError(f"CACHE_POLICY must be one of {', '.join(POLICIES)}, not {name!r}")
    origin = os.environ.get("ORIGIN_URL", "http://localhost:8090").rstrip("/")

    def fetch(key: int) -> bytes:
        r = _client.get(f"{origin}/object/{key}")
        r.raise_for_status()
        return r.content
    return EdgeCache(POLICIES[name](int(os.environ.get("CACHE_CAPACITY", "200"))), fetch)


class PrefetchBody(BaseModel):
    ids: list[int]


def create_app(make=make_cache, log_name: str | None = None) -> FastAPI:
    """One edge service. `make()` builds its EdgeCache (tests pass a fake origin).
    Every request is logged to logs/<log_name>.log (default edge-<CACHE_POLICY>)."""
    app = FastAPI(title="pcache edge")
    add_request_log(app, log_name or f"edge-{os.environ.get('CACHE_POLICY', 'LRU')}")
    state: dict[str, EdgeCache] = {}

    def cache() -> EdgeCache:
        if "cache" not in state:
            state["cache"] = make()
        return state["cache"]

    @app.get("/health")
    def health() -> dict:
        c = cache()
        return {"status": "ok", "role": "edge", "policy": c.policy.name, "capacity": c.policy.capacity}

    @app.get("/object/{video_id}")
    def get_object(video_id: int) -> Response:
        try:
            data, hit = cache().get(video_id)
        except httpx.HTTPError as e:
            raise HTTPException(502, f"origin unavailable: {e}") from e
        return Response(data, media_type="application/octet-stream",
                        headers={"X-Cache": "HIT" if hit else "MISS"})

    @app.post("/prefetch")
    def prefetch(body: PrefetchBody) -> dict:
        try:
            return {"fetched": cache().prefetch(body.ids)}
        except httpx.HTTPError as e:
            raise HTTPException(502, f"origin unavailable: {e}") from e

    @app.get("/metrics")
    def metrics() -> dict:
        return cache().metrics()

    @app.post("/reset")
    def reset(keep_cache: bool = False) -> dict:
        if keep_cache:
            cache().reset_counters()
        else:
            state["cache"] = make()
        return {"status": "reset", "kept_cache": keep_cache}

    return app


app = create_app()
