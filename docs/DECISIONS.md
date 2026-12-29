# Design decisions

Each entry records what was decided, why, and which alternative was considered.

## CDN replica

| ID | Decision | Rationale | Alternative considered |
|---|---|---|---|
| D1 | Build a minimal replica, not a production-grade CDN | The goal is to demonstrate the caching policies as services and to automate their delivery; realism would add cost and complexity without changing the results | Blob-storage origin with full-size objects |
| D2 | The origin generates objects on the fly and stores nothing | No upload step, no storage cost, nothing to keep in sync | Pre-seeding about 20,000 files into object storage |
| D3 | Object sizes are scaled down 1:1000 | Hit rate counts objects, so scaling leaves it unchanged while keeping network traffic negligible | Full-size transfers |
| D4 | Origin distance is simulated with a configurable delay (default 20 ms) | Makes the hit/miss latency difference measurable on one host | A second VM in another region |
| D5 | Edges reuse the simulator's policy classes | A single implementation of each policy; the service can be verified against the simulation | A separate cache implementation for the service |
| D6 | Edges keep objects in memory | 200 scaled objects fit easily; no disk management | On-disk cache |
| D7 | One re-entrant lock guards each edge operation, including metrics and reset | FastAPI serves requests on several threads; a lock is the simplest correct approach | Lock-free structures or an async rewrite |
| D8 | `create_app()` factory for the edge service | Allows several isolated edges with a fake origin in one test process | A single module-level application |
| D9 | The replay client verifies each edge against an in-memory policy and exits non-zero on a mismatch | Turns the replay into an automated acceptance test for deployments | Reporting numbers only |
| D10 | Replay defaults: 1% sample, 4 test hours | Completes in about 1.5 minutes; a full replay would be millions of HTTP requests | Full replay |
| D11 | The origin retries a missing size table at most every 30 seconds | Picks up a late data mount without re-reading the file on every request | Caching the empty result, or re-reading on every request |

## Build and delivery

| ID | Decision | Rationale | Alternative considered |
|---|---|---|---|
| D12 | One multi-stage image runs every service; Compose sets the start command | One build, one tag, one artifact to promote | One image per service |
| D13 | Dependencies installed with `--prefix` in a builder stage and copied into a clean runtime stage | Build leftovers stay out of the final image; ready for packages that need compilers | Single-stage build |
| D14 | Services run as a non-root user with one writable directory (`/app/logs`) | Least privilege inside the container | Running as root |
| D15 | Logging falls back to the console if the log directory is not writable | Logging can never prevent a service from starting | Failing at start-up |
| D16 | A Makefile provides one target per task | Pipeline stages stay short, and the same commands run on a workstation and in CI | Inline shell scripts in the pipeline definition |
| D17 | Ruff with error-level rules only (E9, F) | The lint stage catches real defects without failing on style in existing code | Full style rule set |

## Infrastructure

| ID | Decision | Rationale | Alternative considered |
|---|---|---|---|
| D18 | One `Standard_B2s` VM hosts all services | Enough memory for the CI server and the services; simplest topology to operate | Kubernetes (AKS) or several VMs |
| D19 | Network access limited to one allow-listed IP; SSH key authentication only | Nothing is exposed publicly | Open ports with application-level authentication |
| D20 | Daily automatic shutdown plus on-demand deallocation | Keeps cost low for a demonstration environment | Always-on VM |
| D21 | PostgreSQL runs as a container on the VM | The dataset is small; avoids the cost of a managed server | Azure Database for PostgreSQL flexible server |
| D22 | Terraform changes are applied only after an explicit confirmation | Prevents accidental resource creation and cost | Auto-apply |

## Observability

| ID | Decision | Rationale | Alternative considered |
|---|---|---|---|
| D23 | One plain-text line per request: timestamp with UTC offset, method, path, status, cache result, latency, client | Human-readable and easy to search with standard tools | Structured JSON logs or a central log stack |
| D24 | Log files rotate at 10 MB with five backups per service | Bounded disk usage on a small VM | Unbounded files |
| D25 | Log files are excluded from version control and images | Request logs are runtime data, not source | Committing sample logs |
