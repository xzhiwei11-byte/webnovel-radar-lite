from datetime import date
import httpx
from bs4 import BeautifulSoup

from collector.models import RankItem, ScrapeResult

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

RANK_URLS = {
    ("monthly_ticket", "male"): "https://www.qidian.com/rank/yuepiao/",
    ("best_seller", "male"): "https://www.qidian.com/rank/hotsales/",
    ("new", "male"): "https://www.qidian.com/rank/newsign/",
}


class QidianAdapter:
    platform = "qidian"

    def fetch_board(self, board_type: str = "monthly_ticket", channel: str = "male", limit: int = 50) -> ScrapeResult:
        url = RANK_URLS.get((board_type, channel))
        if not url:
            return ScrapeResult(self.platform, board_type, channel, "unavailable", [], "Unsupported board/channel")

        try:
            with httpx.Client(headers=HEADERS, timeout=20.0, follow_redirects=True) as client:
                resp = client.get(url)
                resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "lxml")
            cards = soup.select(".book-img-text ul li")
            items: list[RankItem] = []
            today = date.today()

            for idx, card in enumerate(cards[:limit], start=1):
                title_el = card.select_one("h2 a")
                if not title_el:
                    continue
                title = title_el.get_text(strip=True)
                href = title_el.get("href", "")
                if href.startswith("//"):
                    href = f"https:{href}"
                book_id = href.rstrip("/").split("/")[-1] if href else ""
                author_el = card.select_one(".author .name")
                cat_el = card.select_one(".author a[data-eid*='qd_C']")
                desc_el = card.select_one(".intro")
                items.append(
                    RankItem(
                        platform=self.platform,
                        board_type=board_type,
                        channel=channel,
                        snapshot_date=today,
                        rank=idx,
                        title=title,
                        author=author_el.get_text(strip=True) if author_el else "",
                        platform_book_id=book_id,
                        category=cat_el.get_text(strip=True) if cat_el else "",
                        summary=desc_el.get_text(strip=True) if desc_el else "",
                        book_url=href,
                    )
                )

            if not items:
                return ScrapeResult(self.platform, board_type, channel, "unavailable", [], "可能触发反爬验证或页面改版，未解析到榜单条目")
            return ScrapeResult(self.platform, board_type, channel, "ok", items)
        except Exception as exc:
            return ScrapeResult(self.platform, board_type, channel, "error", [], f"抓取异常: {exc}")
