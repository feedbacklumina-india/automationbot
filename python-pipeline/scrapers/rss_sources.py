"""RSS and Google News scraper for Indian financial news websites."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import List, Tuple
from urllib.parse import quote_plus

import feedparser
from dateutil import parser as date_parser

from config import Settings
from .base import RawArticle, build_http_session, clean_html_text, ensure_utc, make_soup

logger = logging.getLogger(__name__)

# (source_name, feed_url, default_category)
RSS_FEEDS: List[Tuple[str, str, str]] = [
    # Moneycontrol
    ("Moneycontrol", "https://www.moneycontrol.com/rss/MCtopnews.xml", "Top News"),
    ("Moneycontrol", "https://www.moneycontrol.com/rss/business.xml", "Business"),
    ("Moneycontrol", "https://www.moneycontrol.com/rss/marketreports.xml", "Markets"),
    ("Moneycontrol", "https://www.moneycontrol.com/rss/results.xml", "Earnings"),
    # Economic Times
    ("Economic Times", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms", "Markets"),
    ("Economic Times", "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms", "Stocks"),
    ("Economic Times", "https://economictimes.indiatimes.com/news/economy/rssfeeds/1373380680.cms", "Economy"),
    # Business Standard
    ("Business Standard", "https://www.business-standard.com/rss/markets-106.rss", "Markets"),
    ("Business Standard", "https://www.business-standard.com/rss/companies-101.rss", "Companies"),
    ("Business Standard", "https://www.business-standard.com/rss/finance-103.rss", "Finance"),
    # Global / Geopolitics impacting India
    ("Economic Times", "https://economictimes.indiatimes.com/news/international/business/rssfeeds/5575607.cms", "Geopolitics"),
    ("Business Standard", "https://www.business-standard.com/rss/international-116.rss", "Geopolitics"),
]

GOOGLE_NEWS_QUERIES: List[Tuple[str, str]] = [
    ("Indian stock market NSE BSE corporate news", "Markets"),
    ("RBI SEBI policy Indian economy FII DII", "Macro & Policy"),
    ("quarterly results acquisition order win NSE BSE company", "Corporate"),
    ("geopolitics crude oil US Fed tariff India stock market rupee", "Geopolitics"),
    ("Middle East Russia Ukraine China trade war India economy market", "Geopolitics"),
]


class RssNewsScraper:
    """Collects articles from Moneycontrol, Economic Times, Business Standard, and Google News RSS."""

    def __init__(self, settings: Settings, fetch_missing_summaries: bool = False) -> None:
        self.settings = settings
        self.fetch_missing_summaries = fetch_missing_summaries
        self.session = build_http_session(settings.user_agent)

    def fetch(self) -> List[RawArticle]:
        articles: List[RawArticle] = []

        for source_name, url, category in RSS_FEEDS:
            articles.extend(self._fetch_feed(source_name, url, category, is_google=False))

        for query, category in GOOGLE_NEWS_QUERIES:
            encoded = quote_plus(query)
            gnews_url = f"https://news.google.com/rss/search?q={encoded}+when:1d&hl=en-IN&gl=IN&ceid=IN:en"
            articles.extend(self._fetch_feed("Google News", gnews_url, category, is_google=True))

        logger.info("RSS & Google News fetched %d total raw items", len(articles))
        return articles

    def _fetch_feed(
        self,
        source_name: str,
        feed_url: str,
        default_category: str,
        is_google: bool,
    ) -> List[RawArticle]:
        collected: List[RawArticle] = []
        try:
            resp = self.session.get(feed_url, timeout=self.settings.request_timeout)
            resp.raise_for_status()
            parsed = feedparser.parse(resp.content)

            for entry in parsed.entries[:40]:
                article = self._entry_to_article(entry, source_name, default_category, is_google)
                if article is not None:
                    collected.append(article)
        except Exception as exc:
            logger.warning("Failed RSS feed %s (%s): %s", source_name, feed_url, exc)

        return collected

    def _entry_to_article(
        self,
        entry: dict,
        source_name: str,
        default_category: str,
        is_google: bool,
    ) -> RawArticle | None:
        raw_title = clean_html_text(entry.get("title"))
        link = clean_html_text(entry.get("link"))
        if not raw_title or not link:
            return None

        if is_google and "news.google.com" in link:
            link = link.split("?")[0]

        resolved_source = source_name
        title = raw_title

        if is_google:
            # Google News titles usually end with " - Publisher Name"
            publisher_meta = entry.get("source")
            publisher_name = ""
            if isinstance(publisher_meta, dict):
                publisher_name = clean_html_text(publisher_meta.get("title"))
            if " - " in raw_title:
                parts = raw_title.rsplit(" - ", 1)
                if len(parts[1]) <= 45:
                    title = parts[0].strip()
                    if not publisher_name:
                        publisher_name = parts[1].strip()
            if publisher_name:
                resolved_source = f"{publisher_name} (via Google News)"

        raw_summary = entry.get("summary") or entry.get("description") or ""
        summary = clean_html_text(raw_summary)

        # Avoid Google News HTML boilerplate summary that just repeats the title + publisher
        if is_google and summary.lower().startswith(title.lower()[:30]):
            summary = ""

        if not summary and self.fetch_missing_summaries and not is_google:
            summary = self._scrape_meta_description(link)

        published_at = self._parse_entry_date(entry)

        # Clean up source credibility using underlying publisher if known
        credibility = self.settings.credibility.get(resolved_source)
        if is_google and resolved_source == "Google News":
            credibility = self.settings.credibility.get("Google News")

        return RawArticle(
            title=title,
            url=link,
            source=resolved_source,
            published_at=published_at,
            summary=summary[:700],
            raw_category=default_category,
            company_hint="",
            is_official_filing=False,
            source_credibility=credibility,
        )

    def _scrape_meta_description(self, url: str) -> str:
        """Fallback BeautifulSoup extraction of meta description / first paragraph."""
        try:
            resp = self.session.get(url, timeout=8)
            if resp.status_code != 200:
                return ""
            soup = make_soup(resp.text)
            for attrs in (
                {"name": "description"},
                {"property": "og:description"},
                {"name": "twitter:description"},
            ):
                tag = soup.find("meta", attrs=attrs)
                if tag and tag.get("content"):
                    return clean_html_text(tag["content"])[:500]
            p = soup.find("p")
            if p:
                return clean_html_text(p.get_text(" ", strip=True))[:500]
        except Exception:
            return ""
        return ""

    @staticmethod
    def _parse_entry_date(entry: dict) -> datetime:
        for key in ("published", "updated", "pubDate"):
            val = entry.get(key)
            if val:
                try:
                    return ensure_utc(parsedate_to_datetime(val))
                except Exception:
                    try:
                        return ensure_utc(date_parser.parse(val))
                    except Exception:
                        pass
        for key in ("published_parsed", "updated_parsed"):
            st = entry.get(key)
            if st:
                try:
                    return datetime(*st[:6], tzinfo=timezone.utc)
                except Exception:
                    pass
        return datetime.now(timezone.utc)
