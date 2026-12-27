"""A small replica of a CDN: one origin ("the far-away warehouse") and edge caches ("the shop near users").

Not a real CDN. Files are dummy bytes, sizes scaled down, the origin adds a fake delay. The point is
the software around it: two services, an hourly model-driven prefetch, a replay that measures them,
and everything built, tested and deployed by Jenkins.

  origin.py  - FastAPI service that serves dummy files (GET /object/{id}), slowly on purpose
  edge.py    - FastAPI edge cache: serves hits from memory, fetches misses from the origin
  replay.py  - replays real Meta traffic against the edges; pre-loads the predictive edge every hour
"""
