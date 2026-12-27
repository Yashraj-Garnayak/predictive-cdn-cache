# Build log: CDN replica + Jenkins groundwork

A running record of every decision and every step: what was done, why, what was rejected, and the result. Newest entries are at the bottom. Add your own entries the same way as you write the Jenkins files.

## Decisions (what was chosen, why, and what was rejected)

| # | Decision | Why | Rejected alternative |
|---|---|---|---|
| D1 | Build directly in the project folder, not by remote-controlling Claude Code in Warp | Faster and more reliable, with no two writers editing the same files | Typing into Claude Code through screen control |
| D2 | A simple replica, not a realistic CDN | Your goal is to show Jenkins automation; realism adds days and cost | Azure Blob Storage origin with real-size files |
| D3 | The origin generates zero bytes on the fly and stores nothing | No upload step, no storage cost, nothing to keep in sync | Seeding ~20,000 dummy files into storage |
| D4 | Object sizes scaled 1:1000 | Hit rates only count objects, so scaling changes nothing but keeps traffic tiny | Real sizes (GBs of transfer) |
| D5 | Fake origin delay (default 50 ms, 20 ms in tests) | Makes "close vs far" visible in the latency numbers | A second VM in another region (more cost and complexity) |
| D6 | The edge reuses the simulator's policy classes | One source of truth, so the service can be checked against the simulation | Writing a separate cache algorithm for the service |
| D7 | The edge keeps bytes in memory | 200 tiny objects fit easily; no disk cleanup needed | Files on disk |
| D8 | One lock around each edge operation | FastAPI runs requests in parallel threads; a lock is the simplest way to stay correct | Lock-free or async rewrite |
| D9 | `create_app()` factory in edge.py | Lets tests run two edges with a fake origin in one process | A single global app (not testable this way) |
| D10 | The replay checks the service against the in-memory policy and exits 1 on a mismatch | Turns the replay into an automated post-deploy test for Jenkins | Only printing numbers |
| D11 | The replay sends 1% of requests and 4 test hours by default | Finishes in about 1.5 minutes; full traffic would be millions of HTTP calls | Full replay |
| D12 | The same Docker image runs origin, edges and dashboard, with a different `command:` in Compose | One build, one image to push and tag | Separate Dockerfile per service |
| D13 | Your four files (Compose, Jenkins Dockerfile, casc.yaml, Jenkinsfile) are left for you, with checklists | PSI will ask about exactly these; you must be able to explain every line | Writing them for you |
| D14 | A Makefile with one target per job | The Jenkinsfile stays short, and the same commands work on your Mac and in Jenkins | Long shell scripts inside the Jenkinsfile |
| D15 | Ruff with real-error rules only (E9, F) | The Lint stage should catch bugs, not fail on style in older code | Full style rules (hundreds of warnings in existing code) |
| D16 | Azure: one B2s VM (2 vCPU, 4 GB) in polandcentral | Jenkins needs about 2 GB; one VM keeps cost and setup simple; polandcentral is allowed on student accounts | AKS/Kubernetes or several VMs (overkill) |
| D17 | Firewall open only to your IP, SSH key only, no passwords | Basic security; nothing exposed to the internet | Open ports |
| D18 | VM auto-shutdown at 23:00 every night, plus `make infra-stop` | Protects your student credit | Always-on (~€35/month) |
| D19 | Terraform is written but not applied | Creating cloud resources costs money and needs your explicit OK | Applying automatically |
| D20 | Drop the separate Azure PostgreSQL server; Postgres runs in a container on the VM | Saves roughly €15/month; the data is small | Keeping the managed database |
| D21 | Team setup: me building and deciding, plus one independent Opus reviewer, in a review → fix → re-test loop (max 3 rounds) | Same quality at a fraction of the cost and noise | A hierarchy of CTO/CFO/manager agents |
| D22 | No git commits made by me; you commit, without Claude attribution | Your repo and your rules; the shell also cannot delete git lock files safely | Committing for you |
| D23 | The origin retries missing sizes every 30 s at most | Picks up a late data mount without re-reading a file on every request | Re-reading on every request (round 2 finding) |
| D24 | One plain-text line per request (time with UTC offset, method, path, status, HIT/MISS, ms, client); files rotate at 10 MB, 5 kept | Raw, greppable, and can't fill the VM's disk | JSON logs or a log service like ELK (overkill here) |
| D25 | `logs/` is git- and docker-ignored | Private to you, as asked | Committing logs |
| D26 | The image creates `/app/logs` for the `app` user; logging falls back to the console | Containers must start even if logging can't write | Running as root (unsafe) |

## Step log, 2026-12-27

| Time | Step | Why | Result |
|---|---|---|---|
| 14:45 | Decided on a simple replica, not a realistic CDN: the origin makes dummy bytes on the fly, there's no Azure Blob Storage, and everything runs on one VM | The goal is to show Jenkins automation, not CDN realism; this also costs less and has fewer moving parts | Plan simplified |
| 14:47 | `src/pcache/cdn/origin.py`: origin service (`/object/{id}`, `/health`) with sizes scaled 1:1000 and a fake 20–50 ms delay | Stands in for the far-away warehouse | Done |
| 14:48 | `src/pcache/cdn/edge.py`: edge cache service (`/object`, `/prefetch`, `/metrics`, `/reset`, `/health`), reusing the simulator's policy classes | The service and the simulation make the same decisions, so the service can be checked against the simulation | Done |
| 14:49 | `src/pcache/cdn/replay.py` (`pcache-cdn`): replays real traffic against the edges, pre-loads the predictive edge every simulated hour, exits 1 if an edge disagrees with the in-memory policy | Gives Jenkins a real check to run after a deploy | Done |
| 14:50 | `tests/test_cdn.py`: 8 tests (sizes, origin, miss/hit/eviction, prefetch, hybrid, endpoints, origin-down 502, replay vs simulator) | Test the new code before relying on it | 8/8 pass; full suite 96 pass, 1 skipped |
| 14:50 | Added `ruff` (real errors only) and fixed one undefined `Path` annotation in `prefetch_model.py` | The Jenkins Lint stage needs to pass on the existing code | `ruff check .` clean |
| 14:51 | End-to-end run on real data (eag, 4 test hours, 1% sample) | Prove the whole chain works over real HTTP | LRU 80.25%, Predictive 81.30%; both match the simulator exactly; hit 0.03 ms vs miss ~24 ms |
| 14:52 | `infra/` Terraform: one B2s VM in polandcentral, firewall open only to your IP, nightly auto-shutdown at 23:00, cloud-init installs Docker | Hosts everything on Azure while keeping the cost low | Written; not applied (needs your OK and `az login`) |
| 14:52 | `Makefile`: install, lint, test (JUnit XML), cdn-local, replay, smoke, infra-* | Each Jenkins stage becomes one short `make` command | `make help` works |
| 14:53 | Docs: `MY_FILES_TODO.md` (checklists for your four files), `CDN_REPLICA.md`, `RUNBOOK.md`; added `.env.example` entries; `.gitignore` covers Terraform state and secrets | You write the Jenkins and Docker files yourself, guided by the checklists | Done |
| 14:54 | Independent Opus review started (code, Terraform, docs) | A fresh pair of eyes before calling it finished | Running |
| 14:56 | Added the Decisions table (D1–D22) to this log | You asked for every decision and the reasoning behind it to be recorded | Done |
| 14:57 | Opus review round 1 came back: 3 code bugs, 6 deploy blockers, 7 doc errors, no security issues | Independent check | Findings below |

| 14:59 | Re-test after the round 1 fixes | Make sure the fixes broke nothing | 98 passed, 1 skipped; ruff clean; live `make replay` matches exactly (LRU 80.25%, Predictive 81.30%) |
| 15:00 | Opus review round 2: every fix confirmed except one new problem: with a wrong `ORIGIN_REGION`, the origin would re-read the sizes file on every request | The fix itself had introduced a slow path | Not approved yet |
| 15:01 | Origin retries a missing size table at most every 30 s (D23) | Picks up a late data mount without slowing every request | Test extended; 98 pass |
| 15:02 | Real request logs (D24): every HTTP request to origin and edges is written as it happens to `logs/<service>.log`, and the replay writes `logs/replay.log` | You asked for raw, live logs, not summaries | Live run wrote ~15,000 real lines; new test checks one line per request |
| 15:02 | `logs/` added to `.gitignore` and `.dockerignore` (D25) | Logs stay on your machine only: never in GitHub, never in an image | `git status` doesn't show `logs/` |
| 15:03 | Opus review round 3: the retry fix and logging code are correct, but the containers would crash at start, because the non-root `app` user can't create `/app/logs` | Found before anything was deployed | Not approved |
| 15:05 | Dockerfile creates `/app/logs` owned by `app` (D26); `logs.py` falls back to console logging if the folder isn't writable, so logging can never stop a service; checklist: mount `./logs` on the host | Fix the crash and make logging fail-safe | New test; 100 passed, 1 skipped; ruff clean |
| 15:05 | Final approval (me, as orchestrator), after 3 review rounds | The last finding was a two-line fix verified by a test; the loop was capped at 3 rounds to avoid endless reviewing | **Done.** Not verified: a `docker build` (no Docker here) and `terraform plan` (needs your Azure login); run both once on your Mac |

## Review round 1: findings and fixes

| Finding (Opus) | Fix | Result |
|---|---|---|
| Edge latency counters were updated outside the lock, so counts could be lost under parallel requests | Moved them inside the lock; reset and metrics now also take the lock (RLock) | New test: 2,000 parallel requests counted exactly |
| Every full `/reset` created a new HTTP client and leaked connections | One shared client per process | Done |
| The origin cached an empty size table if the data wasn't mounted yet | An empty result is not kept, so it retries; the number of sizes loaded is logged and shown in `/health` | New test; live `/health` shows 20,000 objects |
| The docs said the default delay was 20 ms, but the code used 50 ms | Code default changed to 20 ms (D5 updated) | Docs and code match |
| Jenkins can't reach the edges at `localhost` | Checklist: `extra_hosts: host.docker.internal`; `make smoke/replay HOST=host.docker.internal` | Docs updated |
| Replay data isn't in Jenkins' workspace | Checklist: mount the data folder into Jenkins and set `PCACHE_CSV` | Docs updated |
| Compose run from Jenkins would make a second, clashing project and an empty `./data` | Checklist: `name: pcache` and `DATA_DIR` with an absolute path | Docs updated |
| The Jenkins user can't use the Docker socket | Checklist: `group_add` with the VM's docker group ID | Docs updated |
| Debian's `docker.io` has no `docker compose` | Checklist: Docker's apt repo, `docker-ce-cli docker-compose-plugin` | Docs updated |
| Healthcheck was on the wrong service and needed curl (not in the slim image) | Checklist: healthcheck on the origin using Python's urllib | Docs updated |
| `timestamps()` needs the timestamper plugin | Added to the plugin list | Docs updated |
| Webhooks can't pass the firewall | Checklist: `periodicFolderTrigger` every 5 min | Docs updated |
| `${GIT_COMMIT[0..6]}` fails in single-quoted `sh` | Checklist: double-quoted Groovy string + `env.GIT_COMMIT.take(7)` | Docs updated |
| "simulator" wording was inaccurate | Now says "in-memory policy" everywhere | Done |
| `my_ip` with `/32` would break the firewall rule | Terraform validation: a plain IPv4 address only | Done |
| A Makefile comment would have added spaces to `HOST` (found while fixing) | Comment moved to its own line | Done |

