"""NSE India corporate announcements scraper."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import List
from urllib.parse import quote

from dateutil import parser as date_parser

from config import Settings
from .base import RawArticle, build_http_session, clean_html_text

logger = logging.getLogger(__name__)

# Material NSE announcement subjects worth surfacing
MATERIAL_SUBJECT_KEYWORDS = (
    "acquisition",
    "order",
    "contract",
    "award",
    "financial result",
    "outcome of board meeting",
    "dividend",
    "bonus",
    "split",
    "buyback",
    "merger",
    "demerger",
    "joint venture",
    "investment",
    "fund raising",
    "qip",
    "rights issue",
    "preferential",
    "expansion",
    "plant",
    "approval",
    "usfda",
    "sebi",
    "rbi",
    "credit rating",
    "appointment",
    "resignation",
    "agreement",
    "mou",
    "stake",
    "allotment",
    "subsidiary",
    "launch",
)

ROUTINE_SKIP_KEYWORDS = (
    "newspaper publication",
    "newspaper advertisement",
    "loss of share certificate",
    "duplicate share certificate",
    "closure of trading window",
    "investor grievance",
    "statement of investor complaints",
    "compliance certificate",
    "reconciliation of share capital",
    "intimation of schedule of analyst",
    "transcript of earnings call",
    "audio recording",
    "postal ballot notice",
    "e-voting",
)


class NseAnnouncementsScraper:
    """Fetches recent corporate announcements from NSE India's public JSON endpoint."""

    BASE_URL = "https://www.nseindia.com"
    API_URL = "https://www.nseindia.com/api/corporate-announcements"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.session = build_http_session(settings.user_agent)

    def fetch(self) -> List[RawArticle]:
        articles: List[RawArticle] = []
        now_ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
        from_date = (now_ist - timedelta(days=1)).strftime("%d-%m-%Y")
        to_date = now_ist.strftime("%d-%m-%Y")

        try:
            # Prime session cookies from NSE homepage
            self.session.headers.update(
                {
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Referer": "https://www.nseindia.com/",
                }
            )
            home_resp = self.session.get(self.BASE_URL, timeout=self.settings.request_timeout)
            home_resp.raise_for_status()

            self.session.headers.update(
                {
                    "Accept": "application/json, text/plain, */*",
                    "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements",
                }
            )
            params = {
                "index": "equities",
                "from_date": from_date,
                "to_date": to_date,
            }
            resp = self.session.get(self.API_URL, params=params, timeout=self.settings.request_timeout)
            resp.raise_for_status()
            payload = resp.json()
            if not isinstance(payload, list):
                logger.warning("NSE returned unexpected payload type: %s", type(payload).__name__)
                return articles

            for item in payload[:250]:
                article = self._parse_item(item)
                if article is not None:
                    articles.append(article)

            logger.info("NSE India fetched %d material announcements", len(articles))
        except Exception as exc:
            logger.warning("NSE India scraper failed (non-fatal): %s", exc)

        return articles

    def _parse_item(self, item: dict) -> RawArticle | None:
        company = clean_html_text(item.get("sm_name") or item.get("companyName") or item.get("symbol"))
        symbol = clean_html_text(item.get("symbol"))
        subject = clean_html_text(item.get("desc") or item.get("subject"))
        details = clean_html_text(item.get("attchmntText") or item.get("details") or "")

        combined_lower = f"{subject} {details}".lower()
        if any(skip in combined_lower for skip in ROUTINE_SKIP_KEYWORDS):
            return None
        if not any(kw in combined_lower for kw in MATERIAL_SUBJECT_KEYWORDS):
            return None

        att_file = clean_html_text(item.get("attchmntFile"))
        if att_file and att_file.startswith("http"):
            url = att_file
        elif att_file:
            url = f"https://nsearchives.nseindia.com/corporate/{att_file.lstrip('/')}"
        elif symbol:
            url = f"https://www.nseindia.com/get-quotes/equity?symbol={quote(symbol)}"
        else:
            return None

        dt_str = item.get("an_dt") or item.get("sort_date") or item.get("exchdisstime")
        published_at = self._parse_nse_date(dt_str)

        title = f"{company}: {subject}" if company and subject else (subject or company)
        if not title:
            return None

        summary = details[:500] if details else f"Official NSE filing by {company} ({symbol}): {subject}."

        return RawArticle(
            title=title,
            url=url,
            source="NSE India",
            published_at=published_at,
            summary=summary,
            raw_category="Corporate Announcement",
            company_hint=company or symbol,
            is_official_filing=True,
            source_credibility=self.settings.credibility.get("NSE India"),
            metadata={"symbol": symbol, "subject": subject},
        )

    @staticmethod
    def _parse_nse_date(dt_str: str | None) -> datetime:
        if not dt_str:
            return datetime.now(timezone.utc)
        try:
            dt = date_parser.parse(dt_str, dayfirst=True)
            if dt.tzinfo is None:
                # NSE timestamps are IST (+05:30)
                ist = timezone(timedelta(hours=5, minutes=30))
                dt = dt.replace(tzinfo=ist)
            return dt.astimezone(timezone.utc)
        except Exception:
            return datetime.now(timezone.utc)
