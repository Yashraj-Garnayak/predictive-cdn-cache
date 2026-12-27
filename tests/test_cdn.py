"""Tests for the CDN replica: origin, edge cache service and the replay."""
import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pcache.cdn import origin
from pcache.cdn.edge import EdgeCache, cached_keys, create_app
from pcache.cdn.replay import run
from pcache.cdn.sizes import scaled
from pcache.policies import HybridCache, LRUCache, PredictiveCache


def fake_fetch(calls):
    def fetch(key):
        calls.append(key)
        return bytes(key + 1)  # object k is k+1 bytes
    return fetch


def test_scaled_sizes():
    assert scaled(166893, 1000) == 166
    assert scaled(10, 1000) == 1          # never zero bytes
    assert scaled(None, 1) == 1024        # unknown size gets the default
    assert scaled(float("nan"), 1024) == 1


def test_origin_serves_scaled_dummy_bytes(monkeypatch):
    monkeypatch.setenv("ORIGIN_DELAY_MS", "0")
    monkeypatch.setenv("ORIGIN_SCALE", "10")
    monkeypatch.setattr(origin, "sizes", lambda region: {7: 5000.0})
    c = TestClient(origin.app)
    assert c.get("/health").json()["role"] == "origin"
    r = c.get("/object/7")
    assert r.status_code == 200 and len(r.content) == 500
    assert len(c.get("/object/99").content) == 102   # unknown -> 1024 // 10


def test_edge_miss_then_hit_and_eviction():
    calls = []
    edge = EdgeCache(LRUCache(2), fake_fetch(calls))
    assert edge.get(1) == (bytes(2), False)
    assert edge.get(1) == (bytes(2), True)
    edge.get(2)
    edge.get(3)                       # evicts 1 (least recently used)
    assert set(edge.store) == {2, 3} == cached_keys(edge.policy)
    assert calls == [1, 2, 3]
    m = edge.metrics()
    assert (m["requests"], m["hits"], m["origin_fetches"], m["cached"]) == (4, 1, 3, 2)


def test_edge_prefetch_loads_from_origin_and_counts_as_hit():
    calls = []
    edge = EdgeCache(PredictiveCache(4, prefetch_fraction=0.5), fake_fetch(calls))
    assert edge.prefetch([10, 11, 12]) == 2          # budget = 2 uncached items
    assert set(edge.store) == {10, 11}
    assert edge.get(10)[1] is True
    assert edge.metrics()["origin_fetches"] == 2


def test_edge_hybrid_store_matches_policy():
    edge = EdgeCache(HybridCache(10, prefetch_fraction=0.2), fake_fetch([]))
    for k in (1, 2, 3):
        edge.get(k)
    edge.prefetch([1, 50, 51, 52])                    # 1 is already in the LRU part
    assert set(edge.store) == {1, 2, 3, 50, 51} == cached_keys(edge.policy)


def test_edge_service_endpoints():
    app = create_app(lambda: EdgeCache(LRUCache(5), fake_fetch([])))
    c = TestClient(app)
    assert c.get("/health").json()["policy"] == "LRU"
    assert c.get("/object/3").headers["X-Cache"] == "MISS"
    assert c.get("/object/3").headers["X-Cache"] == "HIT"
    assert c.post("/prefetch", json={"ids": [4]}).json() == {"fetched": 0}   # LRU ignores prefetch
    assert c.get("/metrics").json()["hit_rate"] == 0.5
    c.post("/reset", params={"keep_cache": True})
    assert c.get("/object/3").headers["X-Cache"] == "HIT"
    c.post("/reset")
    assert c.get("/object/3").headers["X-Cache"] == "MISS"


def test_edge_reports_origin_failure_as_502():
    def broken(key):
        raise httpx.ConnectError("down")
    c = TestClient(create_app(lambda: EdgeCache(LRUCache(5), broken)))
    assert c.get("/object/1").status_code == 502


def _two_edges():
    """An LRU and a Predictive edge behind one httpx client, routed by host name."""
    apps = {"lru": TestClient(create_app(lambda: EdgeCache(LRUCache(20), fake_fetch([])))),
            "pred": TestClient(create_app(lambda: EdgeCache(PredictiveCache(20), fake_fetch([]))))}

    def handler(request: httpx.Request) -> httpx.Response:
        r = apps[request.url.host].request(request.method, request.url.raw_path.decode(),
                                           content=request.content, headers=dict(request.headers))
        return httpx.Response(r.status_code, content=r.content, headers=r.headers)
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture
def traffic():
    rng = np.random.default_rng(1)
    rows = [("r", h, int(v), 1) for h in range(40) for v in rng.zipf(1.5, 200) % 300]
    return pd.DataFrame(rows, columns=["region", "hour", "video_id", "requests"]).groupby(
        ["region", "hour", "video_id"], as_index=False)["requests"].sum()


def test_replay_matches_in_memory_policies(traffic, tmp_path):
    out = tmp_path / "replay.csv"
    results = run(traffic, ["http://lru", "http://pred"], sample_frac=1.0, max_hours=5, warmup_hours=2,
                  client=_two_edges(), out=out)
    assert [m["policy"] for m in results] == ["LRU", "Predictive"]
    for m in results:
        assert m["requests"] > 0
        assert m["hit_rate"] == m["expected_hit_rate"]
    assert len(pd.read_csv(out)) == 5


def test_origin_does_not_keep_an_empty_size_table(monkeypatch):
    found = [{}, {7: 5000.0}]                       # data missing at first, mounted later
    calls = []
    monkeypatch.setattr(origin, "load_sizes", lambda region: calls.append(region) or found.pop(0))
    monkeypatch.setattr(origin, "_sizes", {})
    monkeypatch.setattr(origin, "_retry_at", {})
    assert origin.sizes("r") == {}
    assert origin.sizes("r") == {} and len(calls) == 1   # within 30 s: no re-read
    origin._retry_at["r"] = 0                            # pretend 30 s passed
    assert origin.sizes("r") == {7: 5000.0}              # retried, then kept
    assert origin.sizes("r") == {7: 5000.0} and len(calls) == 2


def test_edge_counts_stay_exact_under_parallel_requests():
    from concurrent.futures import ThreadPoolExecutor
    edge = EdgeCache(LRUCache(50), fake_fetch([]))
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(edge.get, [i % 100 for i in range(2000)]))
    m = edge.metrics()
    assert m["requests"] == 2000
    assert sum(edge.latency[k][0] for k in ("HIT", "MISS")) == 2000
    assert m["hits"] + m["origin_fetches"] == 2000


def test_every_request_is_logged(tmp_path, monkeypatch):
    monkeypatch.setenv("LOG_DIR", str(tmp_path))
    app = create_app(lambda: EdgeCache(LRUCache(5), fake_fetch([])), log_name="edge-test")
    c = TestClient(app)
    c.get("/object/3")
    c.get("/object/3")
    c.get("/metrics")
    lines = (tmp_path / "edge-test.log").read_text().splitlines()
    assert len(lines) == 3
    assert "GET /object/3 200 MISS" in lines[0] and "GET /object/3 200 HIT" in lines[1]
    assert "GET /metrics 200 -" in lines[2]


def test_logging_falls_back_to_console_if_folder_is_not_writable(tmp_path, monkeypatch):
    import logging
    from pcache.cdn.logs import get_logger
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    monkeypatch.setenv("LOG_DIR", str(blocked / "logs"))   # mkdir inside a file fails
    log = get_logger("unwritable-test")
    assert isinstance(log.handlers[0], logging.StreamHandler)
    log.info("still works")
