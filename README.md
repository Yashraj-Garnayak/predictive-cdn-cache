# Predictive CDN Cache

Machine-learning–driven pre-caching for CDN edge servers, evaluated on real Meta CDN traffic and
deployed as a small containerised CDN with infrastructure as code.

The project compares classic cache eviction policies (LRU, LFU) with policies that use an hourly
popularity forecast to pre-load content (Predictive, Hybrid). It consists of three parts:

| Component | Purpose | Location |
|---|---|---|
| **Simulator** | Replays request logs against each policy and reports hit rates | `src/pcache/` |
| **Dashboard** | FastAPI back end and live web UI for a running simulation | `api/`, `web/` |
| **CDN replica** | Origin and edge-cache services, a replay client and post-deploy verification | `src/pcache/cdn/` |

## Key result

Hit rate in percent on real Meta CDN traffic, cache size 200, held-out hours 96–192
(source: [`reports/baseline.csv`](reports/baseline.csv)):

| Cluster | LRU | LFU | Predictive | Hybrid | precision@10 |
|---|---|---|---|---|---|
| eag | 80.97 | 69.13 | 80.98 | 81.18 | 0.39 |
| nha | 50.53 | 21.42 | 50.55 | 50.93 | 0.32 |
| prn | 67.42 | 56.54 | 67.43 | 67.80 | 0.41 |

**On real CDN traffic, recency dominates and prediction adds little.** What gets
requested next is mostly what was requested a moment ago, so plain LRU is hard to beat. LFU
loses badly because it hoards objects that were popular days ago. Predictive stays within
0.02 points of LRU: the items the model can see coming are already in the LRU cache. Hybrid
(10% of the slots reserved for model picks) is ahead of LRU by 0.2-0.4 points in every
cluster at cache size 200 (0.20-0.47 across three seeds). The model gets about 3 to 4 of its
top 10 right (precision@10 0.32-0.41). Other cache sizes, the seed runs and a newer
classifier that was not adopted are in
[How it works](docs/HOW_IT_WORKS.md#7-results-and-the-honest-finding).

## Architecture

```
                      ┌──────────────── Docker host (Azure VM, Terraform) ────────────────┐
  replay client ──────┼─► edge-lru :8081 ──────────┐                                       │
  (real traffic,      │                            ├──► origin :8090  (dummy objects,      │
   post-deploy check) ┼─► edge-predictive :8082 ───┘                   simulated latency)  │
                      │        ▲                                                           │
  hourly forecast ────┼────────┘ POST /prefetch                                            │
                      │                                                                    │
  browser ────────────┼─► dashboard :8000 ──► PostgreSQL / CSV                             │
                      └────────────────────────────────────────────────────────────────────┘
```

All services run from a single multi-stage Docker image; each service only changes its start
command. Details: [docs/CDN_REPLICA.md](docs/CDN_REPLICA.md).

## Quick start

Requirements: Python 3.10+, Docker, `make`.

```bash
make install        # virtual environment + project with dev tools
make lint           # static checks (ruff)
make test           # unit tests, JUnit report in reports/junit.xml
```

Run the dashboard:

```bash
docker build -t pcache .
docker run --rm --env-file .env -p 8000:8000 pcache                  # PostgreSQL
docker run --rm -v "$PWD/data:/app/data:ro" -p 8000:8000 pcache      # local CSV
```

Run the CDN replica locally and verify it:

```bash
make cdn-local      # origin :8090, LRU edge :8081, predictive edge :8082
make smoke          # health checks (second terminal)
make replay         # replays real traffic; exits non-zero if an edge misbehaves
```

Reproduce the simulation results:

```bash
pcache simulate --generate --capacity 200                          # synthetic traffic
pcache simulate --data data/cachemon_requests.csv --capacity 200   # Meta CDN traces (see Datasets)
pcache report --data data/cachemon_requests.csv --capacity 200 --out reports/cachemon
```

`make help` lists every target, including the Azure targets (`infra-plan`, `infra-up`,
`infra-stop`, `infra-down`).

## Configuration

Settings are read from environment variables; copy `.env.example` to `.env` (git- and
docker-ignored). Credentials are passed at run time and never built into the image.

| Variable | Used by | Default |
|---|---|---|
| `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`, `PGSSLMODE` | dashboard, replay | unset → CSV mode |
| `PCACHE_CSV` | dashboard, replay | `data/requests_hourly.csv` |
| `PCACHE_TITLES` | dashboard, origin | `data/cachemon_titles.csv` |
| `CACHE_POLICY`, `CACHE_CAPACITY` | edge | `LRU`, `200` |
| `ORIGIN_URL` | edge | `http://localhost:8090` |
| `ORIGIN_REGION`, `ORIGIN_SCALE`, `ORIGIN_DELAY_MS` | origin | `CDN-edge-eag`, `1000`, `20` |
| `LOG_DIR` | origin, edge, replay | `logs` |

Every request to the origin and edges is written to `logs/<service>.log` (rotated at 10 MB).

## Policies and model

- **LRU / LFU**: classic baselines.
- **Predictive**: LRU that also loads the model's top predicted items each hour.
- **Hybrid**: LRU plus a reserved share (default 10% of capacity) for predicted items the LRU part does not hold.

The forecast is a gradient-boosting regressor on each item's requests 1, 2, 3, 6 and 24 hours
earlier, its growth, its 6-hour mean and the hour of day. The first half of the hours trains the
model; all metrics are measured on the second, held-out half.

## Project structure

```
api/              FastAPI back end (REST + WebSocket)
web/              dashboard front end (HTML, CSS, JavaScript, D3)
src/pcache/       policies, features, model, simulator, data sources, reports, CLI
src/pcache/cdn/   origin and edge services, replay client, request logging
infra/            Terraform: Azure VM, network, firewall, auto-shutdown
scripts/          dataset preparation and experiments
tests/            unit and integration tests (pytest)
docs/             architecture, operations and design documentation
Dockerfile        multi-stage image for all services
Makefile          build, test, run and infrastructure commands
```

## Documentation

| Document | Contents |
|---|---|
| [How it works](docs/HOW_IT_WORKS.md) | The method, the data and the full results |
| [CDN replica](docs/CDN_REPLICA.md) | Services, request flow and verification |
| [Runbook](docs/RUNBOOK.md) | Deploying and operating the Azure environment |
| [Design decisions](docs/DECISIONS.md) | Decisions, reasons and alternatives considered |
| [Dashboard guide](docs/DASHBOARD_GUIDE.md) | Using the web dashboard |
| [Data sources](docs/data-sources.md) | Adding a new traffic source |
| [Changelog](CHANGELOG.md) | Notable changes by date |

## Datasets

To plug in a new source, see [docs/data-sources.md](docs/data-sources.md).

| Dataset | Regions | Hours | Script | Output |
|---|---|---|---|---|
| Synthetic (Zipf + viral spikes) | Frankfurt, Mumbai, Virginia | 72 | built in (`--generate`) | – |
| Wikipedia hourly pageviews | de→Frankfurt, hi→Mumbai, en→Virginia | 48 | `scripts/prepare_wikipedia.py` | `data/wiki_requests.csv` |
| Meta CDN traces (cacheMon) | one per edge cluster: eag, nha, prn | 193 | `scripts/prepare_cachemon.py` | `data/cachemon_requests.csv` |

### Meta CDN request traces (cacheMon)

Real request logs from three Meta CDN edge clusters (eag, nha, prn), 193 hourly buckets
(about 8 days), 15–22 March 2023. Columns used: `timestamp` (ms, bucketed to hours from the trace start)
and `cacheKey` (anonymised object id, mapped to an integer `video_id`). The most-requested
objects per cluster are kept (`--top-objects`, default 20000) with **every** request to them.
`data/cachemon_titles.csv` keeps each object's readable id (`cacheKey` without its zero
padding), `cdn_content_type_id` and size (`objectSize`, else `responseSize`); the live dashboard
shows them as bubble labels and type/size tags.

```bash
mkdir -p data/raw/cachemon && cd data/raw/cachemon
B=https://cache-datasets.s3.amazonaws.com/cache_dataset_txt/2023_metaCDN
curl -O $B/reag0c01_20230315_20230322_0.2000.csv.zst   # 0.63 GB
curl -O $B/rnha0c01_20230315_20230322_0.8000.csv.zst   # 1.66 GB
curl -O $B/rprn0c01_20230315_20230322_0.2000.csv.zst   # 1.44 GB
cd ../../..
python scripts/prepare_cachemon.py                      # all files -> CDN-edge-eag/nha/prn
python scripts/prepare_cachemon.py data/raw/cachemon/reag0c01_*.zst --max-rows 4000000 \
    --out data/cachemon_sample_requests.csv             # quick sample, region "CDN-edge"
pcache simulate --data data/cachemon_requests.csv --capacity 200
pcache report --data data/cachemon_requests.csv --capacity 200 --out reports/cachemon
```

Files are streamed (never fully decompressed, ~46 GB uncompressed). On an 8 GB Mac:
preparing takes ~15 min (~3.8 GB peak), giving 57M requests (1.2 GB CSV); `simulate` takes
~9 min and `report` ~6 min (~3 GB peak each).

## Credits

[cacheMon/cache_dataset](https://github.com/cacheMon/cache_dataset),
Meta CDN traces originally released via [CacheLib](https://cachelib.org/docs/Cache_Library_User_Guides/Cachebench_FB_HW_eval/),
licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Changes made: only
`timestamp`, `cacheKey`, `objectSize`, `responseSize` and `cdn_content_type_id` are used,
keys are hashed and re-numbered, and requests are filtered to each cluster's
most-requested objects. Wikipedia pageviews:
[Wikimedia dumps](https://dumps.wikimedia.org/other/pageviews/) (CC0).
