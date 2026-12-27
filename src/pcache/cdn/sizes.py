"""Object sizes for the dummy files, scaled down so nothing big is stored or sent."""
from __future__ import annotations
import os
from pathlib import Path
import pandas as pd

DEFAULT_SIZE = 1024  # bytes, for objects with no known size


def scaled(size_bytes: float | None, scale: int) -> int:
    """Real size divided by `scale`, at least 1 byte. Hit rates only count objects, so scaling changes nothing."""
    if size_bytes is None or pd.isna(size_bytes) or size_bytes <= 0:
        return max(1, DEFAULT_SIZE // scale)
    return max(1, int(size_bytes) // scale)


def load_sizes(region: str) -> dict[int, float]:
    """video_id -> real size in bytes: the database titles table when PGHOST is set,
    otherwise PCACHE_TITLES (default data/cachemon_titles.csv). Empty dict if neither exists."""
    if os.environ.get("PGHOST"):
        from pcache import db
        t = db.load_titles(region)
    else:
        path = Path(os.environ.get("PCACHE_TITLES", "data/cachemon_titles.csv"))
        if not path.is_file():
            return {}
        t = pd.read_csv(path, usecols=["region", "video_id", "size_bytes"])
        t = t[t["region"] == region]
    t = t.dropna(subset=["size_bytes"])
    return dict(zip(t["video_id"].astype(int), t["size_bytes"].astype(float)))
