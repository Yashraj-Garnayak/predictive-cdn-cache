"""Replay real Meta traffic against running edge caches and compare them.

  pcache-cdn --region CDN-edge-eag --edge http://localhost:8081 --edge http://localhost:8082

What it does, hour by hour (simulated hours, not real ones):
  1. trains the popularity model on the first half of the hours (same as the simulator)
  2. for each test hour: predicts the hot objects and POSTs them to every Predictive/Hybrid edge (the "hourly job")
  3. sends a sample of that hour's real requests to every edge
  4. at the end prints each edge's hit rate and latency, and writes reports/cdn/replay_<region>.csv

It also runs the same policies in memory on the same requests ("expected"). The service must match
them exactly; if not, the edge service has a bug. Exit code 1 in that case, so Jenkins fails the build.
"""
from __future__ import annotations
import argparse
import csv
import os
import sys
from pathlib import Path
import httpx
import numpy as np
from pcache.data import load_csv_region
from pcache.features import hourly_counts
from pcache.model import PopularityModel
from pcache.simulator import hour_requests
from .edge import POLICIES
from .logs import get_logger

PREFETCHING = {"Predictive", "Hybrid"}


def load_region(region: str):
    if os.environ.get("PGHOST"):
        from pcache import db
        return db.load_region(region)
    return load_csv_region(os.environ.get("PCACHE_CSV", "data/requests_hourly.csv"), region)


def sample(vids: np.ndarray, fraction: float, rng: np.random.Generator) -> np.ndarray:
    return vids if fraction >= 1 else vids[rng.random(len(vids)) < fraction]


def run(df, edges: list[str], *, sample_frac: float = 0.01, max_hours: int = 24, warmup_hours: int = 3,
        seed: int = 0, client: httpx.Client | None = None, out: Path | None = None) -> list[dict]:
    """Replay `df` (one region, hourly counts) against `edges`; returns each edge's final metrics plus
    `expected_hit_rate` from the in-memory policy."""
    client = client or httpx.Client(timeout=30)
    info = {}
    for url in edges:
        h = client.get(f"{url}/health").raise_for_status().json()
        info[url] = (h["policy"], h["capacity"])
        client.post(f"{url}/reset").raise_for_status()
    local = {url: POLICIES[p](c) for url, (p, c) in info.items()}

    hours = sorted(int(h) for h in df["hour"].unique())
    split = hours[int(len(hours) * 0.5)]
    counts = hourly_counts(df)
    log = get_logger("replay")
    log.info("start edges=%s sample=%s max_hours=%s warmup_hours=%s seed=%s", edges, sample_frac, max_hours,
             warmup_hours, seed)
    log.info("training model on hours %s..%s", hours[0] + 6, split - 1)
    print(f"training model on hours {hours[0] + 6}..{split - 1}", flush=True)
    model = PopularityModel().fit(counts, range(hours[0] + 6, split))
    rng = np.random.default_rng(seed)
    groups = dict(tuple(df.groupby("hour", sort=True)))
    warmup = [h for h in hours if split - warmup_hours <= h < split]
    test = [h for h in hours if h >= split][:max_hours]
    rows = []

    def send(vids):
        for vid in vids.tolist():
            for url in edges:
                client.get(f"{url}/object/{vid}").raise_for_status()
                local[url].request(vid)

    for h in warmup:
        send(sample(hour_requests(groups[h], rng), sample_frac, rng))
    for url in edges:
        client.post(f"{url}/reset", params={"keep_cache": True}).raise_for_status()
        p = local[url]
        p.hits = p.requests = p.bytes_hit = p.bytes_requested = 0

    for h in test:
        ranked = [int(v) for v in model.predict(counts, h).sort_values(ascending=False).index]
        for url, (policy, capacity) in info.items():
            if policy in PREFETCHING:
                picks = ranked[: 2 * capacity]
                r = client.post(f"{url}/prefetch", json={"ids": picks}).raise_for_status()
                log.info("hour=%s prefetch %s top=%s fetched=%s", h, policy, len(picks), r.json().get("fetched"))
                local[url].prefetch(picks)
        vids = sample(hour_requests(groups[h], rng), sample_frac, rng)
        send(vids)
        row = {"hour": h, "requests": len(vids)}
        for url in edges:
            m = client.get(f"{url}/metrics").raise_for_status().json()
            row[f"{m['policy']}_hit_rate"] = m["hit_rate"]
        rows.append(row)
        line = " ".join(f"{k}={v}" for k, v in row.items())
        log.info(line)
        print(line, flush=True)

    if out and rows:
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    results = []
    for url in edges:
        m = client.get(f"{url}/metrics").raise_for_status().json()
        m["url"] = url
        m["expected_hit_rate"] = round(local[url].hit_rate, 4)
        log.info("result %s", m)
        results.append(m)
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Replay real traffic against running edge caches.")
    ap.add_argument("--region", default="CDN-edge-eag")
    ap.add_argument("--edge", action="append", required=True, help="edge base URL; repeat for each edge")
    ap.add_argument("--sample", type=float, default=0.01, help="share of each hour's requests to send")
    ap.add_argument("--max-hours", type=int, default=24, help="test hours to replay")
    ap.add_argument("--warmup-hours", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    edges = [e.rstrip("/") for e in a.edge]
    results = run(load_region(a.region), edges, sample_frac=a.sample, max_hours=a.max_hours,
                  warmup_hours=a.warmup_hours, seed=a.seed,
                  out=Path("reports/cdn") / f"replay_{a.region}.csv")
    print(f"\n{'policy':<11}{'hit rate':>9}{'expected':>10}{'avg hit ms':>12}{'avg miss ms':>13}{'origin':>8}")
    ok = True
    for m in results:
        print(f"{m['policy']:<11}{m['hit_rate']:>9.2%}{m['expected_hit_rate']:>10.2%}"
              f"{m['avg_hit_ms']:>12}{m['avg_miss_ms']:>13}{m['origin_fetches']:>8}")
        ok &= abs(m["hit_rate"] - m["expected_hit_rate"]) < 1e-9
    if not ok:
        print("FAIL: an edge's hit rate differs from the in-memory policy", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
