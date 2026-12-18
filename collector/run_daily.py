import json
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path

from collector.adapters.fanqie import FanqieAdapter
from collector.adapters.qidian import QidianAdapter
from collector.adapters.qimao import QimaoAdapter
from collector.normalizer import clean_item

TASKS = [
    (FanqieAdapter(), "read", "male"),
    (FanqieAdapter(), "new", "male"),
    (FanqieAdapter(), "read", "female"),
    (QidianAdapter(), "monthly_ticket", "male"),
    (QidianAdapter(), "best_seller", "male"),
    (QidianAdapter(), "new", "male"),
    (QimaoAdapter(), "hot", "male"),
    (QimaoAdapter(), "new", "male"),
    (QimaoAdapter(), "favorite", "male"),
]

DATA_DIR = Path("data")
SNAP_DIR = DATA_DIR / "snapshots"


def main():
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    payload = {
        "snapshot_date": today,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "runs": [],
        "items": [],
    }

    for adapter, board_type, channel in TASKS:
        res = adapter.fetch_board(board_type=board_type, channel=channel, limit=50)
        cleaned = [clean_item(x) for x in res.items]
        payload["runs"].append({
            "platform": res.platform,
            "board_type": board_type,
            "channel": channel,
            "status": res.status,
            "items_count": len(cleaned),
            "message": res.message,
        })
        for it in cleaned:
            row = asdict(it)
            row["snapshot_date"] = it.snapshot_date.isoformat()
            payload["items"].append(row)

    text = json.dumps(payload, ensure_ascii=False, indent=2)
    (SNAP_DIR / f"{today}.json").write_text(text, encoding="utf-8")
    (DATA_DIR / "latest.json").write_text(text, encoding="utf-8")

    index_file = DATA_DIR / "index.json"
    dates = sorted({p.stem for p in SNAP_DIR.glob("*.json")})
    index_file.write_text(json.dumps({"dates": dates}, indent=2), encoding="utf-8")
    print(f"Saved {len(payload['items'])} items to data/snapshots/{today}.json")


if __name__ == "__main__":
    main()
