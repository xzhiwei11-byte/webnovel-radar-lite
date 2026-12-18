import re
from collector.models import RankItem

GENRE_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("东方玄幻", ("东方玄幻", "异世大陆", "玄幻脑洞", "高武世界", "王朝争霸")),
    ("传统玄幻", ("传统玄幻", "玄幻")),
    ("仙侠修仙", ("仙侠", "修真", "修仙", "洪荒", "神话")),
    ("系统流", ("系统", "加点", "熟练度", "模拟器")),
    ("高武", ("高武", "武道", "御兽", "灵气复苏")),
    ("都市异能", ("都市异能", "都市高武", "异能", "都市脑洞")),
    ("末世", ("末世", "废土", "丧尸", "诡异")),
]


def infer_canonical_genre(category: str, tags: list[str], title: str = "", summary: str = "") -> str:
    text = " ".join([category, " ".join(tags), title, summary])
    for canonical, keywords in GENRE_RULES:
        if any(kw in text for kw in keywords):
            return canonical
    return category.strip() if category.strip() else "其他"


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "")).strip()


def clean_item(item: RankItem) -> RankItem:
    item.title = clean_text(item.title)
    item.author = clean_text(item.author)
    item.category = clean_text(item.category)
    item.summary = clean_text(item.summary)[:500]
    item.tags = [clean_text(t) for t in item.tags if clean_text(t)][:8]
    item.canonical_genre = infer_canonical_genre(item.category, item.tags, item.title, item.summary)
    return item
