# The CDN replica

A small, honest copy of a CDN, built to show automation rather than to be realistic.

```
 replay (real Meta traffic) ──► edge-lru :8081 ──────┐
                           └─► edge-predictive :8082 ─┼──► origin :8090 (dummy files, 20 ms delay)
 hourly job: model predicts hot objects ──► POST /prefetch to edge-predictive
```

- **Origin** (`src/pcache/cdn/origin.py`): the far-away warehouse. It serves every object as dummy bytes, each 1,000 times smaller than the real size, after a fake delay (default 20 ms, set with `ORIGIN_DELAY_MS`). Nothing is stored on disk.
- **Edge** (`src/pcache/cdn/edge.py`): the shop near users. It holds up to 200 objects in memory. It uses the same policy classes as the simulator to decide what to keep, so the service and the simulation always agree.
- **Replay** (`src/pcache/cdn/replay.py`, run with `make replay`): trains the model on the first half of the hours. Then, for each test hour, it pre-loads the predictive edge and sends 1% of that hour's real requests to both edges. It prints hit rates and latency, and **exits with an error if an edge disagrees with the in-memory policy**. That makes it a real check Jenkins can run after a deploy.

## First result (eag, 4 test hours, 1% sample, 2 warm-up hours)

| Edge | Hit rate | Avg hit | Avg miss | Origin fetches |
|---|---|---|---|---|
| LRU | 80.25% | 0.03 ms | 24.5 ms | 808 |
| Predictive | 81.30% | 0.03 ms | 23.5 ms | 1,165 |

The predictive edge gets more hits, but it fetches more from the origin, because it pre-loads objects that aren't always used. That trade-off is worth discussing in an interview.

## Run it

- Without Docker: `make install`, then `make cdn-local` in one terminal and `make replay` in another.
- With Docker: once your `docker-compose.yml` is done, run `docker compose up -d --build`, then `make smoke` and `make replay`.
- On Azure: see `docs/RUNBOOK.md`.
