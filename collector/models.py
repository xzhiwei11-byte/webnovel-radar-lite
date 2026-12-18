from dataclasses import dataclass, field
from datetime import date


@dataclass
class RankItem:
    platform: str
    board_type: str
    channel: str
    snapshot_date: date
    rank: int
    title: str
    author: str = ""
    platform_book_id: str = ""
    category: str = ""
    canonical_genre: str = "其他"
    tags: list[str] = field(default_factory=list)
    word_count: int | None = None
    status: str = "连载"
    summary: str = ""
    heat_score: float | None = None
    heat_metric: str = ""
    book_url: str = ""
    cover_url: str = ""


@dataclass
class ScrapeResult:
    platform: str
    board_type: str
    channel: str
    status: str  # ok | unavailable | error
    items: list[RankItem] = field(default_factory=list)
    message: str = ""
