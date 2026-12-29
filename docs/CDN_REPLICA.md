# CDN replica

A minimal, containerised CDN used to run the caching policies as real network services and to
verify every deployment automatically. It is intentionally simple: objects are synthetic and the
distance to the origin is simulated, so the system can run on a single host at negligible cost.

## Components

```
 replay client ──► edge-lru :8081 ──────────┐
               └─► edge-predictive :8082 ───┼──► origin :8090
 hourly forecast ──► POST /prefetch ────────┘
```

| Service | Module | Responsibility |
|---|---|---|
| Origin | `src/pcache/cdn/origin.py` | Serves every object as zero-filled bytes of its real size divided by `ORIGIN_SCALE`, after a delay of `ORIGIN_DELAY_MS`. Stores nothing. |
| Edge | `src/pcache/cdn/edge.py` | Holds up to `CACHE_CAPACITY` objects in memory. Eviction and prefetch decisions come from the same policy classes as the simulator (`src/pcache/policies.py`). |
| Replay client | `src/pcache/cdn/replay.py` (`pcache-cdn`, `make replay`) | Trains the forecast on the first half of the trace, then for each test hour pre-loads the prefetching edges and sends a sample of that hour's real requests to every edge. |
| Request logging | `src/pcache/cdn/logs.py` | Writes one line per HTTP request to `LOG_DIR/<service>.log`, rotated at 10 MB with five backups. |

## Edge API

| Method | Path | Description |
|---|---|---|
| `GET` | `/object/{id}` | Returns the object; header `X-Cache: HIT` or `MISS` |
| `POST` | `/prefetch` | Body `{"ids": [...]}`, ranked best first; loads objects ahead of demand |
| `GET` | `/metrics` | Requests, hits, hit rate, byte hit rate, average hit/miss latency, origin fetches |
| `POST` | `/reset` | Clears counters, and the cache unless `?keep_cache=true` |
| `GET` | `/health` | Liveness and configuration |

The origin exposes `GET /object/{id}` and `GET /health`.

## Post-deploy verification

The replay client runs the same policies in memory on the identical request stream. If any edge's
hit rate differs from its in-memory counterpart, it exits with status 1. A deployment pipeline can
therefore run `make smoke` and `make replay` as acceptance tests: a failure means the deployed
service no longer behaves like the validated model.

## Reference run

CDN-edge-eag, 2 warm-up hours, 4 test hours, 1% request sample, 20 ms origin delay:

| Edge | Hit rate | Avg hit latency | Avg miss latency | Origin fetches |
|---|---|---|---|---|
| LRU | 80.25% | 0.03 ms | 24.5 ms | 808 |
| Predictive | 81.30% | 0.03 ms | 23.5 ms | 1,165 |

The predictive edge serves more requests from cache but fetches 44% more from the origin,
because some pre-loaded objects are never requested. The trade-off is higher hit rate against
higher origin traffic.

## Running

```bash
make install
make cdn-local     # terminal 1: origin, LRU edge, predictive edge
make smoke         # terminal 2: health checks
make replay        # terminal 2: replay and verification
```

For the Azure deployment, see [RUNBOOK.md](RUNBOOK.md).
