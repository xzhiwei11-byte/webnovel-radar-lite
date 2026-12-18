from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from mcp_server.data_store import load_dates, load_latest, load_snapshot


def _envelope(
    data: Any,
    platforms: list[str],
    warnings: list[str] | None = None,
    status: str = "ok",
) -> dict[str, Any]:
    return {
        "data_status": status,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source_platforms": sorted({p for p in platforms if p}),
        "warnings": warnings or [],
        "data": data,
    }


def _load_by_date(snapshot_date: str | None = None) -> dict[str, Any]:
    if not snapshot_date:
        return load_latest()
    data = load_snapshot(snapshot_date)
    return data if data else {}


def _dates_in_range(days: int) -> list[str]:
    all_dates = sorted(load_dates())
    if not all_dates:
        latest = load_latest()
        dt = latest.get("snapshot_date")
        return [dt] if dt else []
    end_dt = date.fromisoformat(all_dates[-1])
    start_dt = end_dt - timedelta(days=max(days, 1))
    return [d for d in all_dates if date.fromisoformat(d) >= start_dt]


def _book_key(item: dict[str, Any]) -> str:
    bid = str(item.get("platform_book_id") or "").strip()
    return bid if bid else f"{item.get('title', '')}::{item.get('author', '')}"


def _format_book_entry(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "rank": item.get("rank"),
        "heat_score": item.get("heat_score"),
        "heat_metric": item.get("heat_metric", ""),
        "snapshot_date": item.get("snapshot_date"),
        "board_type": item.get("board_type"),
        "channel": item.get("channel"),
        "category": item.get("category"),
        "books": {
            "platform_book_id": item.get("platform_book_id", ""),
            "title": item.get("title", ""),
            "author": item.get("author", ""),
            "canonical_genre": item.get("canonical_genre", "其他"),
            "tags": item.get("tags", []),
            "word_count": item.get("word_count"),
            "status": item.get("status", "连载"),
            "summary": item.get("summary", ""),
            "book_url": item.get("book_url", ""),
        },
    }


def _match_text(item: dict[str, Any], keyword: str) -> bool:
    kw = keyword.strip().lower()
    if not kw:
        return True
    haystack = " ".join(
        [
            str(item.get("title", "")),
            str(item.get("author", "")),
            str(item.get("summary", "")),
            " ".join(item.get("tags") or []),
            str(item.get("canonical_genre", "")),
        ]
    ).lower()
    return kw in haystack


def get_rankings(
    platform: str,
    board_type: str = "read",
    channel: str = "male",
    category: str | None = None,
    snapshot_date: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    snap = _load_by_date(snapshot_date)
    items = snap.get("items") or []
    dt = snapshot_date or snap.get("snapshot_date") or date.today().isoformat()

    p = platform.strip().lower()
    b = board_type.strip().lower()
    c = channel.strip().lower()
    cat = category.strip().lower() if category else None

    filtered = [
        it
        for it in items
        if str(it.get("platform", "")).lower() == p
        and str(it.get("board_type", "")).lower() == b
        and str(it.get("channel", "")).lower() == c
        and (cat is None or str(it.get("category", "")).lower() == cat or str(it.get("canonical_genre", "")).lower() == cat)
    ]
    filtered.sort(key=lambda x: int(x.get("rank") or 999999))
    sliced = [_format_book_entry(it) for it in filtered[: min(max(limit, 1), 100)]]

    if not sliced:
        return _envelope([], [p], [f"{p}/{b}/{c} 在 {dt} 暂无公开快照数据"], "unavailable")
    return _envelope(sliced, [p])


def get_book_detail(
    platform: str,
    title: str | None = None,
    book_id: str | None = None,
) -> dict[str, Any]:
    p = platform.strip().lower()
    if not title and not book_id:
        return _envelope(None, [p], ["需要提供 title 或 book_id"], "unavailable")

    snap = load_latest()
    items = snap.get("items") or []
    bid_target = str(book_id).strip() if book_id else None
    title_target = title.strip().lower() if title else None

    matches = [
        it
        for it in items
        if str(it.get("platform", "")).lower() == p
        and (
            (bid_target and str(it.get("platform_book_id", "")).strip() == bid_target)
            or (title_target and title_target in str(it.get("title", "")).lower())
        )
    ]

    if not matches:
        return _envelope(None, [p], ["未在最新快照中找到该作品"], "unavailable")

    matches.sort(key=lambda x: int(x.get("rank") or 999999))
    best = matches[0]
    detail = {
        "platform": best.get("platform"),
        "platform_book_id": best.get("platform_book_id"),
        "title": best.get("title"),
        "author": best.get("author"),
        "channel": best.get("channel"),
        "category": best.get("category"),
        "canonical_genre": best.get("canonical_genre"),
        "tags": best.get("tags", []),
        "word_count": best.get("word_count"),
        "status": best.get("status"),
        "summary": best.get("summary"),
        "book_url": best.get("book_url"),
        "cover_url": best.get("cover_url"),
        "latest_rank": best.get("rank"),
        "latest_board": best.get("board_type"),
        "heat_score": best.get("heat_score"),
        "heat_metric": best.get("heat_metric"),
        "snapshot_date": best.get("snapshot_date"),
    }
    return _envelope(detail, [p])


def compare_rankings(
    platform: str,
    board_type: str = "read",
    date_a: str | None = None,
    date_b: str | None = None,
    channel: str = "male",
    limit: int = 50,
) -> dict[str, Any]:
    all_dates = sorted(load_dates())
    dt_b = date_b or (all_dates[-1] if all_dates else load_latest().get("snapshot_date") or date.today().isoformat())
    if date_a:
        dt_a = date_a
    elif len(all_dates) >= 2 and dt_b in all_dates:
        idx = all_dates.index(dt_b)
        dt_a = all_dates[idx - 1] if idx > 0 else (date.fromisoformat(dt_b) - timedelta(days=1)).isoformat()
    else:
        dt_a = (date.fromisoformat(dt_b) - timedelta(days=1)).isoformat()

    a_res = get_rankings(platform, board_type, channel, None, dt_a, limit)
    b_res = get_rankings(platform, board_type, channel, None, dt_b, limit)
    map_a = {r["books"]["platform_book_id"] or r["books"]["title"]: r for r in a_res["data"]}
    map_b = {r["books"]["platform_book_id"] or r["books"]["title"]: r for r in b_res["data"]}

    changes = []
    for bid, row_b in map_b.items():
        row_a = map_a.get(bid)
        delta = (row_a["rank"] - row_b["rank"]) if row_a and row_a["rank"] and row_b["rank"] else None
        changes.append(
            {
                "title": row_b["books"]["title"],
                "author": row_b["books"]["author"],
                "genre": row_b["books"]["canonical_genre"],
                "rank_a": row_a["rank"] if row_a else None,
                "rank_b": row_b["rank"],
                "rank_delta": delta,
                "is_new_entry": row_a is None,
            }
        )

    dropped = [
        {
            "title": row_a["books"]["title"],
            "author": row_a["books"]["author"],
            "genre": row_a["books"]["canonical_genre"],
            "rank_a": row_a["rank"],
        }
        for bid, row_a in map_a.items()
        if bid not in map_b
    ]

    status = "ok" if (a_res["data"] and b_res["data"]) else ("partial" if (a_res["data"] or b_res["data"]) else "unavailable")
    return _envelope(
        {"date_a": dt_a, "date_b": dt_b, "changes": changes, "dropped": dropped},
        [platform],
        a_res["warnings"] + b_res["warnings"],
        status,
    )


def get_rising_books(
    platform: str | None = None,
    days: int = 7,
    channel: str = "male",
    limit: int = 20,
) -> dict[str, Any]:
    dates = _dates_in_range(days)
    if len(dates) < 2:
        platforms = [platform] if platform else ["fanqie", "qidian", "qimao"]
        return _envelope([], platforms, [f"历史快照不足 2 天（当前仅 {len(dates)} 天），无法计算排名升降"], "unavailable")

    p_filter = platform.strip().lower() if platform else None
    c_filter = channel.strip().lower()
    by_book: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen_platforms: set[str] = set()

    for dt in dates:
        snap = load_snapshot(dt)
        for it in snap.get("items") or []:
            p = str(it.get("platform", "")).lower()
            if p_filter and p != p_filter:
                continue
            if str(it.get("channel", "")).lower() != c_filter:
                continue
            seen_platforms.add(p)
            key = f"{p}::{it.get('board_type')}::{_book_key(it)}"
            by_book[key].append(it)

    rising = []
    for series in by_book.values():
        if len(series) < 2:
            continue
        series.sort(key=lambda x: str(x.get("snapshot_date", "")))
        first, last = series[0], series[-1]
        r_start, r_end = int(first.get("rank") or 0), int(last.get("rank") or 0)
        gain = r_start - r_end
        if gain > 0:
            rising.append(
                {
                    "platform": last.get("platform"),
                    "board_type": last.get("board_type"),
                    "title": last.get("title"),
                    "author": last.get("author"),
                    "genre": last.get("canonical_genre"),
                    "start_rank": r_start,
                    "end_rank": r_end,
                    "rank_gain": gain,
                    "start_date": first.get("snapshot_date"),
                    "end_date": last.get("snapshot_date"),
                }
            )

    rising.sort(key=lambda x: (x["rank_gain"], -x["end_rank"]), reverse=True)
    if not rising:
        return _envelope([], list(seen_platforms) or (["fanqie", "qidian", "qimao"] if not p_filter else [p_filter]), ["指定周期内未检测到排名上升作品"], "partial")
    return _envelope(rising[:limit], list(seen_platforms))


def analyze_genre_trends(
    genres: list[str] | None = None,
    days: int = 30,
    platform: str | None = None,
) -> dict[str, Any]:
    target = genres or ["东方玄幻", "传统玄幻", "仙侠修仙", "系统流", "高武", "都市异能", "末世"]
    dates = _dates_in_range(days)
    if not dates:
        return _envelope({}, [platform] if platform else ["fanqie", "qidian", "qimao"], ["暂无趋势数据"], "unavailable")

    p_filter = platform.strip().lower() if platform else None
    counts: Counter[str] = Counter()
    rank_sums: dict[str, int] = defaultdict(int)
    by_platform: dict[str, Counter[str]] = defaultdict(Counter)
    seen_platforms: set[str] = set()

    for dt in dates:
        snap = load_snapshot(dt) if len(dates) > 1 else load_latest()
        for it in snap.get("items") or []:
            p = str(it.get("platform", "")).lower()
            if p_filter and p != p_filter:
                continue
            seen_platforms.add(p)
            g = it.get("canonical_genre", "其他")
            if g in target:
                counts[g] += 1
                rank_sums[g] += int(it.get("rank") or 0)
                by_platform[g][p] += 1

    result = {
        g: {
            "snapshot_appearances": counts[g],
            "avg_rank": round(rank_sums[g] / counts[g], 2) if counts[g] else None,
            "platform_breakdown": dict(by_platform[g]),
        }
        for g in target
    }
    return _envelope(
        {"period_days": days, "dates_used": len(dates), "end_date": dates[-1], "genres": result},
        list(seen_platforms),
    )


def search_hot_books(
    keyword: str,
    platform: str | None = None,
    category: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    snap = load_latest()
    items = snap.get("items") or []
    p_filter = platform.strip().lower() if platform else None
    c_filter = category.strip().lower() if category else None

    dedup: dict[str, dict[str, Any]] = {}
    for it in items:
        p = str(it.get("platform", "")).lower()
        if p_filter and p != p_filter:
            continue
        if c_filter and str(it.get("canonical_genre", "")).lower() != c_filter and str(it.get("category", "")).lower() != c_filter:
            continue
        if not _match_text(it, keyword):
            continue
        key = f"{p}::{_book_key(it)}"
        if key not in dedup or int(it.get("rank") or 999999) < int(dedup[key].get("rank") or 999999):
            dedup[key] = it

    results = sorted(dedup.values(), key=lambda x: int(x.get("rank") or 999999))[: min(max(limit, 1), 50)]
    payload = [
        {
            "platform": it.get("platform"),
            "platform_book_id": it.get("platform_book_id"),
            "title": it.get("title"),
            "author": it.get("author"),
            "canonical_genre": it.get("canonical_genre"),
            "category": it.get("category"),
            "board_type": it.get("board_type"),
            "rank": it.get("rank"),
            "tags": it.get("tags", []),
            "status": it.get("status"),
            "summary": it.get("summary"),
            "book_url": it.get("book_url"),
        }
        for it in results
    ]
    return _envelope(payload, list({r["platform"] for r in payload}) or ([p_filter] if p_filter else []))


def get_new_books(
    platform: str,
    channel: str = "male",
    category: str | None = None,
    snapshot_date: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    return get_rankings(
        platform=platform,
        board_type="new",
        channel=channel,
        category=category,
        snapshot_date=snapshot_date,
        limit=limit,
    )


def get_book_history(
    platform: str,
    title: str | None = None,
    book_id: str | None = None,
    days: int = 30,
) -> dict[str, Any]:
    p = platform.strip().lower()
    if not title and not book_id:
        return _envelope([], [p], ["需要提供 title 或 book_id"], "unavailable")

    dates = _dates_in_range(days)
    bid_target = str(book_id).strip() if book_id else None
    title_target = title.strip().lower() if title else None

    history = []
    matched_title = title or ""
    for dt in dates:
        snap = load_snapshot(dt) if len(dates) > 1 else load_latest()
        for it in snap.get("items") or []:
            if str(it.get("platform", "")).lower() != p:
                continue
            bid_match = bid_target and str(it.get("platform_book_id", "")).strip() == bid_target
            title_match = title_target and title_target in str(it.get("title", "")).lower()
            if bid_match or title_match:
                matched_title = matched_title or str(it.get("title", ""))
                history.append(
                    {
                        "snapshot_date": it.get("snapshot_date") or dt,
                        "board_type": it.get("board_type"),
                        "channel": it.get("channel"),
                        "rank": it.get("rank"),
                        "heat_score": it.get("heat_score"),
                        "heat_metric": it.get("heat_metric"),
                    }
                )

    if not history:
        return _envelope({"title": matched_title, "history": []}, [p], ["未在历史快照中找到该作品记录"], "unavailable")
    return _envelope({"title": matched_title, "history": history}, [p])


def cross_platform_search(title: str, author: str | None = None) -> dict[str, Any]:
    snap = load_latest()
    items = snap.get("items") or []
    t_target = title.strip().lower()
    a_target = author.strip().lower() if author else None

    dedup: dict[str, dict[str, Any]] = {}
    for it in items:
        if t_target not in str(it.get("title", "")).lower():
            continue
        if a_target and a_target not in str(it.get("author", "")).lower():
            continue
        key = f"{it.get('platform')}::{_book_key(it)}"
        if key not in dedup or int(it.get("rank") or 999999) < int(dedup[key].get("rank") or 999999):
            dedup[key] = it

    rows = [
        {
            "platform": it.get("platform"),
            "platform_book_id": it.get("platform_book_id"),
            "title": it.get("title"),
            "author": it.get("author"),
            "canonical_genre": it.get("canonical_genre"),
            "board_type": it.get("board_type"),
            "rank": it.get("rank"),
            "status": it.get("status"),
            "summary": it.get("summary"),
            "book_url": it.get("book_url"),
        }
        for it in sorted(dedup.values(), key=lambda x: (str(x.get("platform")), int(x.get("rank") or 999999)))
    ]
    return _envelope(rows, list({r["platform"] for r in rows}))


def generate_market_report(
    focus_genres: list[str] | None = None,
    days: int = 7,
    target_channel: str = "male",
) -> dict[str, Any]:
    rising = get_rising_books(days=days, channel=target_channel, limit=20)
    trends = analyze_genre_trends(genres=focus_genres, days=days)
    latest = load_latest()
    runs = latest.get("runs") or []

    warnings = list(dict.fromkeys(rising["warnings"] + trends["warnings"]))
    platforms = list(dict.fromkeys(rising["source_platforms"] + trends["source_platforms"]))
    has_data = bool(rising["data"] or trends["data"] or (latest.get("items") or []))

    return _envelope(
        {
            "snapshot_date": latest.get("snapshot_date"),
            "rising_top20": rising["data"],
            "genre_trends": trends["data"],
            "recent_scrape_runs": runs,
        },
        platforms,
        warnings,
        "ok" if has_data else "unavailable",
    )


TOOL_REGISTRY = {
    "get_rankings": (get_rankings, "获取指定平台指定日期的排行榜（支持番茄/起点/七猫）"),
    "get_book_detail": (get_book_detail, "查询单本小说的公开详情、简介、标签与题材归类"),
    "compare_rankings": (compare_rankings, "对比同一平台两个日期的榜单升降与新入榜情况"),
    "get_rising_books": (get_rising_books, "筛选指定天数内排名上升最快的黑马作品"),
    "analyze_genre_trends": (analyze_genre_trends, "统计东方玄幻、传统玄幻、仙侠修仙、系统流、高武等题材热度"),
    "search_hot_books": (search_hot_books, "按关键词在已采集的热门作品中检索"),
    "get_new_books": (get_new_books, "获取指定平台的新书榜单"),
    "get_book_history": (get_book_history, "查询单本书近期的历史排名和热度曲线"),
    "cross_platform_search": (cross_platform_search, "跨平台搜索同名或同作者作品"),
    "generate_market_report": (generate_market_report, "聚合飙升榜、题材趋势和采集状态，生成市场分析数据包"),
}
