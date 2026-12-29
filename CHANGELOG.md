# Changelog

Notable changes to this project, newest first.

## 2026-12-29

### Changed
- Dockerfile rewritten as a two-stage build (builder and runtime) running as a non-root user.
- README restructured; added architecture, configuration and documentation overview.
- Repository limited to source, infrastructure, documentation and the result tables cited in the documentation; local experiment outputs are ignored.

### Added
- `docs/DECISIONS.md`: design decisions with rationale and alternatives.

## 2026-12-27

### Added
- CDN replica: origin and edge-cache services, replay client with automated verification (`src/pcache/cdn/`).
- Per-request logging for all CDN services with size-based rotation.
- Terraform configuration for a single Azure VM with IP-restricted access and daily auto-shutdown (`infra/`).
- Makefile targets for install, lint, test, local run, smoke test, replay and infrastructure.
- Documentation: CDN replica, runbook.
- Tests for the CDN services, including concurrency, origin failure and request logging.

### Fixed
- Edge metrics could lose counts under concurrent requests; counters are now updated under the lock.
- Edge reset created a new HTTP client on every call; one client is now shared per process.
- The origin cached an empty size table when data was not yet mounted; it now retries every 30 seconds.
- Containers could not create the log directory as the non-root user; the image now creates it.
- Missing `Path` import in `prefetch_model.py`.

## 2026-11

### Added
- Simulator comparing LRU, LFU, Predictive and Hybrid policies on synthetic, Wikipedia and Meta CDN traffic.
- Gradient-boosting popularity forecast and prefetch classifier with versioned model storage.
- FastAPI back end with WebSocket streaming and a live web dashboard.
- PostgreSQL data source.
