import json
import os
import time
from pathlib import Path
from typing import Any
import httpx

DATA_BASE_URL = os.environ.get("DATA_BASE_URL", "").rstrip("/")
CACHE_TTL_SECONDS = 600
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _fetch_json(rel_path: str) -> dict[str, Any]:
    now = time.time()
    cached = _CACHE.get(rel_path)
    if cached and (now - cached[0]) < CACHE_TTL_SECONDS:
        return cached[1]

    if DATA_BASE_URL:
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(f"{DATA_BASE_URL}/{rel_path}")
            if resp.status_code == 404:
                return {}
            resp.raise_for_status()
            data = resp.json()
    else:
        local_path = Path("data") / rel_path
        if not local_path.exists():
            return {}
        data = json.loads(local_path.read_text(encoding="utf-8"))

    _CACHE[rel_path] = (now, data)
    return data


def load_latest() -> dict[str, Any]:
    return _fetch_json("latest.json")


def load_dates() -> list[str]:
    return _fetch_json("index.json").get("dates", [])


def load_snapshot(snapshot_date: str) -> dict[str, Any]:
    return _fetch_json(f"snapshots/{snapshot_date}.json")
