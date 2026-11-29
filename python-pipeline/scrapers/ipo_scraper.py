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
        """Fetch direct publisher IPO news from Economic Times & Business Standard RSS (no Google News links)."""
        items: List[dict] = []
        feeds = [
            ("Economic Times", "https://economictimes.indiatimes.com/markets/ipos/fpos/rssfeeds/14655708.cms"),
            ("Business Standard", "https://www.business-standard.com/rss/markets-106.rss"),
        ]
        keywords = [w.lower() for w in query_text.split() if len(w) > 2]
        for source_name, url in feeds:
            try:
                resp = self.session.get(url, timeout=10)
                resp.raise_for_status()
                parsed = feedparser.parse(resp.content)
                for entry in parsed.entries[:25]:
                    title = clean_html_text(entry.get("title"))
                    link = clean_html_text(entry.get("link"))
                    if not title or not link:
                        continue
                    t_lower = title.lower()
                    if "ipo" in t_lower or "drhp" in t_lower or "listing" in t_lower or any(k in t_lower for k in keywords[:2]):
                        items.append({
                            "title": title,
                            "source": source_name,
                            "published": clean_html_text(entry.get("published") or ""),
                            "url": link,
                        })
            except Exception as exc:
                logger.warning("IPO RSS fetch failed for %s: %s", source_name, exc)
        return items[:8]
