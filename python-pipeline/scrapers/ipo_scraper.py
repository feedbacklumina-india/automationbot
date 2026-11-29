"""Scraper for upcoming and active Indian IPOs (NSE + Google News RSS fallback)."""

from __future__ import annotations

import logging
from typing import Dict, List
from urllib.parse import quote_plus

import feedparser

from config import Settings
from scrapers.base import build_http_session, clean_html_text

logger = logging.getLogger(__name__)


class IpoScraper:
    """Fetches upcoming/active Indian IPO details from NSE India and Google News."""

    BASE_URL = "https://www.nseindia.com"
    CURRENT_IPO_URL = "https://www.nseindia.com/api/ipo-current-issue"
    UPCOMING_IPO_URL = "https://www.nseindia.com/api/ipo-upcoming-issue"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.session = build_http_session(settings.user_agent)

    def fetch(self) -> Dict[str, List[dict]]:
        issues = self._fetch_nse_ipos()
        news = self._fetch_ipo_news("upcoming IPO India NSE BSE price band subscription GMP")
        listed_news = self._fetch_ipo_news("IPO listing gain OR discount NSE BSE share price debut")
        drhp_news = self._fetch_ipo_news("DRHP RHP SEBI IPO India financials revenue profit risk")
        logger.info(
            "IPO Scraper collected %d NSE issues, %d upcoming, %d listed, %d DRHP items",
            len(issues),
            len(news),
            len(listed_news),
            len(drhp_news),
        )
        return {"issues": issues, "news": news, "listed_news": listed_news, "drhp_news": drhp_news}

    def _fetch_nse_ipos(self) -> List[dict]:
        collected: List[dict] = []
        try:
            self.session.headers.update({"Accept": "text/html,*/*", "Referer": "https://www.nseindia.com/"})
            self.session.get(self.BASE_URL, timeout=10)
            self.session.headers.update({
                "Accept": "application/json, text/plain, */*",
                "Referer": "https://www.nseindia.com/market-data/all-upcoming-issues-ipo",
            })

            for url, default_status in ((self.CURRENT_IPO_URL, "Open / Active"), (self.UPCOMING_IPO_URL, "Upcoming")):
                try:
                    resp = self.session.get(url, timeout=10)
                    if resp.status_code != 200:
                        continue
                    data = resp.json()
                    if not isinstance(data, list):
                        continue
                    for row in data[:12]:
                        name = clean_html_text(row.get("companyName") or row.get("symbol"))
                        if not name:
                            continue
                        collected.append({
                            "company": name,
                            "series": clean_html_text(row.get("series") or "EQ"),
                            "price_band": clean_html_text(str(row.get("issuePrice") or row.get("priceBand") or "TBA")),
                            "dates": f"{clean_html_text(row.get('issueStartDate') or 'TBA')} to {clean_html_text(row.get('issueEndDate') or 'TBA')}",
                            "status": clean_html_text(row.get("status") or default_status),
                        })
                except Exception:
                    continue
        except Exception as exc:
            logger.warning("NSE IPO fetch failed (non-fatal): %s", exc)
        return collected[:10]

    def _fetch_ipo_news(self, query_text: str) -> List[dict]:
        items: List[dict] = []
        query = quote_plus(query_text)
        url = f"https://news.google.com/rss/search?q={query}+when:7d&hl=en-IN&gl=IN&ceid=IN:en"
        try:
            resp = self.session.get(url, timeout=12)
            resp.raise_for_status()
            parsed = feedparser.parse(resp.content)
            for entry in parsed.entries[:8]:
                raw_title = clean_html_text(entry.get("title"))
                link = clean_html_text(entry.get("link"))
                if not raw_title or not link:
                    continue
                source = "Market Wire"
                title = raw_title
                if " - " in raw_title:
                    parts = raw_title.rsplit(" - ", 1)
                    if len(parts[1]) <= 40:
                        title, source = parts[0].strip(), parts[1].strip()
                items.append({
                    "title": title,
                    "source": source,
                    "published": clean_html_text(entry.get("published") or ""),
                    "url": link,
                })
        except Exception as exc:
            logger.warning("IPO news RSS fetch failed: %s", exc)
        return items
